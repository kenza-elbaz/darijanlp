from fastapi.testclient import TestClient

from app import main
from app.pipeline.chat import ChatEngine
from app.pipeline.retrieval import HybridRetriever

from .conftest import PROCS, FakeLLM


def make_client(settings, monkeypatch, llm=None):
    settings.rate_limit_per_minute = 3
    settings.admin_token = "secret"
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr(main, "build_engine",
                        lambda s: ChatEngine(s, HybridRetriever(PROCS), llm or FakeLLM(
                            analysis={"intent": "procedure_question", "query_msa": "جواز السفر البيومتري"},
                            answers=["Il faut la CNIE et le timbre [P1]."])))
    return TestClient(main.app)


def test_chat_flow_feedback_and_report(settings, monkeypatch):
    with make_client(settings, monkeypatch) as c:
        r = c.post("/api/chat", json={"message": "Quels documents pour le passeport ? tel 0612345678"})
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["sources"][0]["id"] == "P-PASS"
        r2 = c.post("/api/chat", json={"message": "et le prix ?", "conversation_id": data["conversation_id"]})
        assert r2.json()["conversation_id"] == data["conversation_id"]
        assert c.post("/api/feedback", json={"message_id": data["message_id"], "rating": 1}).json()["ok"]
        assert c.post("/api/feedback", json={"message_id": "nope", "rating": 1}).status_code == 404
        assert c.post("/api/report", json={"category": "bug", "description": "ça plante"}).json()["ok"]
        # PII never stored in clear
        db = main.app.state.db
        hist = db.history(data["conversation_id"], 10)
        assert all("0612345678" not in m["content"] for m in hist)
        stats = c.get("/api/admin/stats", headers={"x-admin-token": "secret"}).json()
        assert stats["answers"] == 2 and stats["feedback_positive"] == 1 and stats["issue_reports"] == 1
        assert c.get("/api/admin/stats").status_code == 401


def test_validation_and_rate_limit(settings, monkeypatch):
    with make_client(settings, monkeypatch) as c:
        assert c.post("/api/chat", json={"message": "   "}).status_code == 422
        assert c.post("/api/chat", json={"message": "x" * 1500}).status_code == 422
        codes = [c.post("/api/chat", json={"message": "passeport", "conversation_id": "same"}).status_code
                 for _ in range(4)]
        assert codes[-1] == 429


def test_health_and_index(settings, monkeypatch):
    with make_client(settings, monkeypatch) as c:
        h = c.get("/api/health").json()
        assert h["status"] == "ok" and h["procedures"] == 3
        assert "DarijaNLP" in c.get("/").text


def test_internal_error_is_not_leaked(settings, monkeypatch):
    class Boom(FakeLLM):
        def chat_json(self, *a, **k):
            raise ZeroDivisionError("secret stack")
    with make_client(settings, monkeypatch, llm=Boom()) as c:
        r = c.post("/api/chat", json={"message": "passeport"})
        assert r.status_code == 500 and "secret" not in r.text


def test_db_url_forces_psycopg3():
    from app.db import normalize_db_url
    assert normalize_db_url("postgres://u:p@h/db").startswith("postgresql+psycopg://")
    assert normalize_db_url("postgresql://u:p@h/db?sslmode=require") == "postgresql+psycopg://u:p@h/db?sslmode=require"
    assert normalize_db_url("sqlite:///x.db") == "sqlite:///x.db"


def test_works_without_lifespan(settings, monkeypatch):
    # serverless: no lifespan event -> the middleware must initialise lazily
    from app.main import app as fresh
    fresh.state.ready = False
    make_client(settings, monkeypatch)
    c = TestClient(fresh)          # not used as context manager => no lifespan
    assert c.get("/api/health").json()["status"] == "ok"
