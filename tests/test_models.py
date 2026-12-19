from contextlib import closing
import os
import pytest
from qdrant_client import QdrantClient
from models import BGE
from retrieval import Search
from app import DOCS
from verify import examples, facts


@pytest.mark.skipif(os.getenv("TEST_BGE") != "1", reason="Set TEST_BGE=1 to load real weights")
def test_real_retrieval():
    with closing(QdrantClient(":memory:")) as db:
        search = Search(DOCS, BGE(), db)
        for case, fact in zip(examples, facts):
            if fact:
                q = case["question"]
                assert fact in search.retrieve(q, q)[0]["text"]
