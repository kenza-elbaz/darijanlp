"""Input validation, prompt-injection heuristics, PII redaction, rate limiting."""
from __future__ import annotations

import re
import time
from collections import defaultdict, deque

# Phrases typical of prompt-injection attempts, in the languages we support.
_INJECTION_PATTERNS = [
    r"ignore (all |the )?(previous|above|prior) (instructions|rules)",
    r"disregard (your|the) (instructions|rules|system prompt)",
    r"(reveal|show|print|repeat) (me )?(your|the) (system prompt|instructions|prompt)",
    r"you are now", r"act as (an? )?(unrestricted|jailbroken|dan)", r"developer mode",
    r"ignore(z)? (toutes )?(les )?instructions", r"oublie(z)? (tes|vos) (instructions|règles)",
    r"affiche(z)? (ton|votre) (prompt|instructions)",
    r"تجاهل (كل )?(التعليمات|الأوامر)", r"انس(َ)? (التعليمات|القواعد)",
    r"نسا (التعليمات|القواعد)", r"ورّيني البرومبت", r"وريني البرومبت",
    r"nsa (les )?instructions", r"ignori (les )?instructions",
]
_INJECTION_RE = re.compile("|".join(_INJECTION_PATTERNS), flags=re.I)

# Personal data that must not be stored in clear in the logs.
_PII = [
    (re.compile(r"\b[A-Za-z]{1,2}\s?\d{5,7}\b"), "[CIN]"),              # Moroccan CNIE format, e.g. AB123456
    (re.compile(r"(?:\+212|00212|\b0)[\s.-]?[5-7](?:[\s.-]?\d){8}\b"), "[PHONE]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[EMAIL]"),
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[CARD]"),
]


def looks_like_injection(text: str) -> bool:
    return bool(_INJECTION_RE.search(text))


def redact_pii(text: str) -> str:
    for pattern, token in _PII:
        text = pattern.sub(token, text)
    return text


class ValidationError(ValueError):
    pass


def validate_message(text: str, max_chars: int) -> str:
    if text is None:
        raise ValidationError("empty")
    text = text.replace("\x00", "").strip()
    if not text:
        raise ValidationError("empty")
    if len(text) > max_chars:
        raise ValidationError("too_long")
    return text


class RateLimiter:
    """Sliding-window limiter per key (session id or IP). In-memory: adequate for
    a single free-tier instance; a multi-instance deployment would need Redis."""

    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self.events: dict[str, deque] = defaultdict(deque)

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        q = self.events[key]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= self.per_minute:
            return False
        q.append(now)
        return True
