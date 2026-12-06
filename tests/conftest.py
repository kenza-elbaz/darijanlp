import json

import pytest

from app.config import Settings
from app.pipeline.corpus import Procedure
from app.pipeline.llm import LLMError, LLMResult

PROCS = [
    Procedure(id="P-CIN", title="البطاقة الوطنية للتعريف الإلكترونية", url="https://www.idarati.ma/x/cin",
              purpose="إثبات الهوية", documents=["نسخة موجزة من رسم الولادة", "شهادة الإقامة", "صورة فوتوغرافية"],
              delay="30 يوما", cost="75 درهم"),
    Procedure(id="P-PASS", title="الحصول على جواز السفر البيومتري بالنسبة للأشخاص الراشدين بالمغرب",
              url="https://www.idarati.ma/x/pass", documents=["البطاقة الوطنية", "واجبات التنبر"],
              delay="15 يوما", cost="500 درهم"),
    Procedure(id="P-CASIER", title="الحصول على بطاقة السجل العدلي", url="https://www.idarati.ma/x/casier",
              documents=["نسخة من البطاقة الوطنية"], delay="فوري", cost="10 دراهم"),
]


class FakeLLM:
    """Scriptable stand-in for LLMClient."""

    def __init__(self, analysis=None, answers=None, fail=False):
        self.analysis = analysis or {}
        self.answers = list(answers or ["الجواب [P1]"])
        self.fail = fail
        self.calls = []

    def chat_json(self, system, messages, **kw):
        self.calls.append(("analysis", messages))
        if self.fail:
            raise LLMError("down")
        return self.analysis, LLMResult(json.dumps(self.analysis), "fake", "fake", 1)

    def chat(self, system, messages, **kw):
        self.calls.append(("answer", messages))
        if self.fail:
            raise LLMError("down")
        text = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return LLMResult(text, "fake", "fake-model", 1)

    def embed_query(self, text):
        raise LLMError("no embeddings in tests")


@pytest.fixture
def settings(tmp_path):
    return Settings(database_url=f"sqlite:///{tmp_path / 'test.db'}", gemini_api_key="",
                    groq_api_key="", corpus_path=tmp_path / "none.jsonl",
                    embeddings_path=tmp_path / "none.npy")
