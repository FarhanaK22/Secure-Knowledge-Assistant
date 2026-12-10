"""MCP server exposing search_knowledge, get_document_section and list_sources.

The caller's team is derived from their API key, never from tool arguments:
  * stdio (Claude Desktop): the key comes from the SKA_API_KEY environment
    variable set in the client config when the server process is launched.
  * streamable HTTP: the key comes from the X-API-Key or
    Authorization: Bearer header of every request.

Usage:
  python -m ska.mcp_server --transport stdio
  python -m ska.mcp_server --transport http --host 0.0.0.0 --port 8001
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys

from mcp.server.fastmcp import Context, FastMCP
from starlette.datastructures import Headers

from ska.models import Principal
from ska.security.auth import AuthError, extract_key
from ska.service import KnowledgeService

log = logging.getLogger("ska.mcp")

UNAUTHORIZED = {"error": "Unauthorized"}


def create_mcp_server(
    service: KnowledgeService,
    *,
    stdio_key: str | None = None,
    host: str = "127.0.0.1",
    port: int = 8001,
) -> FastMCP:
    mcp = FastMCP("secure-knowledge-assistant", host=host, port=port)

    def principal_for(ctx: Context, tool: str) -> Principal:
        """Resolve the caller from the transport, never from tool arguments."""
        raw_key = stdio_key
        if raw_key is None:
            request = ctx.request_context.request
            raw_key = extract_key(request.headers) if request is not None else None
        return service.authenticate(raw_key, tool)

    @mcp.tool()
    def search_knowledge(query: str, ctx: Context, top_k: int = 3) -> dict:
        """Search the company knowledge base. Returns ranked snippets with the
        document, section, version and date to cite. Only content the caller's
        team may see is searched."""
        try:
            principal = principal_for(ctx, "search_knowledge")
        except AuthError:
            return dict(UNAUTHORIZED)
        return service.search_knowledge(principal, query, top_k)

    @mcp.tool()
    def get_document_section(doc_id: str, section_id: str, ctx: Context) -> dict:
        """Fetch the full text of one document section (ids come from
        search_knowledge or list_sources). Returns found=false when the section
        does not exist or is not available to the caller."""
        try:
            principal = principal_for(ctx, "get_document_section")
        except AuthError:
            return dict(UNAUTHORIZED)
        return service.get_document_section(principal, doc_id, section_id)

    @mcp.tool()
    def list_sources(ctx: Context) -> dict:
        """List the documents (with sections, version and date) available to the
        caller."""
        try:
            principal = principal_for(ctx, "list_sources")
        except AuthError:
            return dict(UNAUTHORIZED)
        return service.list_sources(principal)

    return mcp


class ApiKeyMiddleware:
    """Reject HTTP requests without a valid API key before MCP sees them."""

    def __init__(self, app, service: KnowledgeService) -> None:
        self.app = app
        self.service = service

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            try:
                self.service.authenticate(
                    extract_key(Headers(scope=scope)), "mcp_connect"
                )
            except AuthError:
                body = json.dumps(UNAUTHORIZED).encode()
                await send(
                    {
                        "type": "http.response.start",
                        "status": 401,
                        "headers": [
                            (b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode()),
                        ],
                    }
                )
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)


def create_http_app(service: KnowledgeService, host: str, port: int):
    mcp = create_mcp_server(service, host=host, port=port)
    return ApiKeyMiddleware(mcp.streamable_http_app(), service)


def main() -> int:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()

    from ska.bootstrap import build_service

    service = build_service()

    if args.transport == "stdio":
        key = os.environ.get("SKA_API_KEY")
        try:
            service.keystore.authenticate(key)
        except AuthError:
            log.error("SKA_API_KEY is missing or invalid; refusing to start.")
            return 1
        create_mcp_server(service, stdio_key=key).run(transport="stdio")
        return 0

    import uvicorn

    uvicorn.run(create_http_app(service, args.host, args.port), host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
