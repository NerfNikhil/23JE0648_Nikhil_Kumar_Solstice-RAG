# Solstice Learning | Docs Q&A

An admin asks a question, sees an exact excerpt, and can open the article with that passage highlighted. If the evidence is weak, the app retries once and can decline. Open **How this answer was found** to see the actual search queries, candidate IDs, cache status and server time.

[Live app](https://two3je0648-nikhil-kumar-solstice-rag-1.onrender.com) · [Design and workflow](SOLUTION_DESIGN.md) · [Upload guide](UPLOAD_GUIDE.md)

## Deployed mode

Render runs the React build and FastAPI in one Docker service. In Gemini mode, BM25 and in-memory Qdrant retrieve passages. Gemini embeds, reranks, evaluates and selects source sentences or lines. Python copies the text and verifies it. The workflow can retry once.

Set MODE=gemini and GEMINI_API_KEY in the service environment. Set REDIS_URL for upload persistence and one-hour answer caching, and UPLOAD_ADMIN_KEY to enable admin uploads. Keep secrets out of Git. Rebuild after changing the Dockerfile or frontend. The included render.yaml defaults to demo for new services. Check /api/health for the active mode. Uploads are publicly readable.

Run `python verify_live.py` after installing requirements to check the five sample questions against Render. It reports fallback use separately and exits nonzero for failed cases or non-Gemini responses. A cache hit may skip live inference.

## Other local run modes

| | Demo | Full |
|---|---|---|
| Best for | Quick walkthrough on a laptop | Showing the hybrid RAG system |
| Retrieval | BM25 | BM25 + BGE vectors in Qdrant, RRF, BGE reranker |
| Evidence and answer | Word coverage and direct excerpts | Mistral via Ollama, constrained to source quotes |
| Workflow | FastAPI and four LangGraph nodes | Same four nodes, plus Redis in Compose |
| Startup | Python dependencies only | Docker, CPU models and several GB of downloads |

Both modes use the actual six articles. The app never loads the example questions at runtime. Both serve the built React/Tailwind UI. Demo mode is explicitly labeled. Full mode never silently switches to demo.

## Quick start on Windows

Extract the entire ZIP. Use Python 3.12 if possible. Double-click **START_DEMO.bat** and wait for “Application startup complete”. Visit **http://127.0.0.1:8000**. The first run needs internet to install packages. You do not need Node to run the included frontend build.

Equivalent commands in Windows CMD from the folder containing app.py

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m uvicorn app:app --port 8000
```

On Linux or macOS use `python3.12 -m venv .venv` and `source .venv/bin/activate` before the two Python commands. Stop the server with Ctrl+C before changing modes.

## Full stack with Docker Desktop

Start Docker Desktop with Linux containers. From the project folder run

```bat
docker compose up --build
```

The first run downloads Mistral and both BGE models. Allow several GB of disk space and sufficient memory for all services. CPU inference can be slow. The pull-model container exits successfully after downloading the model. Wait for the app startup message. Check http://127.0.0.1:8000/api/health for **full**. Open http://127.0.0.1:8000 and check the footer. In a second terminal run

```bat
docker compose exec app python verify.py
docker compose logs --tail 50 app ollama
```

Stop with `docker compose down`. Named volumes keep the model downloads and Qdrant data. To rebuild after editing docs, run `docker compose up --build` again. Each document version has its own Qdrant collection and Redis namespace. Old collections require manual cleanup.

### Full mode without Compose

With Python 3.12, activate the environment above. Install Ollama, start its service, and run these Windows CMD commands.

```bat
ollama pull mistral:7b
python -m pip install -r requirements-models.txt
set MODE=full
set OLLAMA_URL=http://localhost:11434
python -m uvicorn app:app --port 8000
```

This uses in-memory Qdrant unless QDRANT_URL is set. Set REDIS_URL for caching. Other optional variables are QDRANT_API_KEY, OLLAMA_TOKEN, LLM_MODEL, EMBED_MODEL and RERANK_MODEL. Pass secrets as environment variables. Never put them in the browser. For a remote Ollama host use an authenticated HTTPS proxy. The models are not in the ZIP.

## Submit and host

Push the contents of this folder to your Git repository, including the Dockerfile, frontend source and lockfile. Use the Render Blueprint in render.yaml for a single demo web service. Alternatively create a Docker web service, set MODE to demo, and use /api/health as the health path. The Dockerfile builds the UI automatically. Verify the public URL before sharing it. The linked deployment uses Gemini mode.

The blueprint runs the lightweight demo. Full mode requires a larger backend with INSTALL_MODELS=true as a Docker build argument, MODE=full at runtime, a reachable Ollama service and optionally managed Redis and Qdrant. Never expose an unauthenticated model or database port. Confirm that your panel accepts Render if a hyperscaler is mandatory.

## Testing

From an activated Python environment in demo mode

```bat
python verify.py
python -m pip install -r requirements-test.txt
python -m pytest -q
```

The optional real BGE test needs requirements-models.txt and model weights. Set TEST_BGE=1 before pytest. The Ollama contract test runs a local HTTP stub. The Redis tests use fakeredis. Run verify.py in full mode to exercise actual Mistral. The output checks each expected source **and** a key fact.

For frontend changes use Node 22, then run `cd frontend`, `npm ci` and `npm run build`. Restart FastAPI. For live edits use `npm run dev` alongside FastAPI. Vite forwards /api to port 8000.

## Limits to explain

- Public articles only. The entire corpus is visible from /api/articles. Before private use, add authentication, filter documents by user access before retrieval and scope cache keys to those permissions.
- Send plain English questions without secrets. The app does not persist chat history. Redis caches answers for one hour and stores uploaded text until removal. Request content is sent to the configured model service in full mode.
- A copied passage can still be the wrong passage. The demo can miss paraphrases or misread qualifiers. Full mode expects one passage to cover a question. Exact quotes are conservative and can cause false refusals.
- A 503 means a component failed, not that the docs lack an answer. Check service logs. If the Gemini pipeline errors during a question, a labeled local fallback may show a related excerpt from the six built-in articles. It does not answer from uploads or cache outage results. A 429 means both processing slots are busy. Redis failure bypasses caching. Use external rate limits before public full-mode deployment.
- The six-document corpus is small. Rebuilds run at startup. Production would need background indexing, deletion of old collections, monitoring and a test set of real support questions.
