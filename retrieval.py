"""Load the public articles once and build both indexes from the same chunks."""
import re
from collections import defaultdict

from langchain_text_splitters import RecursiveCharacterTextSplitter
from rank_bm25 import BM25Okapi


def chunks(docs):
    # Keep sentence boundaries and avoid losing a short article or the final line.
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=340, chunk_overlap=80, separators=["\n\n", ". ", " ", ""],
        keep_separator="end",
    )
    # Uploaded PDFs and resumes often contain short lines instead of sentences.
    uploaded_splitter = RecursiveCharacterTextSplitter(
        chunk_size=700, chunk_overlap=180, separators=["\n\n", "\n", ". ", " ", ""],
        keep_separator="end",
    )
    rows = []
    for doc in docs:
        uploaded = doc["doc_id"].startswith("U-")
        chosen = uploaded_splitter if uploaded else splitter
        for i, text in enumerate(chosen.split_text(doc["content"])):
            row = dict(id=f"{doc['doc_id']}-{i}", doc_id=doc["doc_id"],
                       title=doc["title"], text=text)
            if uploaded:
                # Metadata helps associate later chunks with the document's subject.
                row["document_heading"] = doc["content"].splitlines()[0][:160]
            rows.append(row)
    return rows


def tokens(text):
    words = re.findall(r"[a-z0-9_]+", text.lower())
    return [w.removesuffix("s") for w in words if len(w) > 2 or w.isdigit()]


def fuse(*lists):
    """A chunk ranked high by both searches gets two contributions."""
    scores = defaultdict(float)
    for ranking in lists:
        for rank, index in enumerate(ranking, start=1):
            scores[index] += 1 / (60 + rank)
    return sorted(scores, key=scores.get, reverse=True)


class Search:
    def __init__(self, docs, models=None, db=None, collection="solstice"):
        self.rows = chunks(docs)
        self.texts = ["\n".join(filter(None, [r["title"], r.get("document_heading"), r["text"]])) for r in self.rows]
        self.bm25 = BM25Okapi([tokens(t) for t in self.texts])
        self.models, self.db, self.collection = models, db, collection
        if models:
            self.index_vectors()

    def index_vectors(self):
        from qdrant_client.models import Distance, PointStruct, VectorParams
        vectors = self.models.embed(self.texts)
        if not self.db.collection_exists(self.collection):
            self.db.create_collection(self.collection, vectors_config=VectorParams(
                size=len(vectors[0]), distance=Distance.COSINE))
        points = [PointStruct(id=i, vector=v, payload=self.rows[i])
                  for i, v in enumerate(vectors)]
        self.db.upsert(self.collection, points=points, wait=True)

    def retrieve(self, query, original):
        scores = self.bm25.get_scores(tokens(query))
        lexical = [int(i) for i in scores.argsort()[::-1] if scores[i] > 0][:5]
        if not self.models:
            return [self.rows[i] for i in lexical[:3]]

        vector = self.models.embed([query], query=True)[0]
        hits = self.db.query_points(self.collection, query=vector, limit=5).points
        candidates = fuse(lexical, [hit.id for hit in hits])
        # Keep the user's original meaning even when search used a rewrite.
        pairs = [(original, self.texts[i]) for i in candidates]
        ranks = self.models.rerank(pairs)
        best = sorted(zip(ranks, candidates), reverse=True)[:3]
        return [self.rows[i] for score, i in best]
