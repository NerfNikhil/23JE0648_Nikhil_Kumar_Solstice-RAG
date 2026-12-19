"""API, versioned response cache and admin-managed knowledge base."""
import hashlib
import hmac
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from threading import BoundedSemaphore, RLock

import redis
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from scan_ocr import OCRFailure
from demo import DemoReader
from retrieval import Search
from uploads import MAX_BYTES, STORE_KEY, extract_document, validate_collection
from workflow import build_graph, run

ROOT = Path(__file__).parent
DOCS = json.loads((ROOT / "data/docs.json").read_text(encoding="utf-8"))["docs"]
MODE = os.getenv("MODE", "demo")
SLOTS = BoundedSemaphore(2)
INDEX_LOCK = RLock()


def version(docs):
    settings = [docs, MODE, os.getenv("LLM_MODEL"), os.getenv("EMBED_MODEL"),
                os.getenv("RERANK_MODEL"), os.getenv("GEMINI_MODEL"),
                os.getenv("GEMINI_EMBED_MODEL"), "pipeline-v5"]
    return hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()[:16]


def setup(docs=None):
    docs = DOCS if docs is None else docs
    if MODE == "demo":
        return Search(docs), DemoReader()
    if MODE == "gemini":
        from models import Gemini
        from qdrant_client import QdrantClient
        reader = Gemini()
        db = QdrantClient(":memory:")
        try:
            return Search(docs, reader, db, "solstice_" + version(docs)), reader
        except Exception:
            db.close()
            raise
    if MODE != "full":
        raise ValueError("MODE must be demo, full or gemini")
    from models import BGE, Mistral
    from qdrant_client import QdrantClient
    url = os.getenv("QDRANT_URL")
    db = (QdrantClient(url=url, api_key=os.getenv("QDRANT_API_KEY"))
          if url else QdrantClient(":memory:"))
    try:
        return Search(docs, BGE(), db, "solstice_" + version(docs)), Mistral()
    except Exception:
        db.close()
        raise


def graph_for(search, reader, cache, docs):
    v = version(docs)
    return build_graph(search, reader, lambda q: lookup(cache, q, v))


@asynccontextmanager
async def lifespan(app):
    url = os.getenv("REDIS_URL")
    cache = redis.from_url(url, socket_timeout=2, socket_connect_timeout=2) if url else None
    app.state.cache = cache
    app.state.uploads = []
    app.state.uploads_ready = bool(os.getenv("UPLOAD_ADMIN_KEY"))
    try:
        if cache is not None:
            try:
                saved = cache.get(STORE_KEY)
                if saved:
                    app.state.uploads = json.loads(saved)
                    validate_collection(app.state.uploads)
            except (redis.RedisError, ValueError, TypeError, KeyError):
                logging.warning("Uploaded documents could not be restored; uploads disabled until restart.")
                app.state.uploads = []
                app.state.uploads_ready = False
        app.state.docs = DOCS + app.state.uploads
        search, reader = setup(app.state.docs)
        app.state.local_graph = build_graph(Search(DOCS), DemoReader())
        app.state.search = search
        app.state.reader = reader
        app.state.graph = graph_for(search, reader, cache, app.state.docs)
        yield
    finally:
        search = getattr(app.state, "search", None)
        if search is not None and search.db is not None:
            search.db.close()
        if cache is not None:
            cache.close()


app = FastAPI(title="Solstice Help", lifespan=lifespan)


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=2, max_length=300)


@app.get("/api/health")
def health():
    docs = app.state.docs
    return {"mode": MODE, "version": version(docs), "articles": len(docs),
            "uploads_enabled": app.state.uploads_ready,
            "uploads_persistent": app.state.cache is not None,
            "uploaded_articles": len(docs) - len(DOCS)}


@app.get("/api/articles")
def articles():
    return app.state.docs


def cache_key(question, doc_version=None):
    cleaned = " ".join(question.lower().split())
    digest = hashlib.sha256(cleaned.encode()).hexdigest()
    return f"qa:v2:{doc_version or version(DOCS)}:{digest}"


def lookup(cache, question, doc_version=None):
    if cache is None:
        return None, "off"
    try:
        value = cache.get(cache_key(question, doc_version))
        return (json.loads(value), "hit") if value else (None, "miss")
    except (redis.RedisError, ValueError):
        return None, "unavailable"


def answer(question, graph, cache, doc_version=None):
    saved, status = lookup(cache, question, doc_version)
    if saved:
        return {**saved, "cache": "hit", "trace": []}
    result = run(graph, question)
    if result["source"] and status == "miss":
        try:
            safe = {k: result[k] for k in ("answer", "source")}
            cache.setex(cache_key(question, doc_version), 3600, json.dumps(safe))
        except redis.RedisError:
            status = "unavailable"
    return {**result, "cache": status}


