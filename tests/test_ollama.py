"""Exercise the real LangChain/Ollama client against a local test HTTP server."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from models import Mistral


def test_model_contract(monkeypatch):
    answers = {"Verdict": {"supported": True, "passage": 1},
               "Answer": {"quote": "One day."}, "Rewrite": {"query": "expiry"}}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["content-length"])))
            schema = payload["format"]["title"]
            value = json.dumps(answers[schema])
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            event = {"model": "mistral:7b", "message": {"role": "assistant", "content": value},
                     "done": True}
            self.wfile.write((json.dumps(event) + "\n").encode())

    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        monkeypatch.setenv("OLLAMA_URL", f"http://127.0.0.1:{server.server_port}")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            model = Mistral()
            row = {"text": "One day."}
            assert model.evaluate("When?", [row]) == row
            assert model.rewrite("When?") == "expiry"
            assert model.generate("When?", row) == "One day."
        finally:
            server.shutdown()
