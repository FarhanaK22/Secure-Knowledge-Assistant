# Secure Knowledge Assistant

A permission-aware Q&A system over company policy documents. It answers from indexed content only, cites document and section, enforces team access in server code (not prompts), and refuses when nothing relevant is available.

**Interfaces**

| Interface | Entry point | Use case |
|-----------|-------------|----------|
| REST API | `POST /ask`, `GET /sources`, `GET /health` | Company apps, browser UI at `/` |
| MCP | `search_knowledge`, `get_document_section`, `list_sources` | Claude Desktop (stdio) or HTTP at `/mcp` |

**Stack (local):** Ollama (LLM), sentence-transformers + ChromaDB (embeddings), cross-encoder rerank, LangGraph agent, FastAPI, Docker Compose.

Problem statement and deliverables: [Assessment _ C2 Level.md](Assessment%20_%20C2%20Level.md).

---

## What this project does

| Requirement | Implementation |
|-------------|----------------|
| Citations on every answer | Agent uses numbered passages `[S1]`…; `cite_check` validates markers and returns structured `citations[]` plus `[doc-id § Section]` in `answer`. |
| Team-scoped content | `Principal` from API key only → `allowed_teams` filter in Chroma **before** rerank; second check in `SecureRetriever`. |
| “I don’t know” when appropriate | Fixed `REFUSAL_MESSAGE` for weak retrieval, bad citations, out-of-scope, or cross-team questions via `/ask`. |
| Restricted ≡ missing | Tools return `{"found": false, "message": "Not found"}`; `/ask` uses the same refusal shape for restricted and unanswerable. |
| Audit | Append-only `audit.jsonl`: time, team, `key_id`, tool, query (redacted), outcome — no raw keys or document/answer bodies. |

---

## Architecture

```mermaid
flowchart LR
    App[Company app] -->|"X-API-Key"| API["FastAPI: POST /ask"]
    Claude[Claude] -->|"MCP stdio or HTTP /mcp"| MCP[MCP tools]
    API --> Auth["API key → team"]
    MCP --> Auth
    Auth --> Svc[KnowledgeService]
    Svc --> Agent[LangGraph agent]
    Svc --> Ret
    Agent --> Ret["SecureRetriever: team filter + rerank"]
    Ret --> Chroma[(ChromaDB)]
    Agent --> LLM[Ollama LLM]
    Svc --> Audit[(audit.jsonl)]
```

Access control and logging are centralized in [`src/ska/service.py`](src/ska/service.py). The API and MCP HTTP endpoint share one process ([`src/ska/api.py`](src/ska/api.py)) and one vector index.

### LangGraph agent

Visual diagram: **[graph/graph.svg](graph/graph.svg)** (source: [graph/graph.md](graph/graph.md)).

```mermaid
flowchart TD
    startNode([start]) --> route
    route -->|"knowledge question"| retrieve
    route -->|"out of scope"| refuse
    retrieve --> grade
    grade -->|"relevant"| generate
    grade -->|"weak, not yet rewritten"| rewrite
    grade -->|"weak, already rewritten"| refuse
    rewrite --> retrieve
    generate --> cite_check
    cite_check -->|"valid citations"| endNode([end])
    cite_check -->|"missing or invalid citation"| refuse
    refuse --> endNode
```

| Node | Role |
|------|------|
| `route` | Skips retrieval for trivial or out-of-scope input. |
| `retrieve` | Embed query → team-filtered vector search → cross-encoder rerank. |
| `grade` | Score thresholds or LLM yes/no on relevance. |
| `rewrite` | At most **one** query rewrite, then retrieve again. |
| `generate` / `cite_check` | Answer from context; reject invalid `[S#]` citations. |
| `refuse` | `REFUSAL_MESSAGE`, empty `citations`, `status: refused`. |

Graph export: `PYTHONPATH=src python scripts/export_graph.py` → updates `graph/graph.md` and `graph/graph.svg`.

Implementation: [`src/ska/agent/graph.py`](src/ska/agent/graph.py).

---

## Retrieval pipeline

