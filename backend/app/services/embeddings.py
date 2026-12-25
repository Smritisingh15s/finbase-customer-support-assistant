"""Step 4: turn text into vectors.

The default is all-MiniLM-L6-v2 through ONNX Runtime. It is the same model as the
Sentence Transformers version, without PyTorch, so it needs far less memory.
Documents and questions must always use the same embedder.
"""
from __future__ import annotations

import hashlib
import math
from typing import Protocol


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class MiniLMEmbedder:
    name = "all-MiniLM-L6-v2-onnx"

    def __init__(self) -> None:
        from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

        # Downloads the model (about 80 MB) on first use, then caches it.
        self._model = ONNXMiniLM_L6_V2(preferred_providers=["CPUExecutionProvider"])

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for i in range(0, len(texts), 32):
            vectors.extend([float(x) for x in v] for v in self._model(texts[i : i + 32]))
        return vectors


class HashingEmbedder:
    """Word-overlap vectors. For tests and offline use only: it has no idea that
    'closing early' and 'foreclosure' mean the same thing."""

    name = "hashing-512-test-only"
    _dims = 512

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]

    def _one(self, text: str) -> list[float]:
        from .keyword_index import tokenize

        vector = [0.0] * self._dims
        for token in tokenize(text):
            slot = int(hashlib.md5(token.encode()).hexdigest(), 16) % self._dims
            vector[slot] += 1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]


def get_embedder(backend: str) -> Embedder:
    if backend == "minilm":
        return MiniLMEmbedder()
    if backend == "hashing":
        return HashingEmbedder()
    raise ValueError(f"Unknown EMBEDDING_BACKEND {backend!r}. Use 'minilm' or 'hashing'.")
