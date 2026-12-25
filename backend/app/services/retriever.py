"""Step 6: find the policy passages for a question.

Vector search and keyword search each return a ranked list. Reciprocal rank fusion
combines them using positions only, because their scores are on different scales.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..config import Settings
from .keyword_index import KeywordIndex
from .vector_store import VectorStore

RRF_K = 60
CATEGORY_BOOST = 1.3

_CATEGORY_TERMS = {
    "fixed_deposits_wealth": r"fixed deposits?|fds?|term deposits?|premature withdrawal|maturity|mutual funds?|sip|wealth|bonds?",
    "payments_upi": r"upi|imps|neft|rtgs|vpa|refunds?|failed (?:payment|transaction)s?|auto.?reversal|payment gateway",
    "credit_cards": r"credit cards?|neo card|cashback|reward points?|joining fee|annual fee|minimum amount due|lounge",
    "savings_banking": r"savings?(?: account| bank)?|atm|debit card|cheque|zero.?balance|passbook",
    "personal_loans": r"loans?|emi|foreclos\w*|prepay\w*|part.?payment|cibil|disburs\w*",
    "kyc_security": r"kyc|aadhaar|pan(?: card)?|fraud\w*|phishing|video verification|re-?kyc",
}
_CATEGORY_PATTERNS = {c: re.compile(rf"\b(?:{p})\b", re.IGNORECASE) for c, p in _CATEGORY_TERMS.items()}


def detect_categories(question: str) -> set[str]:
    return {c for c, pattern in _CATEGORY_PATTERNS.items() if pattern.search(question)}


@dataclass
class Passage:
    id: str
    text: str
    source: str
    title: str
    category: str
    page: int
    page_end: int
    section: str
    clause: str
    clauses: str  # every clause code with this same text
    repeats: int
    effective: str
    kind: str
    similarity: float | None  # None when only keyword search found it


@dataclass
class Retrieval:
    passages: list[Passage]
    best_similarity: float
    sufficient: bool


class Retriever:
    def __init__(self, store: VectorStore, settings: Settings) -> None:
        self._store = store
        self._settings = settings
        self.refresh()

    def refresh(self) -> None:
        """Reload after the index changes."""
        self._chunks = self._store.all_chunks()
        ids = list(self._chunks)
        self._keywords = KeywordIndex(
            ids, ["{title} {section} {text} {clauses}".format(**self._chunks[i]) for i in ids]
        )

    def _share_places(self, ranked: list[str], categories: set[str], top_k: int) -> list[str]:
        """For a question about two products, keep some places for each, so that one
        product can't fill them all."""
        quota = max(1, top_k // len(categories))
        reserved = {
            chunk_id for category in categories
            for chunk_id in [i for i in ranked if self._chunks[i]["category"] == category][:quota]
        }
        return sorted(ranked, key=lambda i: i not in reserved)  # stable: keeps rank order

    def retrieve(self, question: str) -> Retrieval:
        s = self._settings
        categories = detect_categories(question)
        # A question that names two products must never be filtered to one.
        category = next(iter(categories)) if len(categories) == 1 else None
        hard_filter = category if s.category_mode == "filter" else None

        vector_hits = self._store.search(question, s.candidate_k, hard_filter)
        similarity = dict(vector_hits)
        rankings = [[i for i, _ in vector_hits]]
        if s.use_keyword_search:
            allowed = (
                {i for i, c in self._chunks.items() if c["category"] == hard_filter}
                if hard_filter else None
            )
            rankings.append(self._keywords.search(question, s.candidate_k, allowed))

        scores: dict[str, float] = {}
        for ranking in rankings:
            for rank, chunk_id in enumerate(ranking, start=1):
                scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (RRF_K + rank)
        if category and s.category_mode == "boost":
            for chunk_id in scores:
                if self._chunks[chunk_id]["category"] == category:
                    scores[chunk_id] *= CATEGORY_BOOST

        ranked = sorted(scores, key=scores.get, reverse=True)
        if len(categories) > 1 and s.category_mode != "none":
            ranked = self._share_places(ranked, categories, s.top_k)
        top = ranked[: s.top_k]
        passages = [Passage(**self._chunks[i], similarity=similarity.get(i)) for i in top]
        best = max(similarity.values(), default=0.0)
        return Retrieval(passages, best, bool(passages) and best >= s.min_similarity)