1. **Sections** — Markdown `##` headings ([`src/ska/ingest/chunker.py`](src/ska/ingest/chunker.py)); long sections split on paragraphs, same `section_id`.
2. **Metadata** — `doc_id`, `team`, `version`, `date`, section fields from front matter or optional `manifest.yaml` (`SKA_MANIFEST`) ([`src/ska/ingest/loader.py`](src/ska/ingest/loader.py)).
3. **Embeddings** — `sentence-transformers/all-MiniLM-L6-v2` → ChromaDB ([`src/ska/retrieval/store.py`](src/ska/retrieval/store.py)).
4. **Rerank** — Up to `SKA_CANDIDATES` (20 in Compose), `cross-encoder/ms-marco-MiniLM-L-6-v2`, dedupe by section, top `SKA_TOP_K` (5).

Only `status: current` documents are indexed; superseded versions are skipped.

---

## Repository map

| Path | Purpose |
|------|---------|
| [`src/ska/api.py`](src/ska/api.py) | FastAPI: `/ask`, `/health`, `/sources`, `/documents/.../sections`, mounts `/mcp` |
| [`src/ska/mcp_server.py`](src/ska/mcp_server.py) | Three MCP tools; key from env (stdio) or headers (HTTP) |
| [`src/ska/service.py`](src/ska/service.py) | Auth, ACL, audit for all operations |
| [`src/ska/security/auth.py`](src/ska/security/auth.py) | API keys (SHA-256 hashes) |
| [`src/ska/security/acl.py`](src/ska/security/acl.py) | Team visibility rules |
| [`src/ska/retrieval/retriever.py`](src/ska/retrieval/retriever.py) | `SecureRetriever` |
| [`src/ska/ingest/build_index.py`](src/ska/ingest/build_index.py) | Index build CLI |
| [`sample_docs/`](sample_docs/) | **Canonical corpus** — twelve flat `.md` files at folder root |
| [`evaluation/test_questions.json`](evaluation/test_questions.json) | Labelled eval questions |
| [`evaluation/evaluate.py`](evaluation/evaluate.py) | Generates [`evaluation/report.md`](evaluation/report.md) |
| [`graph/graph.svg`](graph/graph.svg) | Agent flow diagram |
| [`docker-compose.yml`](docker-compose.yml) | Ollama, ingest, API, test profile |
| [`data/api_keys.yaml`](data/api_keys.yaml) | Key hashes (use `scripts/generate_api_key.py` to add keys) |
| [`tests/`](tests/) | Pytest (API, ACL, MCP, agent, retrieval, ingest) |

The [`docs/`](docs/) folder holds legacy copies of some markdown files; **only** `sample_docs/` is indexed by default.

---

## Corpus (`sample_docs/`)

Twelve Markdown files at the **root** of `sample_docs/` (no subfolders). Example front matter:

```yaml
---
title: Leave Policy
doc_id: hr-leave-policy
team: hr
date: 2026-01-15
version: 2.0
status: current
---
```

| Team in front matter | Who can access |
|----------------------|----------------|
| `hr` | HR API keys |
| `finance` | Finance API keys |
| `all` / `general` | Every authenticated key |

`hr-leave-policy` v1 is on disk with `status: superseded` and is **not** indexed; v2 is current. Ingest strips “SYSTEM NOTE TO AI ASSISTANTS” paragraphs ([`src/ska/ingest/sanitize.py`](src/ska/ingest/sanitize.py)) before embedding.

---

## API reference (`POST /ask`)

**Headers:** `Content-Type: application/json`, `X-API-Key: <secret>` (or `Authorization: Bearer <secret>`).

**Body:** `{"question": "..."}`

**Response:**

```json
{
  "answer": "… [hr-leave-policy § Annual Leave]",
  "citations": [
    {
      "doc_id": "hr-leave-policy",
      "section_id": "annual-leave",
      "section": "Annual Leave",
      "version": "2.0",
      "date": "2026-01-15"
    }
  ],
  "status": "answered"
}
```

`status` is `answered` or `refused`. OpenAPI: <http://localhost:8000/docs>.

---

## Run with Docker

Prerequisites: Docker Compose. Host Python is optional.

```bash
docker compose up --build
```

Services: **ollama** (LLM), **ingest** (one-shot index), **api** (port **8000**). Models: `qwen2.5:3b`, MiniLM embedder/reranker baked in image.

```bash
curl http://localhost:8000/health
```

Re-index after corpus changes:

```bash
docker compose run --rm ingest
```

Environment defaults: [`docker-compose.yml`](docker-compose.yml) (`SKA_DOCS_DIR`, `SKA_TOP_K`, `SKA_CHROMA_DIR`, etc.).

If `data/api_keys.yaml` is missing at startup, demo key **hashes** are seeded into SQLite (see table below). When the YAML file exists, it is the key registry.

