"""Permission-aware retrieval: vector search, then cross-encoder rerank."""

from __future__ import annotations

from ska.backends import Embedder, Reranker
from ska.models import Chunk, Principal, RetrievedChunk
from ska.retrieval.store import VectorStore
from ska.security.acl import allowed_teams, can_view


class SecureRetriever:
    """Every method requires a ``Principal``; there is no unfiltered path."""

    def __init__(
        self,
        store: VectorStore,
        embedder: Embedder,
        reranker: Reranker,
        candidates: int = 10,
    ) -> None:
        self._store = store
        self._embedder = embedder
        self._reranker = reranker
        self._candidates = candidates

    def search(
        self, principal: Principal, query: str, top_k: int = 3
    ) -> list[RetrievedChunk]:
        allowed = allowed_teams(principal)
        # Pull a candidate pool first (default 10), then rerank. The pool is
        # never smaller than the number of hits the caller asked to keep.
        pool = max(self._candidates, top_k)
        # 1. The team filter is applied inside the vector query, before ranking.
        candidates = self._store.query(
            self._embedder.embed_query(query), allowed, pool
        )
        # 2. Defence in depth: drop anything not visible, even if the store erred.
        candidates = [c for c in candidates if can_view(principal, c.team)]
        if not candidates:
            return []
        scores = self._reranker.score(query, [c.embedding_text() for c in candidates])
        ranked = sorted(
            (RetrievedChunk(chunk=c, score=s) for c, s in zip(candidates, scores)),
            key=lambda r: r.score,
            reverse=True,
        )
        # One hit per section. Only current document versions are indexed.
        unique: list[RetrievedChunk] = []
        seen: set[tuple[str, str]] = set()
        for item in ranked:
            key = (item.chunk.doc_id, item.chunk.section_id)
            if key in seen:
                continue
            seen.add(key)
            unique.append(item)
        return unique[: max(top_k, 0)]

    def get_section(
        self, principal: Principal, doc_id: str, section_id: str
    ) -> list[Chunk]:
        """Chunks of a section; empty when restricted or missing (same result)."""
        chunks = self._store.get_section(allowed_teams(principal), doc_id, section_id)
        return [c for c in chunks if can_view(principal, c.team)]

    def list_documents(self, principal: Principal):
        return self._store.list_documents(allowed_teams(principal))
