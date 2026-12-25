"""Measure retrieval and answers against test_questions.json.

python -m app.evaluation.evaluate --retrieval-only   no LLM needed
python -m app.evaluation.evaluate                    also scores written answers
python -m app.evaluation.evaluate --compare          compares chunking and search settings

Results go to app/evaluation/results/.

How the numbers are worked out
- A retrieved passage is relevant when it is from an expected document (or one listed
  in `also_accept`, where two documents state the same rule) and matches one of the
  question's `evidence` patterns.
- Precision@K: relevant passages / passages retrieved.
- Recall@K: evidence patterns found in the retrieved passages / all of them.
- MRR: mean of 1 / rank of the first relevant passage.
- Correct: every `key_facts` pattern is in the answer. This is a keyword check, so
  read the answers in the report as well.
- Citation accuracy: answers that cite a relevant passage, and no passage from an
  unexpected document.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from ..config import Settings, get_settings
from ..main import build_llm
from ..services.embeddings import get_embedder
from ..services.guardrails import without_citations
from ..services.ingestion import sync_index
from ..services.llm_service import LLMError
from ..services.memory import ConversationMemory
from ..services.preprocessing import NUMBER, normalise_number
from ..services.rag_pipeline import RagPipeline
from ..services.retriever import Passage, Retriever
from ..services.vector_store import VectorStore

HERE = Path(__file__).parent


def _plain(text: str) -> str:
    """Lower case, one line, numbers in one format ('8.00%' -> '8%')."""
    return NUMBER.sub(lambda m: normalise_number(m.group(0)), " ".join(text.lower().split()))


def matches(pattern: str, text: str) -> bool:
    """Regex search in which 3% matches neither 13% nor 3.49%."""
    guarded = NUMBER.sub(
        lambda m: rf"(?<![\d.]){re.escape(normalise_number(m.group(0)))}(?!\d|\.\d)", pattern.lower()
    )
    return re.search(guarded, _plain(text)) is not None


def shows(p: Passage, pattern: str, item: dict) -> bool:
    accepted = [*item["expected_sources"], *item.get("also_accept", [])]
    return p.source in accepted and matches(pattern, f"{p.section} {p.text}")


def is_relevant(p: Passage, item: dict) -> bool:
    return any(shows(p, pattern, item) for pattern in item["evidence"])


def score_retrieval(passages: list[Passage], item: dict) -> dict:
    flags = [is_relevant(p, item) for p in passages]
    found = [any(shows(p, pattern, item) for p in passages) for pattern in item["evidence"]]
    return {
        "precision": sum(flags) / len(flags) if flags else 0.0,
        "recall": sum(found) / len(found),
        "rr": 1 / (flags.index(True) + 1) if True in flags else 0.0,
    }


def score_answer(answer, item: dict) -> dict:
    if not item["answerable"]:
        return {"result": "correctly declined" if answer.status == "not_found" else "WRONGLY ANSWERED"}
    if answer.status != "answered":
        return {"result": "WRONGLY DECLINED" if answer.status == "not_found" else "WITHHELD"}
    text = without_citations(answer.text)
    cited_ok = any(is_relevant(p, item) for p in answer.sources) and all(
        p.source in [*item["expected_sources"], *item.get("also_accept", [])] for p in answer.sources
    )
    missing = [f for f in item["key_facts"] if not matches(f, text)]
    return {"result": "WRONG" if missing else "correct", "missing": missing, "citation_ok": cited_ok}


def load_questions() -> list[dict]:
    return json.loads((HERE / "test_questions.json").read_text(encoding="utf-8"))


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def standalone(item: dict) -> str:
    return " ".join([*item.get("history", []), item["question"]])


def retrieval_summary(retriever: Retriever, questions: list[dict]) -> tuple[dict, list[dict]]:
    rows, similarity = [], {True: [], False: []}
    for item in questions:
        result = retriever.retrieve(standalone(item))
        similarity[item["answerable"]].append(result.best_similarity)
        row = {"id": item["id"], "similarity": round(result.best_similarity, 3), "passed_gate": result.sufficient}
        if item["answerable"]:
            row |= score_retrieval(result.passages, item)
            row["top_source"] = result.passages[0].source if result.passages else ""
        rows.append(row)
    scored = [r for r in rows if "rr" in r]
    summary = {
        "precision": mean([r["precision"] for r in scored]),
        "recall": mean([r["recall"] for r in scored]),
        "mrr": mean([r["rr"] for r in scored]),
        "lowest_similarity_answerable": min(similarity[True], default=0.0),
        "highest_similarity_unanswerable": max(similarity[False], default=0.0),
    }
    return summary, rows


def open_retriever(settings: Settings, path: Path, embedder) -> Retriever:
    store = VectorStore(path, embedder, settings.chunk_size, settings.chunk_overlap)
    report = sync_index(store, settings)
    missing = [name for name, status in report.items() if status in ("missing",) or "no text" in status]
    if missing:
        sys.exit(f"Add these PDFs to {settings.data_dir} first: {', '.join(missing)}")
    return Retriever(store, settings)


def compare(settings: Settings, questions: list[dict]) -> str:
    """Change one setting at a time from the current configuration."""
    variants = [("Current settings", {})]
    variants += [(f"Chunk size {s}, overlap {o}", {"chunk_size": s, "chunk_overlap": o})
                 for s, o in ((400, 50), (700, 0), (1000, 150))]
    variants += [(f"Top K = {k}", {"top_k": k}) for k in (3, 5, 6)]
    variants += [("Vector search only", {"use_keyword_search": False}),
                 ("No category preference", {"category_mode": "none"}),
                 ("Strict category filter", {"category_mode": "filter"})]
    embedder = get_embedder(settings.embedding_backend)
    lines = ["| Configuration | Precision@K | Recall@K | MRR |", "|---|---|---|---|"]
    # Chroma keeps its files open, and Windows can't delete open files.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for name, changes in variants:
            s = settings.model_copy(update=changes)
            path = Path(folder) / f"{s.chunk_size}-{s.chunk_overlap}"
            summary, _ = retrieval_summary(open_retriever(s, path, embedder), questions)
            lines.append(f"| {name} | {summary['precision']:.2f} | {summary['recall']:.2f} | {summary['mrr']:.2f} |")
            print(lines[-1])
    return "\n".join(lines)


def evaluate_answers(settings: Settings, retriever: Retriever, questions: list[dict], delay: float) -> list[dict]:
    llm = build_llm(settings)
    if llm is None:
        sys.exit("Set LLM_API_KEY in backend/.env, or use --retrieval-only.")
    rows = []
    for item in questions:
        pipeline = RagPipeline(retriever, llm, ConversationMemory(settings.memory_turns))
        try:
            for earlier in item.get("history", []):
                pipeline.ask(earlier, "eval")
                time.sleep(delay)
            started = time.perf_counter()
            answer = pipeline.ask(item["question"], "eval")
            seconds = time.perf_counter() - started
            row = {"id": item["id"], "answer": answer.text, "expected": item["expected_answer"],
                   "sources": [f"{p.source} p.{p.page}" for p in answer.sources],
                   "seconds": seconds, **score_answer(answer, item)}
        except LLMError as exc:
            row = {"id": item["id"], "answer": "", "expected": item["expected_answer"], "sources": [],
                   "result": "NO REPLY", "missing": [str(exc)]}
        rows.append(row)
        print(f"{item['id']:<22} {row['result']}")
        time.sleep(delay)
    return rows


def answer_table(rows: list[dict], questions: list[dict]) -> str:
    def count(*results: str) -> int:
        return sum(r["result"] in results for r in rows)

    unanswerable = sum(not q["answerable"] for q in questions)
    cited = [r["citation_ok"] for r in rows if "citation_ok" in r]
    times = sorted(r["seconds"] for r in rows if "seconds" in r) or [0.0]
    lines = [
        "| Measure | Result |", "|---|---|",
        f"| Correct answers | {count('correct')} of {len(rows) - unanswerable} |",
        f"| Citation accuracy | {sum(cited)} of {len(cited)} |",
        f"| Unsupported questions declined | {count('correctly declined')} of {unanswerable} |",
        f"| Answerable questions declined | {count('WRONGLY DECLINED')} |",
        f"| Answers withheld by the figure check | {count('WITHHELD')} |",
        f"| Model did not reply | {count('NO REPLY')} |",
        f"| Time per answer | {times[len(times) // 2]:.1f} s typical, {times[-1]:.1f} s slowest |", "",
        "| Question | Result | Citation | Answer | Expected | Sources |", "|---|---|---|---|---|---|",
    ]
    for r in rows:
        cells = [r["id"], r["result"], {True: "ok", False: "WRONG"}.get(r.get("citation_ok"), ""),
                 r["answer"], r["expected"], ", ".join(r["sources"])]
        lines.append("| " + " | ".join(c.replace("\n", " ").replace("|", "/") for c in cells) + " |")
    return "\n".join(lines)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--retrieval-only", action="store_true")
    parser.add_argument("--compare", action="store_true")
    parser.add_argument("--delay", type=float, default=5.0, help="seconds between LLM calls (free tiers are slow)")
    args = parser.parse_args()

    settings, questions = get_settings(), load_questions()
    report = [
        "# Evaluation results", "",
        f"Run on {datetime.now():%Y-%m-%d %H:%M}. {len(questions)} questions. "
        f"Embeddings: {settings.embedding_backend}. Chunk size {settings.chunk_size}, "
        f"overlap {settings.chunk_overlap}, K = {settings.top_k}.", "",
    ]
    if settings.embedding_backend != "minilm":
        report += ["**This run used the word-overlap stand-in, not the real embedding model.**", ""]

    if args.compare:
        report += ["## Comparison of settings", "", compare(settings, questions)]
        name = "comparison.md"
    else:
        retriever = open_retriever(settings, settings.vector_db_path, get_embedder(settings.embedding_backend))
        summary, rows = retrieval_summary(retriever, questions)
        report += [
            "## Retrieval", "", "| Measure | Result |", "|---|---|",
            f"| Precision@{settings.top_k} | {summary['precision']:.2f} |",
            f"| Recall@{settings.top_k} | {summary['recall']:.2f} |", f"| MRR | {summary['mrr']:.2f} |", "",
            f"Lowest similarity for an answerable question: {summary['lowest_similarity_answerable']:.2f}. "
            f"Highest for an unsupported one: {summary['highest_similarity_unanswerable']:.2f}. "
            f"MIN_SIMILARITY is {settings.min_similarity:.2f} and should be below the first number.", "",
            "| Question | Best similarity | First source | Precision | Recall | 1/rank |", "|---|---|---|---|---|---|",
        ]
        for r in rows:
            if "rr" in r:
                report.append(f"| {r['id']} | {r['similarity']:.2f} | {r['top_source']} | {r['precision']:.2f} | {r['recall']:.2f} | {r['rr']:.2f} |")
            else:
                report.append(f"| {r['id']} (unsupported) | {r['similarity']:.2f} | | | | |")
        name = "retrieval.md"
        print("\n".join(report))
        if not args.retrieval_only:
            answers = evaluate_answers(settings, retriever, questions, args.delay)
            report += ["", "## Answers", "", answer_table(answers, questions)]
            name = "full.md"

    output = HERE / "results" / name
    output.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"\nSaved to {output}")


if __name__ == "__main__":
    main()
