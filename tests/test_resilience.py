from unittest.mock import Mock
import pytest
import app
from fastapi.testclient import TestClient
from models import Gemini, LineRange
from workflow import complete_quote
from verify import examples, facts

def test_outage(monkeypatch):
    monkeypatch.setattr(app, "MODE", "demo")
    monkeypatch.delenv("REDIS_URL", raising=False)
    with TestClient(app.app) as client:
        monkeypatch.setattr(app, "MODE", "gemini")
        app.app.state.graph = Mock()
        app.app.state.graph.invoke.side_effect = TimeoutError()
        for case, fact in zip(examples, facts):
            r = client.post("/api/ask", json={"question":case["question"]})
            if not fact:
                assert r.status_code == 503
                continue
            out = r.json()
            assert out["mode"] == "fallback" and out["cache"] == "off"
            assert out["source"]["doc_id"] == case["expected_doc_id"]
            assert fact in out["answer"]
        for q in ["Can I get a refund on a monthly plan?", "What is Nikhil's college?"]:
            assert client.post("/api/ask", json={"question":q}).status_code == 503

@pytest.mark.parametrize("doc_id,fact", [("D-01","15 minutes"),("D-06","60 requests per minute")])
def test_copy_article_sentence(doc_id, fact):
    reader = Gemini.__new__(Gemini)
    def choose(schema, task, question, sentences):
        n = next(n for n,t in sentences.items() if fact in t)
        return LineRange(first=n,last=n)
    reader.ask = choose
    row = next(r for r in app.Search(app.DOCS).rows if r["doc_id"] == doc_id and fact in r["text"])
    quote = reader.generate("question",row)
    assert complete_quote(quote,row["text"]) and fact in quote
    reader.ask = lambda *a, **kw: LineRange(first=1,last=999)
    assert reader.generate("question",row) == ""
