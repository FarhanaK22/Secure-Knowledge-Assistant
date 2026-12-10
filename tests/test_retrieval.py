"""Section-level retrieval: team filter, rerank, and duplicate removal."""

from ska.backends import FakeEmbedder, FakeReranker
from ska.models import Chunk, Principal
from ska.retrieval.retriever import SecureRetriever
from ska.retrieval.store import VectorStore

HR = Principal(team="hr", key_id="hr-alice")


def _chunk(chunk_id: str, section_id: str, text: str, team: str = "hr", index: int = 0) -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        doc_id="DOC-1",
        doc_title="Sample",
        section_id=section_id,
        section_title=section_id,
        section_path=section_id,
        text=text,
        team=team,
        version="2.0",
        date="2026-01-01",
        chunk_index=index,
        access_level="restricted",
        source_file="sample.md",
    )


def test_duplicate_chunks_of_one_section_collapse():
    embedder = FakeEmbedder()
    store = VectorStore.in_memory()
    chunks = [
        _chunk("a", "windows", "standard windows are Tuesday and Thursday only"),
        _chunk("b", "windows", "standard windows are Tuesday and Thursday only, continued"),
        _chunk("c", "other", "backup restore drill happens each quarter"),
    ]
    store.rebuild(chunks, embedder.embed_documents([c.embedding_text() for c in chunks]))
    retriever = SecureRetriever(store, embedder, FakeReranker(), candidates=10)
    found = retriever.search(HR, "standard windows Tuesday Thursday", top_k=3)
    windows = [item for item in found if item.chunk.section_id == "windows"]
    assert len(windows) == 1
    assert windows[0].score > 0


def test_other_teams_are_excluded_before_rerank():
    embedder = FakeEmbedder()
    store = VectorStore.in_memory()
    chunks = [
        _chunk("secret", "pay", "Band secret compensation table", team="finance"),
        _chunk("public", "hours", "core hours are 11:00 to 16:00", team="general"),
    ]
    store.rebuild(chunks, embedder.embed_documents([c.embedding_text() for c in chunks]))
    retriever = SecureRetriever(store, embedder, FakeReranker(), candidates=10)
    found = retriever.search(HR, "Band secret compensation table", top_k=3)
    assert all(item.chunk.team == "general" for item in found)
    assert all(item.chunk.section_id != "pay" for item in found)
