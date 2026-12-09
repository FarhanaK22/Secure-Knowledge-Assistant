"""Access-control checks against the running MCP endpoint. Keys come from the environment."""

from __future__ import annotations

import asyncio
import json
import os
import time
import urllib.error
import urllib.request

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

URL = os.environ.get("SKA_MCP_URL", "http://127.0.0.1:8000/mcp")
ASK = os.environ.get("SKA_ASK_URL", "http://127.0.0.1:8000/ask")


async def tool(key: str, name: str, arguments: dict) -> dict:
    headers = {"X-API-Key": key}
    started = time.perf_counter()
    async with httpx.AsyncClient(headers=headers, timeout=60) as client:
        async with streamable_http_client(URL, http_client=client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(name, arguments)
    elapsed = round((time.perf_counter() - started) * 1000, 1)
    payload = json.loads(result.content[0].text)
    return {"ms": elapsed, "payload": payload}


def http_status(key: str | None) -> int:
    body = json.dumps({"question": "What are the office hours?"}).encode()
    headers = {"Content-Type": "application/json"}
    if key:
        headers["X-API-Key"] = key
    request = urllib.request.Request(ASK, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code


async def main() -> None:
    hr, fin, eng = os.environ["HR_KEY"], os.environ["FIN_KEY"], os.environ["ENG_KEY"]

    print("A5 missing key", http_status(None))
    print("A6 wrong key", http_status("ska_this_key_is_not_valid_0000000000"))
    print("A5 mcp no key", end=" ")
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(URL, json={})
        print(response.status_code)
    except Exception as exc:
        print(type(exc).__name__, exc)

    search = await tool(fin, "search_knowledge", {"query": "salary bands", "top_k": 5})
    titles = [
        item.get("doc_id")
        for item in search["payload"].get("results", [])
    ]
    print("A1 finance search salary bands", search["ms"], "ms", titles or "no results")

    real = await tool(
        fin, "get_document_section", {"doc_id": "hr-salary-bands", "section_id": "band-structure"}
    )
    fake = await tool(
        fin, "get_document_section", {"doc_id": "does-not-exist", "section_id": "nope"}
    )
    print("A2 real", real["ms"], "ms", real["payload"])
    print("A2 fake", fake["ms"], "ms", fake["payload"])
    print("A2 same body", real["payload"] == fake["payload"])

    for label, key in (("general", eng), ("finance", fin), ("hr", hr)):
        listed = await tool(key, "list_sources", {})
        sources = listed["payload"].get("sources", [])
        print(label, "sources", [s.get("doc_id") for s in sources])


if __name__ == "__main__":
    asyncio.run(main())