def check_admin(request):
    secret = os.getenv("UPLOAD_ADMIN_KEY", "")
    if not secret or not app.state.uploads_ready:
        raise HTTPException(503, "Admin uploads are disabled or temporarily unavailable.")
    given = request.headers.get("X-Upload-Key", "")
    if not hmac.compare_digest(secret.encode(), given.encode()):
        raise HTTPException(403, "Incorrect upload admin key.")


def replace_uploads(new_uploads):
    """Called under INDEX_LOCK: build first, persist second, publish last."""
    try:
        validate_collection(new_uploads)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    docs = DOCS + new_uploads
    old = app.state.search
    cache = app.state.cache
    search = None
    try:
        # Reuse the existing model client; rebuild both indexes against the same corpus.
        if MODE == "gemini":
            from qdrant_client import QdrantClient
            db = QdrantClient(":memory:")
            try:
                search = Search(docs, app.state.reader, db, "solstice_" + version(docs))
            except Exception:
                db.close()
                raise
            reader = app.state.reader
        else:
            search, reader = setup(docs)
        graph = graph_for(search, reader, cache, docs)
        if cache is not None:
            # Uploaded source text is persistent, unlike one-hour answer cache entries.
            cache.set(STORE_KEY, json.dumps(new_uploads, ensure_ascii=False))
    except Exception as error:
        if search is not None and search.db is not None:
            search.db.close()
        logging.warning("Document index update failed: %s", type(error).__name__)
        raise HTTPException(503, "Could not index or save the document. Existing articles are unchanged; retry later.") from None
    app.state.uploads = new_uploads
    app.state.docs = docs
    app.state.search = search
    app.state.reader = reader
    app.state.graph = graph
    if old.db is not None:
        old.db.close()
    return {"articles": len(docs), "version": version(docs), "persistent": cache is not None}


def add_document(filename, data):
    try:
        pages = []
        doc = extract_document(filename, data, ocr_pages=pages)
    except OCRFailure as error:
        raise HTTPException(503, str(error)) from None
    except (UnicodeError, json.JSONDecodeError):
        raise HTTPException(400, "Invalid UTF-8 text or JSON.") from None
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    if not INDEX_LOCK.acquire(blocking=False):
        raise HTTPException(409, "Search or another upload is in progress. Retry shortly.")
    try:
        if any(d["doc_id"] == doc["doc_id"] for d in app.state.uploads):
            return {"ocr_pages": pages, "document": doc["doc_id"], "articles": len(app.state.docs), "duplicate": True,
                    "persistent": app.state.cache is not None}
        result = replace_uploads([*app.state.uploads, doc])
        return {**result, "ocr_pages": pages, "document": doc["doc_id"], "duplicate": False}
    finally:
        INDEX_LOCK.release()


@app.post("/api/documents")
async def upload_document(request: Request, filename: str):
    check_admin(request)
    data = bytearray()
    async for part in request.stream():
        if len(data) + len(part) > MAX_BYTES:
            raise HTTPException(413, "File must be 1 MB or smaller.")
        data.extend(part)
    return await run_in_threadpool(add_document, filename, bytes(data))


@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: str, request: Request):
    check_admin(request)
    if not INDEX_LOCK.acquire(blocking=False):
        raise HTTPException(409, "Search or another upload is in progress. Retry shortly.")
    try:
        new = [d for d in app.state.uploads if d["doc_id"] != doc_id]
        if len(new) == len(app.state.uploads):
            raise HTTPException(404, "Uploaded document not found; bundled articles cannot be removed.")
        return replace_uploads(new)
    finally:
        INDEX_LOCK.release()


@app.post("/api/ask")
def ask(body: Question):
    if not SLOTS.acquire(blocking=False):
        raise HTTPException(429, "Busy. Please try again shortly.")
    start = time.perf_counter()
    try:
        with INDEX_LOCK:
            try:
                result = answer(body.question, app.state.graph, app.state.cache, version(app.state.docs))
            except Exception as exc:
                if MODE != "gemini":
                    raise
                logging.warning("Gemini pipeline failed (%s), checking local help articles",
                                type(exc).__name__)
                # Never cache outage results or silently use the demo for personal documents.
                result = answer(body.question, app.state.local_graph, None)
                if not result["source"]:
                    raise
                return {**result, "mode": "fallback",
                        "ms": round((time.perf_counter() - start) * 1000)}
        return {**result, "mode": MODE, "ms": round((time.perf_counter() - start) * 1000)}
    except Exception as error:
        logging.error("Request failed: %s", type(error).__name__)
        raise HTTPException(503, "Search is unavailable. Please browse the articles or retry.") from None
    finally:
        SLOTS.release()


if (ROOT / "frontend/dist").exists():
    app.mount("/", StaticFiles(directory=ROOT / "frontend/dist", html=True), name="ui")
