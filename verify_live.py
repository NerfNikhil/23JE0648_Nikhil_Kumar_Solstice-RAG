"""Check the five supplied cases on the deployed app without printing uploaded content."""
from pathlib import Path
import json
import sys
import httpx

base = "https://two3je0648-nikhil-kumar-solstice-rag-1.onrender.com"
cases = json.loads((Path(__file__).parent / "data/example_questions.json").read_text())["example_questions"]
facts = ["Forgot password?", "15 minutes", "10,000 rows", "60 requests per minute", None]
failures = 0
with httpx.Client(timeout=90) as client:
    for case, fact in zip(cases, facts):
        try:
            r = client.post(base+"/api/ask", json={"question": case["question"]})
            r.raise_for_status()
            data = r.json()
            src = data.get("source") or {}
            answer = data["answer"]
            ok = src.get("doc_id") == case["expected_doc_id"] and (
                fact in answer and answer in src["text"] if fact else "don’t have an answer" in answer)
            print(case["question_id"], "PASS" if ok else "FAIL", data["mode"], data["cache"])
            failures += int(not ok or data["mode"] != "gemini")
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            print(case["question_id"], "FAIL",type(exc).__name__)
            failures += 1
sys.exit(int(bool(failures)))
