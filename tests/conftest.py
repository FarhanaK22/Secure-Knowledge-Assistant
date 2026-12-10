"""Shared fixtures: fake models, an in-memory index built from the sample docs."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ska import audit  # noqa: E402
from ska.agent import prompts  # noqa: E402
from ska.agent.graph import build_graph  # noqa: E402
from ska.backends import FakeEmbedder, FakeReranker  # noqa: E402
from ska.config import Settings  # noqa: E402
from ska.ingest.build_index import collect_chunks  # noqa: E402
from ska.models import Principal  # noqa: E402
from ska.retrieval.retriever import SecureRetriever  # noqa: E402
from ska.retrieval.store import VectorStore  # noqa: E402
from ska.security.auth import KeyStore, hash_key  # noqa: E402
from ska.service import KnowledgeService  # noqa: E402

CORPUS = ROOT / "sample_docs"

HR_KEY = "ska_test_key_for_hr_team_000000000000"
FIN_KEY = "ska_test_key_for_finance_team_00000000"
GENERAL_KEY = "ska_test_key_for_general_team_0000000"


class FakeLLM:
    """Scripted LLM: answers by prompt type and records every call."""

    def __init__(
        self, *, route="KNOWLEDGE", grade="YES", rewrite=None, answer=None, cited=None
    ):
        self.route = route
        self.cited = cited
        self.grade = grade
        self.rewrite = rewrite
        self.answer = answer or "The answer is in the policy [S1]."
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        if system == prompts.ROUTE_SYSTEM:
            return self.route
        if system == prompts.GRADE_SYSTEM:
            return self.grade
        if system == prompts.REWRITE_SYSTEM:
            return self.rewrite if self.rewrite is not None else user
        if system == prompts.ANSWER_SYSTEM:
            return self.answer
        if system == prompts.CITE_SYSTEM:
            return self.cited if self.cited is not None else self.answer
        raise AssertionError("unexpected prompt")

    def count(self, system: str) -> int:
        return sum(1 for s, _ in self.calls if s == system)

    def all_text(self) -> str:
        return "\n".join(f"{s}\n{u}" for s, u in self.calls)


@pytest.fixture()
def settings(tmp_path) -> Settings:
    return Settings(
        docs_dir=CORPUS,
        manifest_path=CORPUS / "manifest.yaml",
        keys_file=tmp_path / "keys.yaml",
        chroma_dir=tmp_path / "chroma",
        audit_log=tmp_path / "audit.jsonl",
        sqlite_path=tmp_path / "ska.sqlite",
        ollama_base_url="http://unused",
        llm_model="unused",
        embedding_model="unused",
        reranker_model="unused",
        model_backend="fake",
        candidates=20,
        top_k=5,
        relevance_high=0.5,
        relevance_low=0.05,
        cite_fallback=False,
    )


@pytest.fixture()
def retriever(settings) -> SecureRetriever:
    embedder = FakeEmbedder()
    store = VectorStore.in_memory()
    chunks = collect_chunks(settings.manifest_path, settings.docs_dir)
    store.rebuild(chunks, embedder.embed_documents([c.embedding_text() for c in chunks]))
    return SecureRetriever(store, embedder, FakeReranker(), candidates=settings.candidates)


@pytest.fixture()
def keystore() -> KeyStore:
    return KeyStore.from_hashes(
        [
            ("hr-alice", "hr", hash_key(HR_KEY)),
            ("fin-bob", "finance", hash_key(FIN_KEY)),
            ("general-carol", "general", hash_key(GENERAL_KEY)),
        ]
    )


@pytest.fixture()
def hr() -> Principal:
    return Principal(team="hr", key_id="hr-alice")


@pytest.fixture()
def finance() -> Principal:
    return Principal(team="finance", key_id="fin-bob")


@pytest.fixture()
def make_service(settings, retriever, keystore):
    """Factory: build a service around a given FakeLLM."""

    def _make(llm: FakeLLM) -> KnowledgeService:
        return KnowledgeService(
            settings=settings,
            keystore=keystore,
            retriever=retriever,
            graph=build_graph(retriever, llm, settings),
            audit_log=audit.AuditLogger(settings.audit_log, settings.sqlite_path),
        )

    return _make


@pytest.fixture()
def service(make_service) -> KnowledgeService:
    return make_service(FakeLLM())
