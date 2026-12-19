from unittest.mock import Mock
import pytest
import fakeredis
import redis
from fastapi.testclient import TestClient
import app
from demo import DemoReader
from retrieval import Search, chunks, fuse
from verify import examples, facts
from workflow import build_graph, run, REFUSAL


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(app, "MODE", "demo")
    monkeypatch.delenv("REDIS_URL", raising=False)
    with TestClient(app.app) as c:
        yield c


@pytest.mark.parametrize("case,fact", list(zip(examples, facts)))
def test_examples(client, case, fact):
    r = client.post("/api/ask", json={"question": case["question"]})
    assert r.status_code == 200
    out = r.json()
    if fact:
        assert out["source"]["doc_id"] == case["expected_doc_id"]
        assert fact in out["answer"] and out["answer"] in out["source"]["text"]
    else:
        assert out["source"] is None and out["answer"] == REFUSAL


def test_all_words_survive():
    parts = chunks(app.DOCS)
    for d in app.DOCS:
        texts = [p["text"] for p in parts if p["doc_id"] == d["doc_id"]]
        assert all(t in d["content"] for t in texts)
        assert all(s in " ".join(texts) for s in d["content"].split(". "))


def test_fusion():
    assert fuse([1, 2], [3, 2])[0] == 2


@pytest.mark.parametrize("bad", [" ", "", "x"*301, None, 42])
def test_validation(client, bad):
    assert client.post("/api/ask", json={"question": bad}).status_code == 422


def test_near_miss(client):
    for plan, supported in [("annual", True), ("monthly", False)]:
        out = client.post("/api/ask", json={"question": f"Can I get a refund on a {plan} plan?"}).json()
        assert bool(out["source"]) == supported
        if supported:
            assert "30 days" in out["answer"]
        else:
            assert len(out["trace"]) == 2


def test_retry_preserves_question():
    search, reader = Mock(), Mock()
    row = {"text": "An example.", "id": "test"}
    search.retrieve.return_value = [row]
    reader.evaluate.side_effect = [None, row]
    reader.rewrite.return_value = "new wording"
    reader.generate.return_value = row["text"]
    out = run(build_graph(search, reader), "original")
    assert out["answer"] == row["text"]
    search.retrieve.assert_called_with("new wording", "original")
    reader.evaluate.assert_called_with("original", [row])
    reader.rewrite.assert_called_once()


def test_false_citation():
    reader = DemoReader()
    reader.generate = lambda q, row: "You may export 500,000 rows."
    out = run(build_graph(Search(app.DOCS), reader), "CSV row limit")
    assert out["answer"] == REFUSAL and not out["source"]


def test_cache_and_version(monkeypatch):
    cache = fakeredis.FakeRedis()
    graph = build_graph(Search(app.DOCS), DemoReader())
    q = "What is the CSV row limit?"
    assert app.answer(q, graph, cache)["cache"] == "miss"
    assert app.answer(q, graph, cache)["cache"] == "hit"
    assert not app.answer(q, graph, cache)["trace"]
    docs = [dict(d, content=d["content"].replace("10,000", "12,000")) for d in app.DOCS]
    monkeypatch.setattr(app, "DOCS", docs)
    out = app.answer(q, build_graph(Search(docs), DemoReader()), cache)
    assert out["cache"] == "miss" and "12,000" in out["answer"]


def test_cache_outage():
    cache = Mock()
    cache.get.side_effect = redis.ConnectionError()
    result = app.answer("CSV row limit", build_graph(Search(app.DOCS), DemoReader()), cache)
    assert result["cache"] == "unavailable" and "10,000" in result["answer"]


def test_failure_is_not_a_refusal(client):
    broken = Mock()
    broken.invoke.side_effect = RuntimeError("private details")
    app.app.state.graph = broken
    r = client.post("/api/ask", json={"question": "How to export?"})
    assert r.status_code == 503 and "private details" not in r.text


def test_unsupported_qualifier_survives_retry(client):
    for q in ["How do I reset my Salesforce password?", "Is SSO available on Growth?",
              "What are API limits for Starter?", "Can I export to PDF?", "limit"]:
        out = client.post("/api/ask", json={"question": q}).json()
        assert out["source"] is None, q
        assert len(out["trace"]) == 2


def test_chips(client):
    for q, fact in [("What is the CSV row limit?", "10,000"),
                    ("Can I get an annual refund?", "30 days"),
                    ("Can I connect to Salesforce?", REFUSAL)]:
        assert fact in client.post("/api/ask", json={"question": q}).json()["answer"]


def test_normalized_cache_key():
    assert app.cache_key("  API  Growth ") == app.cache_key("api growth")
    assert app.cache_key("Growth") != app.cache_key("Enterprise")


@pytest.mark.parametrize("accepted", [True, False])
def test_rewrite_cache_is_only_evidence(accepted):
    cache = fakeredis.FakeRedis()
    saved_q = "Can I get an annual refund?"
    app.answer(saved_q, build_graph(Search(app.DOCS), DemoReader()), cache)
    search, reader = Mock(), Mock()
    search.retrieve.return_value = []
    reader.rewrite.return_value = saved_q
    reader.evaluate.side_effect = lambda q, rows: rows[0] if accepted else None
    reader.generate.side_effect = lambda q, row: row["text"]
    graph = build_graph(search, reader, lambda q: app.lookup(cache, q))
    original = "Refund for yearly plan?" if accepted else "Refund for monthly plan?"
    out = app.answer(original, graph, cache)
    assert reader.evaluate.call_args.args[0] == original
    assert bool(out["source"]) == accepted
    assert search.retrieve.call_count == (1 if accepted else 2)
    assert out["trace"][1]["rewrite_cache"] == ("passage accepted" if accepted else "passage rejected")
    assert bool(cache.get(app.cache_key(original))) == accepted
