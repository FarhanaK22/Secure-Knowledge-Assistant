"""MCP server: tool contract, team-from-key, and HTTP header authentication."""

import asyncio
import json
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from ska.api import create_app
from ska.mcp_server import create_http_app, create_mcp_server
from tests.conftest import FIN_KEY, HR_KEY


def call_tool(server, name, arguments):
    """Call a tool in-process and return its structured result."""
    result = asyncio.run(server.call_tool(name, arguments))
    if isinstance(result, tuple):  # (content blocks, structured content)
        content, structured = result
        if structured is not None:
            return structured.get("result", structured)
        result = content
    if isinstance(result, dict):
        return result
    return json.loads(result[0].text)


def test_exposes_exactly_three_tools_without_team_argument(service):
    server = create_mcp_server(service, stdio_key=HR_KEY)
    tools = asyncio.run(server.list_tools())
    assert {t.name for t in tools} == {
        "search_knowledge",
        "get_document_section",
        "list_sources",
    }
    for tool in tools:
        assert "team" not in tool.inputSchema.get("properties", {})
        assert "api_key" not in tool.inputSchema.get("properties", {})


def test_team_comes_from_the_key(service):
    hr_server = create_mcp_server(service, stdio_key=HR_KEY)
    fin_server = create_mcp_server(service, stdio_key=FIN_KEY)

    hr_ids = {s["doc_id"] for s in call_tool(hr_server, "list_sources", {})["sources"]}
    fin_ids = {s["doc_id"] for s in call_tool(fin_server, "list_sources", {})["sources"]}
    assert "hr-leave-policy" in hr_ids and "hr-leave-policy" not in fin_ids

    found = call_tool(
        hr_server,
        "get_document_section",
        {"doc_id": "hr-leave-policy", "section_id": "annual-leave"},
    )
    assert found["found"] is True
    hidden = call_tool(
        fin_server,
        "get_document_section",
        {"doc_id": "hr-leave-policy", "section_id": "annual-leave"},
    )
    assert hidden == {"found": False, "message": "Not found"}


def test_search_returns_citation_fields(service):
    server = create_mcp_server(service, stdio_key=HR_KEY)
    out = call_tool(server, "search_knowledge", {"query": "annual leave days", "top_k": 3})
    first = out["results"][0]
    assert first["doc_id"] == "hr-leave-policy"
    assert {"section", "section_id", "version", "date", "score", "snippet"} <= set(first)


def test_invalid_stdio_key_gets_unauthorized(service):
    server = create_mcp_server(service, stdio_key="ska_invalid_key_000000000000000000")
    assert call_tool(server, "list_sources", {}) == {"error": "Unauthorized"}


# -- HTTP transport ------------------------------------------------------------


@pytest.fixture(params=["standalone", "mounted_in_api"])
def http_server(request, service):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    app = (
        create_http_app(service, "127.0.0.1", port)
        if request.param == "standalone"
        else create_app(service)
    )
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    yield f"http://127.0.0.1:{port}/mcp"
    server.should_exit = True
    thread.join(timeout=5)


def test_http_rejects_missing_or_bad_key(http_server):
    for headers in ({}, {"X-API-Key": "nope"}):
        response = httpx.post(http_server, json={}, headers=headers)
        assert response.status_code == 401


def test_http_client_team_comes_from_header(http_server):
    async def list_ids(key):
        async with httpx.AsyncClient(headers={"X-API-Key": key}) as client:
            async with streamable_http_client(http_server, http_client=client) as (
                read,
                write,
                _,
            ):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    result = await session.call_tool("list_sources", {})
                    payload = json.loads(result.content[0].text)
                    return {s["doc_id"] for s in payload["sources"]}

    assert "hr-leave-policy" in asyncio.run(list_ids(HR_KEY))
    assert "hr-leave-policy" not in asyncio.run(list_ids(FIN_KEY))
