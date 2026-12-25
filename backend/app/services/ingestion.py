"""PDF -> elements -> chunks -> vectors, only for documents that changed."""
from __future__ import annotations

import logging

from ..config import DOCUMENTS, Settings
from .chunking import Chunk, chunk_document
from .document_loader import load_pdf
from .vector_store import VectorStore

log = logging.getLogger(__name__)


def build_chunks(pdf, settings: Settings) -> list[Chunk]:
    category, title = DOCUMENTS[pdf.name]
    return chunk_document(
        load_pdf(pdf), pdf.name, title, category, settings.chunk_size, settings.chunk_overlap
    )


def sync_index(store: VectorStore, settings: Settings) -> dict[str, str]:
    """Bring the index in line with the data folder. Returns what was done."""
    report: dict[str, str] = {}
    for name in DOCUMENTS:
        pdf = settings.data_dir / name
        if not pdf.exists():
            if name in store.manifest:
                store.remove_document(name)
                report[name] = "removed (file no longer in the data folder)"
            else:
                report[name] = "missing"
            continue
        if store.is_current(pdf):
            report[name] = "unchanged"
            continue
        chunks = build_chunks(pdf, settings)
        if not chunks:
            report[name] = "no text found (is it a scanned PDF?)"
            log.error("%s: %s", name, report[name])
            continue
        store.replace_document(pdf, chunks)
        report[name] = f"indexed {len(chunks)} chunks"
    for name, status in report.items():
        log.info("%s: %s", name, status)
    return report
