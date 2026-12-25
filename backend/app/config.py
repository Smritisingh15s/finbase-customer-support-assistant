"""All settings in one place. Every value can be overridden from backend/.env."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent

# File name -> (category id, title shown to customers).
DOCUMENTS: dict[str, tuple[str, str]] = {
    "sample_1.pdf": ("fixed_deposits_wealth", "Fixed Deposits & Wealth Products"),
    "sample_2.pdf": ("payments_upi", "Payments, UPI & Refund Settlement"),
    "sample_3.pdf": ("credit_cards", "Credit Cards"),
    "sample_4.pdf": ("savings_banking", "Savings Accounts & Banking Operations"),
    "sample_5.pdf": ("personal_loans", "Personal Loans"),
    "sample_6.pdf": ("kyc_security", "KYC, Compliance & Security"),
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # LLM. Without a key the app still runs, but shows policy passages instead
    # of written answers.
    llm_api_key: str = ""
    llm_model: str = "gemini-3.5-flash-lite"
    llm_timeout_seconds: float = 30.0

    # Storage
    data_dir: Path = BACKEND_DIR / "data"
    vector_db_path: Path = BACKEND_DIR / "vector_store"

    # Embeddings: "minilm" is all-MiniLM-L6-v2 on ONNX Runtime.
    # "hashing" is a word-overlap stand-in for tests and offline machines.
    embedding_backend: str = "minilm"

    # Chunking (characters)
    chunk_size: int = 700
    chunk_overlap: int = 100

    # Retrieval
    top_k: int = 4
    candidate_k: int = 20  # taken from each of vector and keyword search
    use_keyword_search: bool = True
    category_mode: str = "boost"  # none | boost | filter
    min_similarity: float = 0.25  # best cosine similarity needed to answer

    # API
    frontend_url: str = "http://localhost:5173"
    max_question_chars: int = 500
    memory_turns: int = 4
    requests_per_minute: int = 30  # for the whole app; protects the LLM quota


@lru_cache
def get_settings() -> Settings:
    return Settings()
