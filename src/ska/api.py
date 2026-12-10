"""REST API: POST /ask with API-key authentication.

The MCP server is also served by this app (streamable HTTP at /mcp) so that
the API and MCP share one process and one vector index.

Run: uvicorn ska.api:create_app --factory --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ska.mcp_server import ApiKeyMiddleware, create_mcp_server
from ska.models import Principal
from ska.security.auth import AuthError
from ska.service import MAX_QUESTION_CHARS, KnowledgeService, ServiceUnavailable

log = logging.getLogger("ska.api")


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)


class Citation(BaseModel):
    document: str
    document_id: str
    doc_id: str
    doc_title: str
    section_id: str
    section: str
    version: str
    date: str


_UI = Path(__file__).resolve().parent / "static" / "index.html"


class AskResponse(BaseModel):
    answer: str
    citations: list[Citation]
    status: str  # "answered" | "refused"


def create_app(service: KnowledgeService | None = None) -> FastAPI:
    if service is None:
        from ska.bootstrap import build_service

        service = build_service()
    svc = service

    # host 0.0.0.0 disables the localhost-only Host-header check so the app is
    # reachable by container hostname; every MCP request still needs an API key.
    mcp = create_mcp_server(svc, host="0.0.0.0")
    mcp_app = ApiKeyMiddleware(mcp.streamable_http_app(), svc)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        async with mcp.session_manager.run():
            yield

    app = FastAPI(title="Secure Knowledge Assistant", version="0.1.0", lifespan=lifespan)

    def current_principal(
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
    ) -> Principal:
        raw_key = x_api_key
        if not raw_key and authorization and authorization.lower().startswith("bearer "):
            raw_key = authorization[7:]
        try:
            return svc.authenticate(raw_key.strip() if raw_key else None, "ask")
        except AuthError:
            raise HTTPException(
                status_code=401,
                detail="Invalid or missing API key",
                headers={"WWW-Authenticate": "ApiKey"},
            )

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/")
    def ui():
        return FileResponse(_UI, media_type="text/html")

    @app.post("/ask", response_model=AskResponse)
    def ask(body: AskRequest, principal: Principal = Depends(current_principal)) -> dict:
        try:
            return svc.ask(principal, body.question)
        except ServiceUnavailable:
            log.exception("ask failed")
            raise HTTPException(status_code=503, detail="Assistant temporarily unavailable")

    @app.get("/sources")
    def sources(principal: Principal = Depends(current_principal)) -> dict:
        return svc.list_sources(principal)

    @app.get("/documents/{document_id}/sections")
    def document_sections(
        document_id: str, principal: Principal = Depends(current_principal)
    ) -> dict:
        # Missing and restricted documents share this body.
        return svc.document_sections(principal, document_id)

    # Mounted last so the routes above match first; everything else is MCP.
    app.mount("/", mcp_app)
    return app
