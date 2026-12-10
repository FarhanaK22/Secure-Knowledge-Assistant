# Demo script (4–5 minutes)

| Time | Show | Say |
|------|------|-----|
| 0:00 | `README.md` architecture diagram and [graph/graph.svg](../graph/graph.svg) | The problem, and the three layers: retrieval, MCP/API, LangGraph agent. |
| 0:45 | `docker compose up --build` (already running) and `GET /health` | One Compose stack: Ollama, ingest over `sample_docs/`, API on port 8000. |
| 1:30 | HR key: `POST /ask` for annual leave | Answer with citation from the indexed handbook or leave policy. |
| 2:10 | Finance key: salary band question and an off-topic question | Standard refusal when documents do not cover the question or the caller cannot see the content. |
| 3:00 | Missing API key → `401` | Authentication before any retrieval. |
| 3:30 | `audit.jsonl` tail | Every call logged without raw keys or document bodies. |
| 4:15 | MCP tools in Claude (optional) | Same team scope and tools as the REST API. |