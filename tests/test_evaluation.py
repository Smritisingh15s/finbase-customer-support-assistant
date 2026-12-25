"""The scoring must be right, or the reported results mean nothing."""
from app.config import DOCUMENTS
from app.evaluation.evaluate import load_questions, matches, retrieval_summary, score_answer, score_retrieval
from app.services.rag_pipeline import Answer
from app.services.retriever import Passage

ITEM = {"answerable": True, "expected_sources": ["a.pdf"], "evidence": ["7.50%", "8.00%"], "key_facts": ["8.00%"]}


def passage(source, text):
    return Passage(
        id="x", text=text, source=source, title="", category="", page=1, page_end=1, section="",
        clause="", clauses="", repeats=0, effective="", kind="text", similarity=0.9,
    )


def test_numbers_match_by_value_only():
    assert matches("8.00%", "It is 8% p.a.") and matches("1,00,000", "₹100000 a day")
    assert not matches("3%", "13%") and not matches("3%", "3.49%") and not matches("1,000", "₹10,000")


def test_retrieval_metrics():
    found = [passage("b.pdf", "7.50%"), passage("a.pdf", "7.5%"), passage("a.pdf", "none"), passage("a.pdf", "7.50%")]
    assert score_retrieval(found, ITEM) == {"precision": 0.5, "recall": 0.5, "rr": 0.5}


def test_answer_scoring():
    good = passage("a.pdf", "8.00%")
    assert score_answer(Answer("8% [1]", "answered", [good]), ITEM)["result"] == "correct"
    assert score_answer(Answer("7% [1]", "answered", [good]), ITEM)["result"] == "WRONG"
    mixed = Answer("8% [1][2]", "answered", [good, passage("b.pdf", "8.00%")])
    assert score_answer(mixed, ITEM)["citation_ok"] is False
    unsupported = ITEM | {"answerable": False}
    assert score_answer(Answer("Yes", "answered", [good]), unsupported)["result"] == "WRONGLY ANSWERED"


def test_question_set_is_well_formed(retriever):
    questions = load_questions()
    assert len({q["id"] for q in questions}) == len(questions) >= 20
    assert all(bool(q["evidence"] and q["key_facts"]) == q["answerable"] for q in questions)
    assert {s for q in questions for s in q["expected_sources"]} == set(DOCUMENTS)
    summary, rows = retrieval_summary(retriever, questions)
    assert len(rows) == len(questions) and 0 <= summary["mrr"] <= 1
