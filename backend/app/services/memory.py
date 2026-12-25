"""Section 8 of the brief: short-term conversation memory.

History is used only to understand a follow-up question. Facts always come from a
new search. It lives in RAM, so a restart clears it.
"""
from __future__ import annotations

import re
import threading
from collections import OrderedDict, deque

from .retriever import detect_categories

_CUES = re.compile(
    r"^(?:and|also|but|so|ok(?:ay)?|then|what about|how about|what if|why|same for)\b"
    r"|\b(?:it|its|that|this|those|these|they|them|one|same|above|instead)\b",
    re.IGNORECASE,
)


def needs_context(question: str) -> bool:
    """True when a question may lean on earlier turns: it has a pointing word, or
    it names no product."""
    return bool(_CUES.search(question)) or not detect_categories(question)


class ConversationMemory:
    def __init__(self, max_turns: int, max_sessions: int = 500) -> None:
        self._max_turns = max_turns
        self._max_sessions = max_sessions
        self._sessions: OrderedDict[str, deque[tuple[str, str]]] = OrderedDict()
        self._lock = threading.Lock()

    def history(self, conversation_id: str) -> list[tuple[str, str]]:
        with self._lock:
            return list(self._sessions.get(conversation_id, ()))

    def add(self, conversation_id: str, question: str, answer: str) -> None:
        with self._lock:
            turns = self._sessions.setdefault(conversation_id, deque(maxlen=self._max_turns))
            turns.append((question, answer))
            self._sessions.move_to_end(conversation_id)
            while len(self._sessions) > self._max_sessions:
                self._sessions.popitem(last=False)

    def clear(self, conversation_id: str) -> None:
        with self._lock:
            self._sessions.pop(conversation_id, None)
