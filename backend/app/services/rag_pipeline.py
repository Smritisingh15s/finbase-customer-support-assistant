"""Question in, checked and cited answer out."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from .guardrails import renumber, split_citations, unsupported_numbers, without_citations
from .llm_service import LLM, Draft, LLMError
from .memory import ConversationMemory, needs_context
from .retriever import Passage, Retrieval, Retriever

log = logging.getLogger(__name__)

NOT_FOUND = (
    "I couldn't find information about this in the FinBase policy documents. "
    "Please contact FinBase customer support for help with it."
)
UNVERIFIED = (
    "I found related policy text, but I couldn't confirm the exact figures for an answer. "
    "Please read the passages below or contact FinBase customer support."
)
NO_LLM = "Written answers are turned off, so here are the closest passages from the policy documents."


@dataclass
class Answer:
    text: str
    status: str  # answered | not_found | unverified | passages_only
    sources: list[Passage] = field(default_factory=list)
    search_question: str = ""
    retrieval: Retrieval | None = None


class RagPipeline:
    def __init__(self, retriever: Retriever, llm: LLM | None, memory: ConversationMemory) -> None:
        self.retriever = retriever
        self.llm = llm
        self.memory = memory

    def ask(self, question: str, conversation_id: str | None = None) -> Answer:
        started = time.perf_counter()
        history = self.memory.history(conversation_id) if conversation_id else []
        standalone = self._standalone(question, history)
        retrieval = self.retriever.retrieve(standalone)

        if not retrieval.sufficient:
            answer = Answer(NOT_FOUND, "not_found")
        elif self.llm is None:
            answer = Answer(NO_LLM, "passages_only", retrieval.passages)
        else:
            answer = self._generate(standalone, retrieval.passages)
        answer.search_question, answer.retrieval = standalone, retrieval

        if conversation_id:
            # Save the resolved question, so a chain of follow-ups keeps its subject.
            self.memory.add(conversation_id, standalone, without_citations(answer.text))
        # The question itself is not logged: customers may type personal details.
        log.info(
            "status=%s similarity=%.2f sources=%d ms=%d", answer.status,
            retrieval.best_similarity, len(answer.sources), (time.perf_counter() - started) * 1000,
        )
        return answer

    def _standalone(self, question: str, history: list[tuple[str, str]]) -> str:
        if not history or not needs_context(question):
            return question
        if self.llm:
            try:
                return self.llm.rewrite(question, history)
            except LLMError:
                log.warning("Rewrite failed, joining the previous question instead")
        return f"{history[-1][0]} {question}"

    def _generate(self, question: str, passages: list[Passage]) -> Answer:
        correction = ""
        for _ in range(2):  # one draft, one correction
            draft: Draft = self.llm.answer(question, passages, correction)
            if not draft.answerable:
                return Answer(draft.answer.strip() or NOT_FOUND, "not_found")
            text, cited = renumber(split_citations(draft.answer), passages, draft.used_passages)
            if not cited:
                correction = "it cited no passage. Cite the passages that support each statement."
                continue
            invented = unsupported_numbers(text, question, cited)
            if not invented:
                return Answer(text, "answered", cited)
            log.warning("Draft had %d unsupported number(s)", len(invented))
            correction = (
                f"these numbers are not in the passages it cited: {', '.join(sorted(invented))}. "
                "Use only figures from the passages, and cite the passage each comes from."
            )
        return Answer(UNVERIFIED, "unverified", passages)
