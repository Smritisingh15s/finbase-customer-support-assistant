"""Start with:  uvicorn app.main:app --reload   (from the backend folder)"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import BACKEND_DIR, Settings, get_settings
from .routes.chat import RateLimiter, router
from .services.embeddings import get_embedder
from .services.ingestion import sync_index
from .services.llm_service import LLM, GeminiLLM
from .services.memory import ConversationMemory
from .services.rag_pipeline import RagPipeline
from .services.retriever import Retriever
from .services.vector_store import VectorStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger(__name__)

FRONTEND_BUILD = BACKEND_DIR.parent / "frontend" / "dist"


def build_llm(settings: Settings) -> LLM | None:
    if not settings.llm_api_key:
        log.warning("LLM_API_KEY is not set: the app will show passages, not written answers.")
        return None
    return GeminiLLM(settings.llm_api_key, settings.llm_model, settings.llm_timeout_seconds)


def create_app(settings: Settings | None = None, llm: LLM | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = VectorStore(
            settings.vector_db_path, get_embedder(settings.embedding_backend),
            settings.chunk_size, settings.chunk_overlap,
        )
        # Unchanged PDFs are skipped, so this is quick on a normal start.
        app.state.index_report = sync_index(store, settings)
        app.state.settings = settings
        app.state.store = store
        app.state.limiter = RateLimiter(settings.requests_per_minute)
        app.state.pipeline = RagPipeline(
            Retriever(store, settings), llm or build_llm(settings),
            ConversationMemory(settings.memory_turns),
        )
        yield

    app = FastAPI(title="FinBase Customer Support Assistant", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.frontend_url.split(",") if o.strip()],
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type"],
    )
    app.include_router(router)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
        message = exc.errors()[0]["msg"].removeprefix("Value error, ")
        return JSONResponse({"detail": message}, status_code=422)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled error", exc_info=exc)
        return JSONResponse({"detail": "Something went wrong on our side. Try again."}, status_code=500)

    # In production the built React app is served from the same address as the API.
    if FRONTEND_BUILD.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND_BUILD, html=True), name="frontend")
    else:
        @app.get("/")
        def home() -> dict[str, str]:
            return {"message": "FinBase API is running", "docs": "/docs"}
    return app


app = create_app()
