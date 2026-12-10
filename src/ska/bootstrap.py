"""Wire real components together."""

from __future__ import annotations

import os

from ska.agent.graph import build_graph
from ska.agent.llm import build_llm
from ska.audit import AuditLogger
from ska.backends import build_embedder, build_reranker
from ska.config import Settings
from ska.retrieval.retriever import SecureRetriever
from ska.retrieval.store import VectorStore
from ska.security.auth import KeyStore
from ska.service import KnowledgeService


def build_service(settings: Settings | None = None) -> KnowledgeService:
    settings = settings or Settings.from_env()
    store = VectorStore.persistent(settings.chroma_dir)
    if store.count() == 0:
        raise RuntimeError(
            "The index is empty. Run `python -m ska.ingest.build_index` first."
        )
    retriever = SecureRetriever(
        store,
        build_embedder(settings),
        build_reranker(settings),
        candidates=settings.candidates,
    )
    if settings.keys_file.is_file():
        keystore = KeyStore.from_file(settings.keys_file)
    elif os.environ.get("SKA_DISABLE_DEMO_KEYS") == "1":
        raise RuntimeError(
            f"API key file {settings.keys_file} not found. Create one with "
            "`python scripts/generate_api_key.py <key_id> <team>`."
        )
    else:
        keystore = KeyStore.open_sqlite(settings.sqlite_path, seed_demo=True)
    return KnowledgeService(
        settings=settings,
        keystore=keystore,
        retriever=retriever,
        graph=build_graph(retriever, build_llm(settings), settings),
        audit_log=AuditLogger(settings.audit_log, settings.sqlite_path),
    )
