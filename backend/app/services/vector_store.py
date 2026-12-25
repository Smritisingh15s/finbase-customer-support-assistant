"""Step 5: keep chunks and vectors in a persistent ChromaDB collection."""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

import chromadb
from chromadb.config import Settings as ChromaSettings

from .chunking import Chunk
from .embeddings import Embedder

log = logging.getLogger(__name__)

# Raise this after changing loading, cleaning or chunking code, so that existing
# indexes are rebuilt.
PIPELINE_VERSION = 2


class VectorStore:
    def __init__(self, path: Path, embedder: Embedder, chunk_size: int, chunk_overlap: int) -> None:
        path.mkdir(parents=True, exist_ok=True)
        self.embedder = embedder
        self._recipe = f"v{PIPELINE_VERSION}|{chunk_size}|{chunk_overlap}"
        self._client = chromadb.PersistentClient(
            path=str(path), settings=ChromaSettings(anonymized_telemetry=False)
        )
        # One collection per embedding model: vectors from two models can't mix.
        self._collection = self._client.get_or_create_collection(
            name=f"finbase-{embedder.name}",
            configuration={"hnsw": {"space": "cosine"}},
            embedding_function=None,
        )
        self._manifest_path = path / f"manifest-{embedder.name}.json"
        self.manifest: dict[str, str] = (
            json.loads(self._manifest_path.read_text()) if self._manifest_path.exists() else {}
        )

    # --- Indexing -----------------------------------------------------------

    def fingerprint(self, pdf: Path) -> str:
        return hashlib.sha256(pdf.read_bytes() + self._recipe.encode()).hexdigest()

    def is_current(self, pdf: Path) -> bool:
        return self.manifest.get(pdf.name) == self.fingerprint(pdf)

    def replace_document(self, pdf: Path, chunks: list[Chunk]) -> None:
        # Vectors first: if embedding fails, the old version stays searchable.
        vectors = self.embedder.embed([c.search_text for c in chunks])
        self.remove_document(pdf.name)
        self._collection.add(
            ids=[c.id for c in chunks],
            documents=[c.text for c in chunks],
            embeddings=vectors,
            metadatas=[c.metadata() for c in chunks],
        )
        self.manifest[pdf.name] = self.fingerprint(pdf)
        self._save_manifest()

    def remove_document(self, source: str) -> None:
        self._collection.delete(where={"source": source})
        self.manifest.pop(source, None)
        self._save_manifest()

    def _save_manifest(self) -> None:
        self._manifest_path.write_text(json.dumps(self.manifest, indent=2))

    # --- Reading ------------------------------------------------------------

    def count(self) -> int:
        return self._collection.count()

    def all_chunks(self) -> dict[str, dict]:
        got = self._collection.get(include=["documents", "metadatas"])
        return {
            i: {"id": i, "text": d, **m}
            for i, d, m in zip(got["ids"], got["documents"], got["metadatas"])
        }

    def search(self, query: str, k: int, category: str | None = None) -> list[tuple[str, float]]:
        """Closest chunks as (id, cosine similarity), best first."""
        if not self.count():
            return []
        result = self._collection.query(
            query_embeddings=self.embedder.embed([query]),
            n_results=min(k, self.count()),
            where={"category": category} if category else None,
            include=["distances"],
        )
        # Chroma returns cosine distance: 0 is identical. Similarity = 1 - distance.
        return [(i, 1.0 - d) for i, d in zip(result["ids"][0], result["distances"][0])]
