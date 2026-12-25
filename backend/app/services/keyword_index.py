"""BM25 keyword search. It catches exact terms that vectors blur together, such as
error codes, clause numbers, '80TTB' or '₹5,000'."""
from __future__ import annotations

import re

from rank_bm25 import BM25Okapi

from .preprocessing import normalise_number

_TOKEN = re.compile(r"\d+(?:,\d+)*(?:\.\d+)?%?|[a-z]+(?:[-/][a-z0-9]+)*\d*", re.IGNORECASE)
_STOPWORDS = frozenset(
    "a an and any are as at be by can do does for from get give has have how i if in is it "
    "its me my of on or please tell that the their there this to was what when where which "
    "who will with would you your finbase".split()
)


def _stem(word: str) -> str:
    for suffix in ("ations", "ation", "ing", "ies", "ed", "es", "s", "al"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def tokenize(text: str) -> list[str]:
    tokens = []
    for raw in _TOKEN.findall(text.lower()):
        if raw[0].isdigit():
            tokens.append(normalise_number(raw.rstrip("%")) + ("%" if raw.endswith("%") else ""))
        elif raw not in _STOPWORDS:
            parts = [raw] if "-" not in raw and "/" not in raw else [raw, *re.split("[-/]", raw)]
            tokens.extend(_stem(p) for p in parts if p and p not in _STOPWORDS)
    return tokens


class KeywordIndex:
    def __init__(self, ids: list[str], texts: list[str]) -> None:
        self._ids = ids
        self._bm25 = BM25Okapi([tokenize(t) or [""] for t in texts]) if ids else None

    def search(self, query: str, k: int, allowed: set[str] | None = None) -> list[str]:
        tokens = tokenize(query)
        if not self._bm25 or not tokens:
            return []
        scored = zip(self._ids, self._bm25.get_scores(tokens))
        hits = [(i, s) for i, s in scored if s > 0 and (allowed is None or i in allowed)]
        hits.sort(key=lambda h: h[1], reverse=True)
        return [i for i, _ in hits[:k]]
