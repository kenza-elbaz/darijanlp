"""Persistence: conversations, messages, user feedback and issue reports.

SQLite locally, PostgreSQL in production (same SQLAlchemy models; selected by
DATABASE_URL). User text is stored *after* PII redaction only.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (JSON, DateTime, ForeignKey, Integer, String, Text,
                        create_engine, func, select)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    pass


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    role: Mapped[str] = mapped_column(String(16))           # user | assistant
    text: Mapped[str] = mapped_column(Text)                  # PII-redacted
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    reply_language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    intent: Mapped[str | None] = mapped_column(String(32), nullable=True)
    meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)   # detection, retrieval, flags
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Feedback(Base):
    __tablename__ = "feedback"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    message_id: Mapped[str] = mapped_column(ForeignKey("messages.id"), index=True)
    rating: Mapped[int] = mapped_column(Integer)             # +1 / -1
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class IssueReport(Base):
    __tablename__ = "issue_reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    category: Mapped[str] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


def normalize_db_url(url: str) -> str:
    """Hosting providers give "postgres://" or "postgresql://" URLs; SQLAlchemy
    would then look for psycopg2, which we do not install. Force psycopg v3."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


class Database:
    def __init__(self, url: str):
        url = normalize_db_url(url)
        if url.startswith("sqlite"):
            kwargs = {"connect_args": {"check_same_thread": False}}
        else:
            # small pool + liveness check: serverless instances are short-lived and
            # Neon suspends idle computes (scale-to-zero)
            kwargs = {"pool_pre_ping": True, "pool_size": 2, "max_overflow": 2, "pool_recycle": 280,
                      # Neon's "-pooler" endpoint is PgBouncer (transaction mode): disable
                      # psycopg's automatic server-side prepared statements
                      "connect_args": {"prepare_threshold": None}}
        self.engine = create_engine(url, **kwargs)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(self.engine, expire_on_commit=False)

    def session(self) -> Session:
        return self.Session()

    def history(self, conversation_id: str, limit_messages: int) -> list[dict]:
        with self.session() as s:
            rows = s.scalars(
                select(Message).where(Message.conversation_id == conversation_id)
                .order_by(Message.created_at.desc()).limit(limit_messages)
            ).all()
        return [{"role": m.role, "content": m.text} for m in reversed(rows)]

    def stats(self) -> dict:
        with self.session() as s:
            n_conv = s.scalar(select(func.count(Conversation.id)))
            n_msg = s.scalar(select(func.count(Message.id)).where(Message.role == "assistant"))
            pos = s.scalar(select(func.count(Feedback.id)).where(Feedback.rating > 0))
            neg = s.scalar(select(func.count(Feedback.id)).where(Feedback.rating < 0))
            issues = s.scalar(select(func.count(IssueReport.id)))
            avg_latency = s.scalar(select(func.avg(Message.latency_ms)).where(Message.role == "assistant"))
            langs = dict(s.execute(
                select(Message.reply_language, func.count()).where(Message.role == "assistant")
                .group_by(Message.reply_language)).all())
            intents = dict(s.execute(
                select(Message.intent, func.count()).where(Message.role == "assistant")
                .group_by(Message.intent)).all())
        return {"conversations": n_conv, "answers": n_msg, "feedback_positive": pos,
                "feedback_negative": neg, "issue_reports": issues,
                "avg_latency_ms": round(avg_latency or 0), "reply_languages": langs,
                "intents": intents}
