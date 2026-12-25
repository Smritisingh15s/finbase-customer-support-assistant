import threading
import time
import uuid
from collections import deque

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from ..config import DOCUMENTS
from ..schemas.chat_schema import ChatRequest, ChatResponse, Health, Source
from ..services.llm_service import LLMError
from ..services.retriever import Passage

router = APIRouter(prefix="/api")


class RateLimiter:
    """A limit for the whole app, so one script can't use up the LLM quota."""

    def __init__(self, per_minute: int) -> None:
        self._per_minute = per_minute
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()

    def allow(self) -> bool:
        now = time.monotonic()
        with self._lock:
            while self._calls and now - self._calls[0] > 60:
                self._calls.popleft()
            if len(self._calls) >= self._per_minute:
                return False
            self._calls.append(now)
            return True


def _source(number: int, p: Passage) -> Source:
    return Source(
        number=number, document=p.source, title=p.title, section=p.section,
        clause=p.clause or None, page=p.page, page_end=p.page_end,
        effective=p.effective or None, repeats=p.repeats, excerpt=p.text, kind=p.kind,
        url=f"/api/documents/{p.source}#page={p.page}",
        relevance=round(max(0.0, min(1.0, p.similarity)), 2) if p.similarity is not None else None,
    )


# These are plain functions, not async: FastAPI runs them in a thread pool, so a
# slow model call doesn't block other customers.
@router.post("/chat", response_model=ChatResponse)
def chat(body: ChatRequest, request: Request) -> ChatResponse:
    state = request.app.state
    limit = state.settings.max_question_chars
    if len(body.question) > limit:
        raise HTTPException(422, f"Keep the question under {limit} characters.")
    if state.store.count() == 0:
        raise HTTPException(503, "The policy documents haven't been loaded yet.")
    if not state.limiter.allow():
        raise HTTPException(429, "Too many questions right now. Try again in a minute.")

    conversation_id = body.conversation_id or uuid.uuid4().hex
    try:
        answer = state.pipeline.ask(body.question, conversation_id)
    except LLMError as exc:
        raise HTTPException(502, "The answer service isn't responding. Try again in a moment.") from exc
    return ChatResponse(
        answer=answer.text, status=answer.status, grounded=answer.status == "answered",
        sources=[_source(n, p) for n, p in enumerate(answer.sources, start=1)],
        conversation_id=conversation_id,
    )


@router.delete("/chat/{conversation_id}", status_code=204)
def reset(conversation_id: str, request: Request) -> None:
    request.app.state.pipeline.memory.clear(conversation_id)


@router.get("/documents/{name}")
def document(name: str, request: Request) -> FileResponse:
    path = request.app.state.settings.data_dir / name
    if name not in DOCUMENTS or not path.exists():
        raise HTTPException(404, "No such document.")
    return FileResponse(path, media_type="application/pdf", content_disposition_type="inline")


@router.get("/health", response_model=Health)
def health(request: Request) -> Health:
    state = request.app.state
    count = state.store.count()
    return Health(
        status="ok" if count else "no_documents", chunks=count,
        documents=state.index_report, written_answers=state.pipeline.llm is not None,
    )
