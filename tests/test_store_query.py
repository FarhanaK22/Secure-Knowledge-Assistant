"""Vector-store reads stay safe when the caller asks for more hits than exist."""

from ska.backends import FakeEmbedder
from ska.models import Chunk
from ska.retrieval.store import VectorStore


def _chunk(text: str) -> Chunk:
    return Chunk(
        chunk_id="GEN-001#intro",
        doc_id="GEN-001",
        doc_title="Handbook",
        section_id="intro",
        section_title="Intro",
        section_path="Intro",
        text=text,
        team="general",
        version="1.0",
        date="2026-01-01",
    )


def test_query_allows_n_results_above_collection_size():
    embedder = FakeEmbedder()
    store = VectorStore.in_memory()
    chunk = _chunk("The office password must be at least 14 characters.")
    store.rebuild([chunk], embedder.embed_documents([chunk.embedding_text()]))
    found = store.query(embedder.embed_query("password length"), {"general"}, n=20)
    assert len(found) == 1
    assert found[0].doc_id == "GEN-001"


def test_query_with_no_allowed_team_returns_nothing():
    embedder = FakeEmbedder()
    store = VectorStore.in_memory()
    chunk = _chunk("visible text")
    store.rebuild([chunk], embedder.embed_documents([chunk.embedding_text()]))
    assert store.query(embedder.embed_query("visible"), set(), n=5) == []
