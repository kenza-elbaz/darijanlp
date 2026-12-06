"""LLM access through free-tier APIs, with provider fallback.

Primary: Google Gemini API (generateContent / batchEmbedContents).
Fallback: Groq (OpenAI-compatible chat completions).

Free tiers return HTTP 429 when the quota is exhausted; a fallback provider
turns that hard failure into a transparent switch. Both are called over plain
HTTP with httpx (no vendor SDK), which keeps the dependency footprint small and
makes the calls easy to mock in tests.
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass

import httpx
import numpy as np

from ..config import Settings

log = logging.getLogger(__name__)

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:{method}"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


class LLMError(RuntimeError):
    def __init__(self, msg: str, status: int | None = None, retry_after: float | None = None):
        super().__init__(msg)
        self.status = status
        self.retry_after = retry_after


def _retry_hint(text: str) -> float | None:
    m = re.search(r"(?:try again in|retry in|retryDelay\W+)\s*([\d.]+)\s*s", text)
    return float(m.group(1)) if m else None


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    latency_ms: int


def _extract_json(text: str) -> dict:
    """Parse a JSON object even if the model wrapped it in ``` fences."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.S)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise LLMError(f"No JSON object in model output: {text[:200]!r}")
    return json.loads(text[start:end + 1])


class LLMClient:
    def __init__(self, settings: Settings, http: httpx.Client | None = None):
        self.s = settings
        self.http = http or httpx.Client(timeout=settings.llm_timeout_s)

    # ------------------------------------------------------------------ chat
    def _gemini(self, model: str, system: str, messages: list[dict],
                json_mode: bool, temperature: float) -> str:
        if not self.s.gemini_api_key:
            raise LLMError("GEMINI_API_KEY not set")
        contents = [
            {"role": "model" if m["role"] == "assistant" else "user",
             "parts": [{"text": m["content"]}]}
            for m in messages
        ]
        body = {
            "contents": contents,
            "systemInstruction": {"parts": [{"text": system}]},
            "generationConfig": {"temperature": temperature},
        }
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
        r = self.http.post(
            GEMINI_URL.format(model=model, method="generateContent"),
            headers={"x-goog-api-key": self.s.gemini_api_key},
            json=body,
        )
        if r.status_code != 200:
            raise LLMError(f"Gemini HTTP {r.status_code}: {r.text[:300]}", r.status_code, _retry_hint(r.text))
        data = r.json()
        try:
            parts = data["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts)
        except (KeyError, IndexError) as exc:
            # e.g. blocked by safety filters: no content returned
            raise LLMError(f"Gemini returned no content: {json.dumps(data)[:300]}") from exc

    def _groq(self, model: str, system: str, messages: list[dict],
              json_mode: bool, temperature: float) -> str:
        if not self.s.groq_api_key:
            raise LLMError("GROQ_API_KEY not set")
        body = {
            "model": model,
            "messages": [{"role": "system", "content": system}] + messages,
            "temperature": temperature,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        r = self.http.post(
            GROQ_URL,
            headers={"Authorization": f"Bearer {self.s.groq_api_key}"},
            json=body,
        )
        if r.status_code != 200:
            raise LLMError(f"Groq HTTP {r.status_code}: {r.text[:300]}", r.status_code, _retry_hint(r.text))
        return r.json()["choices"][0]["message"]["content"]

    def chat(self, system: str, messages: list[dict], *, model: str | None = None,
             json_mode: bool = False, temperature: float | None = None) -> LLMResult:
        """Try each model of the chain in order (primary, then fallbacks).

        A model that answers 429/503 with a short retry hint is retried once
        after that delay (bounded by llm_max_wait_s): free tiers throttle per
        minute, so a brief wait is often cheaper than a weaker fallback."""
        temperature = self.s.llm_temperature if temperature is None else temperature
        chain = [model or self.s.llm_main_model] + [
            m.strip() for m in self.s.llm_fallback_models.split(",") if m.strip()]
        chain = list(dict.fromkeys(chain))
        errors = []
        for mdl in chain:
            provider, fn = (("gemini", self._gemini) if mdl.startswith(("gemini", "gemma"))
                            else ("groq", self._groq))
            for attempt in range(2):
                t0 = time.perf_counter()
                try:
                    text = fn(mdl, system, messages, json_mode, temperature)
                    return LLMResult(text, provider, mdl, int((time.perf_counter() - t0) * 1000))
                except LLMError as exc:
                    log.warning("%s/%s failed: %s", provider, mdl, str(exc)[:160])
                    errors.append(f"{provider}/{mdl}: {str(exc)[:120]}")
                    wait = exc.retry_after
                    if (attempt == 0 and exc.status in (429, 503) and wait is not None
                            and wait <= self.s.llm_max_wait_s):
                        time.sleep(wait + 0.5)
                        continue
                    break
                except (httpx.HTTPError, KeyError, ValueError) as exc:
                    log.warning("%s/%s failed: %s", provider, mdl, exc)
                    errors.append(f"{provider}/{mdl}: {exc}")
                    break
        raise LLMError(" | ".join(errors))

    def chat_json(self, system: str, messages: list[dict], **kw) -> tuple[dict, LLMResult]:
        res = self.chat(system, messages, json_mode=True, **kw)
        return _extract_json(res.text), res

    # ------------------------------------------------------------ embeddings
    def embed(self, texts: list[str], task: str = "RETRIEVAL_QUERY") -> np.ndarray:
        if not self.s.gemini_api_key:
            raise LLMError("GEMINI_API_KEY not set")
        model = self.s.embedding_model
        out = []
        for i in range(0, len(texts), 100):  # API batch limit
            batch = texts[i:i + 100]
            body = {"requests": [{
                "model": f"models/{model}",
                "content": {"parts": [{"text": t}]},
                "taskType": task,
                "outputDimensionality": self.s.embedding_dim,
            } for t in batch]}
            r = self.http.post(
                GEMINI_URL.format(model=model, method="batchEmbedContents"),
                headers={"x-goog-api-key": self.s.gemini_api_key},
                json=body,
            )
            if r.status_code == 429 and self.s.embedding_retries:
                # per-minute embedding quota: wait and retry rather than silently
                # degrading to BM25 (which would corrupt dense-retrieval measurements)
                for _ in range(self.s.embedding_retries):
                    time.sleep(_retry_hint(r.text) or 10)
                    r = self.http.post(
                        GEMINI_URL.format(model=model, method="batchEmbedContents"),
                        headers={"x-goog-api-key": self.s.gemini_api_key}, json=body)
                    if r.status_code != 429:
                        break
            if r.status_code != 200:
                raise LLMError(f"Embedding HTTP {r.status_code}: {r.text[:300]}", r.status_code)
            out.extend(e["values"] for e in r.json()["embeddings"])
        return np.asarray(out, dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed([text], task="RETRIEVAL_QUERY")[0]
