"""FastAPI application: chat API, feedback, issue reporting, health, admin stats,
and the static web interface."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import get_settings
from .db import Conversation, Database, Feedback, IssueReport, Message
from .pipeline.chat import ChatEngine
from .pipeline.corpus import load_corpus
from .pipeline.guard import RateLimiter, ValidationError, redact_pii, validate_message
from .pipeline.llm import LLMClient
from .pipeline.retrieval import HybridRetriever, load_embeddings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("darijanlp")
STATIC = Path(__file__).parent / "static"
APP_VERSION = "0.1.0"


def build_engine(settings) -> ChatEngine:
    procedures = load_corpus(settings.corpus_path)
    llm = LLMClient(settings)
    embeddings = load_embeddings(settings.embeddings_path)
    retriever = HybridRetriever(
        procedures, embeddings=embeddings,
        embed_query=llm.embed_query if settings.gemini_api_key else None,
        rrf_k=settings.rrf_k,
    )
    log.info("Corpus: %d procedures | dense retrieval: %s", len(procedures), retriever.dense_available)
    return ChatEngine(settings, retriever, llm)


def init_state(app: FastAPI) -> None:
    """Idempotent initialisation. Called from the lifespan hook (classic server)
    and lazily on the first request (serverless platforms such as Vercel do not
    guarantee that ASGI lifespan events are run)."""
    if getattr(app.state, "ready", False):
        return
    settings = get_settings()
    app.state.settings = settings
    app.state.db = Database(settings.database_url)
    app.state.engine = build_engine(settings)
    app.state.limiter = RateLimiter(settings.rate_limit_per_minute)
    app.state.ready = True


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.ready = False      # a (re)started server always gets fresh state
    init_state(app)
    yield


app = FastAPI(title="DarijaNLP", version=APP_VERSION, lifespan=lifespan)


@app.middleware("http")
async def ensure_initialised(request: Request, call_next):
    init_state(request.app)
    return await call_next(request)


class ChatIn(BaseModel):
    message: str = Field(..., max_length=5000)
    conversation_id: str | None = None
    lang: str | None = None          # "auto" or a reply-language code


class FeedbackIn(BaseModel):
    message_id: str
    rating: int = Field(..., ge=-1, le=1)
    comment: str | None = Field(None, max_length=1000)


class IssueIn(BaseModel):
    conversation_id: str | None = None
    category: str = Field("other", max_length=32)
    description: str = Field(..., min_length=3, max_length=2000)


ERRORS = {
    "empty": "Message vide / الرسالة خاوية.",
    "too_long": "Message trop long / الرسالة طويلة بزاف.",
    "rate_limited": "Trop de messages, réessayez dans une minute / بزاف ديال الرسائل، عاود من بعد دقيقة.",
}


@app.post("/api/chat")
def chat(payload: ChatIn, request: Request):
    st = request.app.state
    key = payload.conversation_id or (request.client.host if request.client else "anon")
    if not st.limiter.allow(key):
        return JSONResponse({"error": "rate_limited", "detail": ERRORS["rate_limited"]}, status_code=429)
    try:
        text = validate_message(payload.message, st.settings.max_message_chars)
    except ValidationError as exc:
        return JSONResponse({"error": str(exc), "detail": ERRORS[str(exc)]}, status_code=422)

    db: Database = st.db
    with db.session() as s:
        conv = s.get(Conversation, payload.conversation_id) if payload.conversation_id else None
        if conv is None:
            conv = Conversation()
            s.add(conv)
            s.commit()
        conv_id = conv.id
    history = db.history(conv_id, 2 * st.settings.history_turns)

    try:
        result = st.engine.respond(text, history, payload.lang)
    except Exception:  # last-resort guard: never leak a stack trace to the user
        log.exception("Unhandled error in pipeline")
        return JSONResponse({"error": "internal", "detail": "Erreur interne / وقع مشكل تقني."},
                            status_code=500)

    with db.session() as s:
        s.add(Message(conversation_id=conv_id, role="user", text=redact_pii(text)))
        bot = Message(
            conversation_id=conv_id, role="assistant", text=result.answer,
            reply_language=result.reply_language, intent=result.intent,
            latency_ms=result.latency_ms,
            meta={"detected": result.detected, "retrieval": result.retrieval,
                  "flags": result.flags, "provider": result.provider, "model": result.model,
                  "analysis": result.analysis},
        )
        s.add(bot)
        s.commit()
        message_id = bot.id
    return {
        "conversation_id": conv_id, "message_id": message_id, "answer": result.answer,
        "sources": result.sources, "reply_language": result.reply_language,
        "intent": result.intent, "detected": result.detected, "flags": result.flags,
        "latency_ms": result.latency_ms,
    }


@app.post("/api/feedback")
def feedback(payload: FeedbackIn, request: Request):
    with request.app.state.db.session() as s:
        if s.get(Message, payload.message_id) is None:
            raise HTTPException(404, "unknown message")
        s.add(Feedback(message_id=payload.message_id, rating=payload.rating,
                       comment=redact_pii(payload.comment) if payload.comment else None))
        s.commit()
    return {"ok": True}


@app.post("/api/report")
def report(payload: IssueIn, request: Request):
    with request.app.state.db.session() as s:
        s.add(IssueReport(conversation_id=payload.conversation_id, category=payload.category,
                          description=redact_pii(payload.description)))
        s.commit()
    return {"ok": True, "issues_url": request.app.state.settings.issues_url}


@app.get("/api/health")
def health(request: Request):
    eng = request.app.state.engine
    return {"status": "ok", "version": APP_VERSION,
            "procedures": len(eng.retriever.procedures),
            "dense_retrieval": eng.retriever.dense_available}


@app.get("/api/config")
def public_config(request: Request):
    return {"issues_url": request.app.state.settings.issues_url, "version": APP_VERSION}


@app.get("/api/admin/stats")
def stats(request: Request, x_admin_token: str = Header(default="")):
    token = request.app.state.settings.admin_token
    if not token or x_admin_token != token:
        raise HTTPException(401, "unauthorized")
    return request.app.state.db.stats()


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
