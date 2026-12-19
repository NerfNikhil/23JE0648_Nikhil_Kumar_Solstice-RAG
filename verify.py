"""Run the supplied cases against whichever mode is active."""
import json
from fastapi.testclient import TestClient
from app import app, ROOT

examples = json.loads((ROOT / "data/example_questions.json").read_text())["example_questions"]
facts = ["Forgot password?", "15 minutes", "10,000 rows", "60 requests per minute", None]

if __name__ == "__main__":
    with TestClient(app) as client:
        print(client.get("/api/health").json())
        for example, fact in zip(examples, facts):
            r = client.post("/api/ask", json={"question": example["question"]})
            print(example["question"], r.json(), flush=True)
            r.raise_for_status()
            result = r.json()
            assert (result["source"] or {}).get("doc_id") == example["expected_doc_id"]
            if fact:
                assert fact in result["answer"]
        print("All five supplied examples passed.")
