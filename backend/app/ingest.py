"""Build or inspect the index by hand.

python -m app.ingest             index new and changed PDFs
python -m app.ingest --inspect   print what was extracted, to compare with the PDFs
python -m app.ingest --inspect sample_5.pdf
python -m app.ingest --strict    fail if any PDF is missing (used by the Docker build)
"""
import argparse
import logging
import sys

from .config import DOCUMENTS, get_settings
from .services.embeddings import get_embedder
from .services.ingestion import build_chunks, sync_index
from .services.vector_store import VectorStore


def inspect(only: str | None) -> None:
    settings = get_settings()
    for name in [only] if only else DOCUMENTS:
        pdf = settings.data_dir / name
        if not pdf.exists():
            print(f"{name}: not in {settings.data_dir}")
            continue
        chunks = build_chunks(pdf, settings)
        print(f"\n{'=' * 78}\n{name}: {len(chunks)} chunks\n{'=' * 78}")
        for c in chunks:
            clause = f" | {c.clauses[0]}" if c.clauses else ""
            repeats = f" | same text in {c.repeats} other places" if c.repeats else ""
            pages = c.page if c.page == c.page_end else f"{c.page}-{c.page_end}"
            print(f"\n[page {pages} | {c.kind}{clause}{repeats}] {c.section}\n{c.text}")


def main() -> None:
    # Windows consoles may default to a code page without the rupee sign.
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--inspect", nargs="?", const="", metavar="PDF")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    if args.inspect is not None:
        inspect(args.inspect or None)
        return
    s = get_settings()
    store = VectorStore(s.vector_db_path, get_embedder(s.embedding_backend), s.chunk_size, s.chunk_overlap)
    report = sync_index(store, s)
    print(f"{store.count()} chunks in the index")
    problems = [n for n, status in report.items() if not status.startswith(("indexed", "unchanged"))]
    if args.strict and problems:
        sys.exit(f"Not indexed: {', '.join(problems)}. Add them to {s.data_dir}.")


if __name__ == "__main__":
    main()
