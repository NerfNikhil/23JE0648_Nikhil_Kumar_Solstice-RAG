"""API and cache. Run with python -m uvicorn app:app."""
import hashlib
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from threading import BoundedSemaphore

import redis
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from demo import DemoReader
from retrieval import Search
from workflow import build_graph, run

ROOT = Path(__file__).parent
DOCS = json.loads((ROOT / "data/docs.json").read_text(encoding="utf-8"))["docs"]
MODE = os.getenv("MODE", "demo")
SLOTS = BoundedSemaphore(2)


def version(docs):
    settings = [docs, MODE, os.getenv("LLM_MODEL"), os.getenv("EMBED_MODEL"),
                os.getenv("RERANK_MODEL"), os.getenv("GEMINI_MODEL"),
                os.getenv("GEMINI_EMBED_MODEL"), "pipeline-v2"]
    return hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()[:16]


def setup():
    if MODE == "demo":
        return Search(DOCS), DemoReader()
    if MODE == "gemini":
        from models import Gemini
        from qdrant_client import QdrantClient
        reader = Gemini()
        return Search(DOCS, reader, QdrantClient(":memory:"), "solstice_" + version(DOCS)), reader
    if MODE != "full":
        raise ValueError("MODE must be demo, full or gemini")
    from models import BGE, Mistral
    from qdrant_client import QdrantClient
    url = os.getenv("QDRANT_URL")
    db = (QdrantClient(url=url, api_key=os.getenv("QDRANT_API_KEY"))
          if url else QdrantClient(":memory:"))
    return Search(DOCS, BGE(), db, "solstice_" + version(DOCS)), Mistral()


@asynccontextmanager
async def lifespan(app):
    search, reader = setup()
    url = os.getenv("REDIS_URL")
    app.state.cache = redis.from_url(url, socket_timeout=1, socket_connect_timeout=1) if url else None
    app.state.graph = build_graph(search, reader, lambda q: lookup(app.state.cache, q))
    yield
    if search.db:
        search.db.close()
    if app.state.cache is not None:
        app.state.cache.close()


app = FastAPI(title="Solstice Help", lifespan=lifespan)


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=2, max_length=300)


@app.get("/api/health")
def health():
    return {"mode": MODE, "version": version(DOCS), "articles": len(DOCS)}


@app.get("/api/articles")
def articles():
    return DOCS


def cache_key(question):
    # Keep plan names, numbers and punctuation. Ignore extra spaces and case.
    cleaned = " ".join(question.lower().split())
    digest = hashlib.sha256(cleaned.encode()).hexdigest()
    return f"qa:v2:{version(DOCS)}:{digest}"


def lookup(cache, question):
    if cache is None:
        return None, "off"
    try:
        value = cache.get(cache_key(question))
        return (json.loads(value), "hit") if value else (None, "miss")
    except (redis.RedisError, ValueError):
        return None, "unavailable"


def answer(question, graph, cache):
    saved, status = lookup(cache, question)
    if saved:
        return {**saved, "cache": "hit", "trace": []}

    result = run(graph, question)
    if result["source"] and status == "miss":
        try:
            safe = {k: result[k] for k in ("answer", "source")}
            cache.setex(cache_key(question), 3600, json.dumps(safe))
        except redis.RedisError:
            status = "unavailable"
    return {**result, "cache": status}


@app.post("/api/ask")
def ask(body: Question):
    if not SLOTS.acquire(blocking=False):
        raise HTTPException(429, "Busy. Please try again shortly.")
    start = time.perf_counter()
    try:
        result = answer(body.question, app.state.graph, app.state.cache)
        return {**result, "mode": MODE, "ms": round((time.perf_counter() - start) * 1000)}
    except Exception as error:
        logging.error("Request failed: %s", type(error).__name__)
        raise HTTPException(503, "Search is unavailable. Please browse the articles or retry.") from None
    finally:
        SLOTS.release()


# Register after API routes so /api/ask always reaches the Python handler.
if (ROOT / "frontend/dist").exists():
    app.mount("/", StaticFiles(directory=ROOT / "frontend/dist", html=True), name="ui")
