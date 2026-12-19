# Upload your own documents

This update keeps the six original help articles and adds an admin-only Upload docs dialog. The website and all article contents are public. Upload only trusted, non-sensitive files that you have permission to publish and send to the configured Gemini API.

## Deploy

1. Extract this ZIP directly into the existing repository (do not replace the entire frontend folder). The Render Dockerfile rebuilds the frontend from source.
2. Commit and push the changed files to main.
3. Add `UPLOAD_ADMIN_KEY` in Render Environment. Generate a strong private value using `py -c "import secrets; print(secrets.token_urlsafe(32))"`. Keep `MODE=gemini`, the existing Gemini variables and `REDIS_URL` unchanged. Rotate any previously exposed API credentials.
4. Save, rebuild, and deploy the latest commit. Keep the free compute plan.
5. Open the site, click Upload docs, enter the private admin key, choose a file, then click Upload and index. After confirmation close the dialog and ask a question about your file.

## Behavior

- PDF (text only, up to 25 pages), DOCX, TXT and JSON. No OCR. 1 MB maximum file size; 8,000 extracted characters per document; 3 uploaded files and 16,000 total extracted characters. Use complete sentences in source documents for the extractive quotation guardrail.
- Uploads rebuild BM25 and Qdrant with the new corpus. Gemini mode uses actual Gemini embeddings. The old index remains active if index construction or Redis persistence fails. Index rebuilds and Q&A are serialized in this single-process demo.
- A new corpus version changes the response cache keys; old cached answers expire normally after one hour. Removing a custom document rebuilds the index again.
- Redis stores extracted upload text without a TTL and restores it on restart, as long as the Redis data remains available. Without Redis, uploads are temporary. If Redis cannot be read at startup, uploads are disabled until restart to prevent overwriting existing documents.
- Gemini quotas and the free Render memory limit still apply. Uploads may fail due to quota; retry later or upload a shorter document. This is a single-admin demo, not multi-tenant storage or a production authentication system. No new paid service is required.

## Quick test

Make a file `test-policy.txt` containing: `The employee cafeteria opens at 8 AM on weekdays.` Upload the file and ask `When does the employee cafeteria open?` Verify the quote and its citation. Repeat the question for a cache hit. Restart the service and check that the uploaded article still appears. Then remove the test document using the upload dialog and verify it no longer appears.

Run local tests after installing the dependencies: `py -m pip install -r requirements-test.txt`, then `py -m pytest -q`. Live Gemini calls are not part of the upload unit tests.
