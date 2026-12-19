import fakeredis
from fastapi.testclient import TestClient
import app


def test_admin_upload_and_cache_version(monkeypatch):
    monkeypatch.setattr(app, 'MODE', 'demo')
    monkeypatch.setenv('UPLOAD_ADMIN_KEY', 'private-test-key')
    monkeypatch.setenv('REDIS_URL', 'redis://unused')
    cache = fakeredis.FakeRedis()
    monkeypatch.setattr(app.redis, 'from_url', lambda *a, **kw: cache)
    monkeypatch.setattr(cache, 'close', lambda: None)
    headers = {'X-Upload-Key':'private-test-key'}
    path = '/api/documents?filename=badge.txt'
    with TestClient(app.app) as client:
        old = client.get('/api/health').json()['version']
        assert client.post(path, content=b'Visitors receive a blue badge.').status_code == 403
        response = client.post(path, headers=headers, content=b'Visitors receive a blue badge.')
        assert response.status_code == 200, response.text
        doc = response.json()['document']
        assert client.get('/api/health').json()['version'] != old
        assert client.get('/api/articles').json()[-1]['doc_id'] == doc
        assert client.post(path, headers=headers, content=b'Visitors receive a blue badge.').json()['duplicate']
        # Demo reader is not the production Gemini reader; test index content directly.
        assert any(doc == row['doc_id'] for row in app.app.state.search.rows)
        assert client.post('/api/ask', json={'question':'What is the CSV row limit?'}).json()['cache'] == 'miss'
        assert client.post('/api/ask', json={'question':'What is the CSV row limit?'}).json()['cache'] == 'hit'
    with TestClient(app.app) as client:
        assert client.get('/api/articles').json()[-1]['doc_id'] == doc
        assert client.delete('/api/documents/'+doc, headers=headers).status_code == 200
        assert client.get('/api/health').json()['version'] == old
        assert len(client.get('/api/articles').json()) == len(app.DOCS)
