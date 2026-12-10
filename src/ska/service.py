"""Application service shared by the REST API and the MCP server.

All access-control decisions and audit logging happen here, in server code.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from ska import audit
from ska.agent.graph import initial_state
from ska.config import NOT_FOUND_MESSAGE, REFUSAL_MESSAGE, Settings
from ska.models import Principal
from ska.retrieval.retriever import SecureRetriever
from ska.security.auth import AuthError, KeyStore

MAX_QUESTION_CHARS = 1000
MAX_ID_CHARS = 200
MAX_TOP_K = 10
SNIPPET_CHARS = 400

NOT_FOUND = {"found": False, "message": NOT_FOUND_MESSAGE}


class ServiceUnavailable(Exception):
    """The model backend failed. Details stay in server logs, not responses."""


@dataclass
class KnowledgeService:
    settings: Settings
    keystore: KeyStore
    retriever: SecureRetriever
    graph: object  # compiled LangGraph
    audit_log: audit.AuditLogger

    # -- authentication -----------------------------------------------------

    def authenticate(self, raw_key: str | None, tool: str) -> Principal:
        """Resolve the caller from their API key; audit failures."""
        try:
            return self.keystore.authenticate(raw_key)
        except AuthError:
            self.audit_log.log(
                team="unknown",
                key_id=None,
                tool=tool,
                query="",
                outcome=audit.UNAUTHORIZED,
                latency_ms=0,
            )
            raise

    # -- operations ---------------------------------------------------------

    def ask(self, principal: Principal, question: str) -> dict:
        started = time.perf_counter()
        question = question.strip()[:MAX_QUESTION_CHARS]
        outcome = audit.ERROR
        try:
            result = self.graph.invoke(
                initial_state(question),
                config={"configurable": {"principal": principal}},
            )
            status = result.get("status", "refused")
            outcome = audit.ANSWERED if status == "answered" else audit.REFUSED
            return {
                "answer": result.get("answer", REFUSAL_MESSAGE),
                "citations": result.get("citations", []),
                "status": status,
            }
        except Exception as exc:  # model/backend failure
            raise ServiceUnavailable("assistant temporarily unavailable") from exc
        finally:
            self._log(principal, "ask", question, outcome, started)

    def search_knowledge(
        self, principal: Principal, query: str, top_k: int = 3
    ) -> dict:
        started = time.perf_counter()
        query = (query or "").strip()[:MAX_QUESTION_CHARS]
        top_k = max(1, min(int(top_k), MAX_TOP_K))
        outcome = audit.ERROR
        try:
            found = (
                self.retriever.search(principal, query, top_k) if query else []
            )
            results = [
                {
                    "doc_id": r.chunk.doc_id,
                    "doc_title": r.chunk.doc_title,
                    "section_id": r.chunk.section_id,
                    "section": r.chunk.section_title,
                    "version": r.chunk.version,
                    "date": r.chunk.date,
                    "score": round(r.score, 3),
                    "snippet": r.chunk.text[:SNIPPET_CHARS],
                }
                for r in found
                if r.score > self.settings.relevance_low
            ]
            outcome = audit.RESULTS if results else audit.NO_RESULTS
            return {"results": results}
        finally:
            self._log(principal, "search_knowledge", query, outcome, started)

    def get_document_section(
        self, principal: Principal, doc_id: str, section_id: str
    ) -> dict:
        started = time.perf_counter()
        doc_id, section_id = str(doc_id)[:MAX_ID_CHARS], str(section_id)[:MAX_ID_CHARS]
        outcome = audit.ERROR
        try:
            chunks = self.retriever.get_section(principal, doc_id, section_id)
            if not chunks:
                # Restricted and missing sections get this identical reply.
                outcome = audit.NOT_FOUND
                return dict(NOT_FOUND)
            first = chunks[0]
            outcome = audit.FOUND
            return {
                "found": True,
                "doc_id": first.doc_id,
                "doc_title": first.doc_title,
                "section_id": first.section_id,
                "section": first.section_title,
                "version": first.version,
                "date": first.date,
                "text": "\n\n".join(c.text for c in chunks),
            }
        finally:
            self._log(principal, "get_document_section", f"{doc_id}#{section_id}", outcome, started)

    def list_sources(self, principal: Principal) -> dict:
        started = time.perf_counter()
        outcome = audit.ERROR
        try:
            docs = self.retriever.list_documents(principal)
            outcome = audit.OK
            return {
                "sources": [
                    {
                        "doc_id": d.doc_id,
                        "title": d.title,
                        "version": d.version,
                        "date": d.date,
                        "sections": d.sections,
                    }
                    for d in docs
                ]
            }
        finally:
            self._log(principal, "list_sources", "", outcome, started)

    def document_sections(self, principal: Principal, document_id: str) -> dict:
        """Sections of one visible document, or the generic not-found reply."""
        started = time.perf_counter()
        document_id = str(document_id)[:MAX_ID_CHARS]
        outcome = audit.ERROR
        try:
            for doc in self.retriever.list_documents(principal):
                if doc.doc_id == document_id:
                    outcome = audit.FOUND
                    return {
                        "found": True,
                        "document_id": doc.doc_id,
                        "document": doc.title,
                        "version": doc.version,
                        "effective_date": doc.date,
                        "sections": doc.sections,
                    }
            outcome = audit.NOT_FOUND
            return dict(NOT_FOUND)
        finally:
            self._log(principal, "document_sections", document_id, outcome, started)

    # -- helpers ------------------------------------------------------------

    def _log(
        self, principal: Principal, tool: str, query: str, outcome: str, started: float
    ) -> None:
        self.audit_log.log(
            team=principal.team,
            key_id=principal.key_id,
            tool=tool,
            query=query,
            outcome=outcome,
            latency_ms=(time.perf_counter() - started) * 1000,
        )