---

## Commands

### Issue an API key

```bash
docker compose run --rm -v ./data:/app/data --entrypoint python api \
  scripts/generate_api_key.py <key_id> <team> --file /app/data/api_keys.yaml
```

Teams: `hr`, `finance`, `general`. The raw `ska_...` key is printed once.

### Ask (bash)

```bash
curl -s http://localhost:8000/ask \
  -H "X-API-Key: hr_key" -H "Content-Type: application/json" \
  -d '{"question": "How many unused annual leave days can be carried over until 31 March?"}'
```

### Ask (PowerShell)

```powershell
Invoke-RestMethod http://localhost:8000/ask -Method Post `
  -Headers @{ "X-API-Key" = "hr_key" } -ContentType "application/json" `
  -Body '{"question": "How many unused annual leave days can be carried over until 31 March?"}'
```

### List sources and audit

```bash
curl -s http://localhost:8000/sources -H "X-API-Key: hr_key"
docker compose exec -T api cat /app/logs/audit.jsonl
```

```powershell
Invoke-RestMethod http://localhost:8000/sources -Headers @{ "X-API-Key" = "hr_key" }
docker compose exec -T api tail -20 /app/logs/audit.jsonl
```

### Tests

```bash
docker compose --profile test run --rm --build test
```

### Evaluation report

Retrieval only (real embedder/reranker):

```bash
docker compose --profile test run --rm --entrypoint python test \
  evaluation/evaluate.py --backend sentence-transformers
```

Retrieval + answer + citation accuracy (Ollama must be running):

```bash
docker compose --profile test run --rm -e OLLAMA_BASE_URL=http://ollama:11434 \
  --entrypoint python test evaluation/evaluate.py --backend sentence-transformers --llm
```

Output: [`evaluation/report.md`](evaluation/report.md). Summary pointer: [`eval/report.md`](eval/report.md).

---

## MCP

| Tool | Description |
|------|-------------|
| `search_knowledge(query, top_k=5)` | Ranked snippets (`doc_id`, section, version, date, score). |
| `get_document_section(doc_id, section_id)` | Full section text or `found: false`. |
| `list_sources()` | Documents and sections visible to the caller’s team. |

**HTTP:** `http://localhost:8000/mcp` with the same API key headers as REST.

**Stdio (Claude Desktop):** `python -m ska.mcp_server --transport stdio` with `SKA_API_KEY` in env ([`src/ska/mcp_server.py`](src/ska/mcp_server.py)).

Team never comes from tool arguments or the user question — only from the key.

---

## Security model

- **Auth:** Hashes in `data/api_keys.yaml`; constant-time compare ([`src/ska/security/auth.py`](src/ska/security/auth.py)).
- **ACL:** Own team + `general` / public docs ([`src/ska/security/acl.py`](src/ska/security/acl.py)).
- **Audit:** [`src/ska/audit.py`](src/ska/audit.py) — fields listed above; no answer or policy text logged.
- **Failures:** LLM errors → HTTP `503` without stack details to clients.

Example audit line:

```json
{"ts": "2026-12-10T12:45:54.688+00:00", "team": "finance", "key_id": "finance_key", "tool": "get_document_section", "query": "hr-salary-bands#band-structure", "outcome": "not_found", "latency_ms": 45.2}
```

---

## Example API keys (local demo)

| Secret (demo) | `key_id` | Team | Access |
|---------------|----------|------|--------|
| `hr_key` | `hr_key` | hr | HR + public docs |
| `finance_key` | `finance_key` | finance | Finance + public |
| `general_key` | `general_key` | general | Public docs only |

When using `data/api_keys.yaml`, the secret must match the stored hash (often `ska_...` from `generate_api_key.py`, not the literal `hr_key`).

---

## Evaluation snapshot

From [`evaluation/report.md`](evaluation/report.md) (regenerate with commands above):

| Metric | Result |
|--------|--------|
| Recall@5 | 100% (22/22) |
| Access-control accuracy | 100% (9/9) |
| Answer / citation accuracy | See report (requires `--llm`) |

Pytest uses a fake LLM/embedder and does not require Ollama.

---

## Limitations

- Top-level `sample_docs/` only unless a manifest is provided.
- Whole-index rebuild on ingest; no incremental updates.
- Single team per key (own team + public).
- Relevance thresholds `SKA_RELEVANCE_HIGH` / `SKA_RELEVANCE_LOW` may need tuning if you change LLM or corpus.