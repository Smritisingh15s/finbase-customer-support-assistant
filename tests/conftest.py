import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "tests")]

from app.config import Settings  # noqa: E402
from app.services.embeddings import get_embedder  # noqa: E402
from app.services.ingestion import sync_index  # noqa: E402
from app.services.llm_service import Draft  # noqa: E402
from app.services.retriever import Retriever  # noqa: E402
from app.services.vector_store import VectorStore  # noqa: E402
from make_sample_pdfs import make_all  # noqa: E402


class FakeLLM:
    """Replays prepared drafts, so tests need no network and no API key."""

    def __init__(self, *drafts: Draft) -> None:
        self.drafts = list(drafts)
        self.calls: list[tuple] = []
        self.rewrites: list[str] = []

    def answer(self, question, passages, correction=""):
        self.calls.append((question, passages, correction))
        return self.drafts.pop(0)

    def rewrite(self, question, history):
        self.rewrites.append(question)
        return f"{history[-1][0]} {question}"


@pytest.fixture(scope="session")
def pdf_dir(tmp_path_factory):
    return make_all(tmp_path_factory.mktemp("pdfs"))


@pytest.fixture(scope="session")
def shared_index(pdf_dir, tmp_path_factory):
    """Built once and copied per test, because indexing is the slow part."""
    path = tmp_path_factory.mktemp("index")
    settings = Settings(_env_file=None, data_dir=pdf_dir)
    sync_index(VectorStore(path / "db", get_embedder("hashing"), 700, 100), settings)
    return path / "db"


@pytest.fixture
def settings(pdf_dir, shared_index, tmp_path):
    shutil.copytree(shared_index, tmp_path / "db")
    return Settings(
        _env_file=None, data_dir=pdf_dir, vector_db_path=tmp_path / "db", llm_api_key="",
        embedding_backend="hashing", min_similarity=0.15,
    )


@pytest.fixture
def store(settings):
    store = VectorStore(settings.vector_db_path, get_embedder("hashing"), 700, 100)
    sync_index(store, settings)
    return store


@pytest.fixture
def retriever(store, settings):
    return Retriever(store, settings)
