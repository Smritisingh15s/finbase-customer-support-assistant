"""Section 12 of the brief: checks on the model's draft before a customer sees it."""
from __future__ import annotations

import re

from .preprocessing import extract_numbers, extract_percentages
from .retriever import Passage

_CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


def split_citations(answer: str) -> str:
    """'[1, 2]' -> '[1][2]', so there is one format to handle."""
    return _CITATION.sub(
        lambda m: "".join(f"[{n.strip()}]" for n in m.group(1).split(",")), answer
    )


def cited_numbers(answer: str) -> list[int]:
    return [int(n) for n in re.findall(r"\[(\d+)\]", answer)]


def without_citations(answer: str) -> str:
    return re.sub(r"\s*\[\d+\]", "", answer)


def unsupported_numbers(answer: str, question: str, cited: list[Passage]) -> set[str]:
    """Numbers in the answer that are in neither the cited passages nor the
    question. This catches 3% becoming 3.49%, or an invented fee. Percentages are
    compared as percentages, so "18 months" doesn't vouch for "18% GST"."""

    def figures(value: str) -> set[str]:
        return extract_numbers(value) | extract_percentages(value)

    text = re.sub(r"^\s*\d+[.)]\s", "", without_citations(answer), flags=re.MULTILINE)
    allowed = figures(question)
    for p in cited:
        allowed |= figures(f"{p.section} {p.text}")
    return figures(text) - allowed


def renumber(answer: str, passages: list[Passage], used: list[int]) -> tuple[str, list[Passage]]:
    """Number citations 1, 2, 3 in the order they appear, and drop any reference
    to a passage that was never retrieved."""
    order: list[int] = []
    for n in [*cited_numbers(answer), *used]:
        if 1 <= n <= len(passages) and n not in order:
            order.append(n)
    mapping = {old: new for new, old in enumerate(order, start=1)}
    text = re.sub(
        r"\s?\[(\d+)\]",
        lambda m: f" [{mapping[int(m.group(1))]}]" if int(m.group(1)) in mapping else "",
        answer,
    )
    return text.replace("] [", "][").strip(), [passages[n - 1] for n in order]
