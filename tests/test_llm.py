import httpx
import respx

from app.config import Settings
from app.pipeline.llm import GROQ_URL, LLMClient

OK = {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"


def client(**kw):
    s = Settings(gemini_api_key="k", groq_api_key="g", llm_main_model="gemini-a",
                 llm_fallback_models="gemini-b,groq-c", llm_max_wait_s=1.0, **kw)
    return LLMClient(s, http=httpx.Client())


@respx.mock
def test_short_retry_hint_is_honoured():
    route = respx.post(URL.format("gemini-a")).mock(side_effect=[
        httpx.Response(429, text="Please retry in 0.1s"), httpx.Response(200, json=OK)])
    res = client().chat("sys", [{"role": "user", "content": "hi"}])
    assert res.model == "gemini-a" and route.call_count == 2


@respx.mock
def test_chain_moves_on_after_unavailable_and_long_waits():
    respx.post(URL.format("gemini-a")).mock(return_value=httpx.Response(503, text="high demand"))
    respx.post(URL.format("gemini-b")).mock(return_value=httpx.Response(429, text="try again in 60s"))
    respx.post(GROQ_URL).mock(return_value=httpx.Response(
        200, json={"choices": [{"message": {"content": "groq ok"}}]}))
    res = client().chat("sys", [{"role": "user", "content": "hi"}])
    assert res.provider == "groq" and res.text == "groq ok"
