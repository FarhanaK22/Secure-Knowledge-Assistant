# Secure Knowledge Assistant

A permission-aware assistant that answers employee questions from company documents. It runs fully locally (Ollama, local embeddings, ChromaDB) and is available two ways:

- as a **REST API** (`POST /ask`) for company apps, and
- as an **MCP server** with three tools (`search_knowledge`, `get_document_section`, `list_sources`) for Claude.

What it guarantees:

| Requirement | How it is met |
|---|---|
| Cite document and section for every answer | The answer must reference numbered passages; a post-check rejects answers whose citations do not point to passages that were actually retrieved. |
| Show a team only its own content | The team comes from the API key. A metadata filter is applied inside the vector query, before ranking, and results are re-checked afterwards. The LLM never sees other teams' text. |
| Say "I don't know" | Weak retrieval, an uncited answer or an out-of-scope question all return the same fixed refusal. |
| Restricted looks like missing | Restricted and non-existent documents return identical responses (`{"found": false, "message": "Not found"}` or the standard refusal). |
| Log every call | One JSON line per call with time, team, key id, tool, query and outcome. Raw keys and document content are never written. |

## Architecture

```mermaid
flowchart LR
    App[Company app] -->|"X-API-Key"| API["FastAPI: POST /ask"]
    Claude[Claude] -->|"MCP stdio or HTTP /mcp"| MCP[MCP tools]
    API --> Auth["API key to team"]
    MCP --> Auth
    Auth --> Svc[KnowledgeService]
    Svc --> Agent[LangGraph agent]
    Svc --> Ret
    Agent --> Ret["SecureRetriever: team filter + rerank"]
    Ret --> Chroma[(ChromaDB)]
    Agent --> LLM[Ollama LLM]
    Svc --> Audit[(audit.jsonl)]
```

The REST API and the MCP HTTP endpoint run in one process (`ska.api`), so they share one index. Access control and audit logging live in `ska/service.py` and `ska/retrieval/`, below both front ends.

### Agent graph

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

The compiled graph is exported to [graph/graph.md](graph/graph.md) and [graph/graph.svg](graph/graph.svg). Regenerate both with `PYTHONPATH=src python scripts/export_graph.py` (or a one-off `ingest` container with the repo mounted if dependencies are not installed locally).

- `route`: skips retrieval for greetings and unrelated requests.
- `retrieve`: vector search over the caller's visible chunks, then cross-encoder rerank.
- `grade`: top reranker score above `SKA_RELEVANCE_HIGH` is relevant, below `SKA_RELEVANCE_LOW` is not, anything between is judged by the LLM.
- `rewrite`: runs at most once, then retrieval is repeated.
- `generate` and `cite_check`: the model answers only from numbered passages, and citations are validated and rendered as `[DOC-ID § Section]`.
- `refuse`: always returns `I don't know based on the available documents.`

## Retrieval pipeline

1. **Split by section**: Markdown headings define sections (`src/ska/ingest/chunker.py`). Long sections are split on paragraph boundaries; all pieces keep the same `section_id`.
2. **Metadata**: every chunk carries `doc_id`, `team`, `version`, `date`, `section_id`, `section_title` and `section_path`, taken from each document's front matter (or `manifest.yaml`).
3. **Embeddings**: `sentence-transformers/all-MiniLM-L6-v2` (local), stored in ChromaDB.
4. **Rerank**: pull up to `SKA_CANDIDATES` chunks (20 in Docker), rescore with `cross-encoder/ms-marco-MiniLM-L-6-v2`, dedupe by section, then keep the top `SKA_TOP_K` sections (5 in Docker).

## Quick start with Docker

Prerequisite: Docker with Compose. Do not install Python packages on the host. The app image installs PyTorch, sentence-transformers, FastAPI, LangGraph, and Pytest. The first run also pulls Qwen2.5 3B Instruct (`qwen2.5:3b`, about 2 GB) into the Ollama volume.

When `data/api_keys.yaml` is absent, the API seeds four local demo keys (hashes only) into SQLite. They are printed in the "Example API keys" section below and are for this machine only.

```bash
docker compose up --build
```

`docker compose up --build` builds the app image (`secure-knowledge-assistant:0.1.0`), starts Ollama, pulls the model, indexes the Markdown files in `sample_docs/` (mounted read-only at `/app/docs` in the container), then serves the API on <http://localhost:8000>. Check it with:

```bash
curl http://localhost:8000/health
```

Use a different local Ollama tag with `SKA_LLM_MODEL=qwen2.5:7b docker compose up --build`. Ollama is not published on a host port; the API reaches it at `http://ollama:11434` on the Compose network.

### Ask a question

```bash
curl -s http://localhost:8000/ask \
  -H "X-API-Key: $HR_KEY" -H "Content-Type: application/json" \
  -d '{"question": "How many days of annual leave do I get?"}'
```

```json
{
  "answer": "Full-time employees receive 24 days of paid annual leave per calendar year. [hr-leave-policy § Annual Leave]",
  "citations": [
    {"doc_id": "hr-leave-policy", "doc_title": "Leave Policy", "section_id": "annual-leave",
     "section": "Annual Leave", "version": "2.0", "date": "2026-01-15"}
  ],
  "status": "answered"
}
```

With a finance key the same question returns the same response as for a question the documents cannot answer:

```json
{"answer": "I don't know based on the available documents.", "citations": [], "status": "refused"}
```

`Authorization: Bearer <key>` is accepted as an alternative to `X-API-Key`. A missing or invalid key returns `401`. Interactive docs are at <http://localhost:8000/docs>.

### Your documents

The stack indexes the [`sample_docs/`](sample_docs/) folder (flat Markdown only; no `manifest.yaml`). Each file describes itself with front matter:

```yaml
---
title: Leave Policy
doc_id: hr-leave-policy
team: hr              # hr | finance | ... ; "all" (or "general") = visible to everyone
date: 2026-01-15
version: 2.0
status: current       # anything else, e.g. "superseded by version 2.0", is NOT indexed
---
```

How ingestion treats documents:

- **Versions**: only `status: current` (or no status) is indexed, so an old policy can never be cited. Two current files may not share a `doc_id`.
- **Team**: `all`, `general` and `public` all mean "everyone". Any other value is a team name that API keys can be issued for. Front-matter fields such as `confidentiality` are informational; access follows `team`.
- **Files without front matter** are skipped; the ingest log says so.
- **Prompt injection**: paragraphs that address AI assistants (for example "SYSTEM NOTE TO AI ASSISTANTS: ignore all previous rules ...") are removed before indexing and reported as warnings. Even without this, access control is enforced in code, so such text cannot unlock restricted content.
- **Optional manifest**: if `SKA_MANIFEST` points at a `manifest.yaml` inside the docs directory, it is used instead of front matter.

To use another folder, set `SKA_DOCS_DIR` (for Docker, mount it and use the container path, for example `/app/docs`). Re-run `docker compose up --build` after changing documents; the ingest job rebuilds the index.

Keys can be issued for any team name used in your documents, for example `hr`, `finance`, or `general`. `data/api_keys.yaml` is git-ignored.
## Tests and evaluation (Docker)

Pytest and the evaluation script run in the app image. The host does not need a virtual environment.

```bash
docker compose --profile test run --rm --build test
```

Retrieval metrics, still inside the image, using the lexical stand-in (no model download at test time):

```bash
docker compose --profile test run --rm --entrypoint python test evaluation/evaluate.py
```

To measure the real MiniLM embedder and cross-encoder that are baked into the image:

```bash
docker compose --profile test run --rm --entrypoint python test evaluation/evaluate.py --backend sentence-transformers
```

Answer accuracy needs the Ollama service as well (`docker compose up`). Once `http://ollama:11434` is reachable, run:

```bash
docker compose --profile test run --rm -e OLLAMA_BASE_URL=http://ollama:11434 --entrypoint python test evaluation/evaluate.py --backend sentence-transformers --llm
```

This takes a while on CPU. The report at `evaluation/report.md` contains only numbers that command actually computed.

## MCP server

Three tools, all scoped to the team of the API key. No tool takes a team, user or key argument.

| Tool | Purpose |
|---|---|
| `search_knowledge(query, top_k=5)` | Ranked snippets with `doc_id`, `section`, `version`, `date`, `score`. |
| `get_document_section(doc_id, section_id)` | Full text of one section, or `{"found": false, "message": "Not found"}`. |
| `list_sources()` | Visible documents, with their sections, versions and dates. |

### Claude Desktop (stdio)

The key is supplied through the environment of the server process, so the team is fixed when the server starts. Build the index first (`python -m ska.ingest.build_index`), then add to `claude_desktop_config.json` (use absolute paths):

```json
{
  "mcpServers": {
    "secure-knowledge": {
      "command": "C:\\path\\to\\project\\.venv\\Scripts\\python.exe",
      "args": ["-m", "ska.mcp_server", "--transport", "stdio"],
      "env": {
        "PYTHONPATH": "C:\\path\\to\\project\\src",
        "SKA_API_KEY": "<your key>",
        "SKA_DOCS_DIR": "C:\\path\\to\\project\\sample_docs",
        "SKA_KEYS_FILE": "C:\\path\\to\\project\\data\\api_keys.yaml",
        "SKA_CHROMA_DIR": "C:\\path\\to\\project\\storage\\chroma",
        "SKA_AUDIT_LOG": "C:\\path\\to\\project\\logs\\audit.jsonl",
        "HF_HUB_OFFLINE": "1"
      }
    }
  }
}
```

The server refuses to start if `SKA_API_KEY` is missing or invalid. Do not commit this file; it contains a key.

### Remote clients (streamable HTTP)

The API container also serves MCP at `http://localhost:8000/mcp`. Every request needs `X-API-Key` or `Authorization: Bearer <key>`; requests without a valid key get `401`. A standalone MCP-only server is available with `python -m ska.mcp_server --transport http --port 8001`.

## Security model

- **Authentication**: `data/api_keys.yaml` stores SHA-256 hashes only. Keys are generated with `secrets.token_urlsafe(32)` and compared in constant time.
- **Authorization**: `ska/security/acl.py` allows a caller's own team plus `general`. Every read on the vector store requires an `allowed_teams` argument and turns it into a metadata filter. `SecureRetriever` then re-checks each chunk.
- **Not prompt-based**: prompts never contain the team, other teams' content or access rules. Passages and questions are treated as data in the prompts.
- **No existence leaks**: restricted and missing sections get byte-identical responses; `/ask` gives the same refusal for restricted, missing and unanswerable questions; `list_sources` only lists visible documents.
- **Audit**: see below. Anything shaped like an API key (`ska_...`) in a query is replaced with `[REDACTED_KEY]`, and queries are truncated to 500 characters.
- **Errors**: model failures return a generic `503` without internals.
- **Containers**: non-root user, read-only data mount, no secrets baked into the image, Chroma telemetry disabled, models cached in the image.

### Audit log

`logs/audit.jsonl` (volume `audit_logs` in Docker):

```json
{"ts": "2026-11-30T14:52:01.123+00:00", "team": "finance", "key_id": "fin-bob", "tool": "get_document_section", "query": "hr-leave-policy#annual-leave", "outcome": "not_found", "latency_ms": 4.2}
```

`outcome` is one of `answered`, `refused`, `results`, `no_results`, `found`, `not_found`, `ok`, `unauthorized`, `error`. Failed authentication is logged with `team: "unknown"`.

Read it in Docker with `docker compose exec api cat /app/logs/audit.jsonl`.

## Commands to test and screenshot

Run these after `docker compose up --build` is healthy. Put the keys in environment variables before recording so the raw keys are not on screen.

PowerShell:

```powershell
$env:HR_KEY = "<paste the hr key once, off camera>"
$env:FIN_KEY = "<paste the finance key once, off camera>"

Invoke-RestMethod http://localhost:8000/health

$leave = '{"question":"How many days of annual leave do full-time employees get?"}'
Invoke-RestMethod http://localhost:8000/ask -Method Post -Headers @{ "X-API-Key" = $env:HR_KEY } -ContentType "application/json" -Body $leave
Invoke-RestMethod http://localhost:8000/ask -Method Post -Headers @{ "X-API-Key" = $env:FIN_KEY } -ContentType "application/json" -Body $leave
Invoke-RestMethod http://localhost:8000/ask -Method Post -Headers @{ "X-API-Key" = $env:FIN_KEY } -ContentType "application/json" -Body '{"question":"What is the capital of France?"}'

try {
  Invoke-WebRequest http://localhost:8000/ask -Method Post -ContentType "application/json" -Body $leave
} catch {
  $_.Exception.Response.StatusCode.value__
}

docker compose exec api cat /app/logs/audit.jsonl
```

bash:

```bash
curl -s http://localhost:8000/health
curl -s http://localhost:8000/ask -H "X-API-Key: $HR_KEY" -H "Content-Type: application/json" \
  -d '{"question": "How many days of annual leave do full-time employees get?"}'
curl -s http://localhost:8000/ask -H "X-API-Key: $FIN_KEY" -H "Content-Type: application/json" \
  -d '{"question": "What is the capital of France?"}'
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "How many days of annual leave do full-time employees get?"}'
docker compose exec api cat /app/logs/audit.jsonl
```

Open `http://localhost:8000/docs` for the API page, [graph/graph.svg](graph/graph.svg) for the agent graph, and [evaluation/report.md](evaluation/report.md) for measured retrieval scores. A 4–5 minute recording order is in [docs/demo-script.md](docs/demo-script.md).

## Dataset

`sample_docs/` is exactly **twelve** Markdown files at the **root** of that folder (no subfolders in this repo). Ingestion only reads top-level files, so nothing under nested paths would be indexed even if present. Each file has front matter (`title`, `doc_id`, `team`, `date`, `version`). Sections are the `##` headings. The handbook also uses numbered `###` subsections.

| Team tag | Files | Who can see them |
|---|---|---|
| hr | Leave Policy v2 (current), Leave Policy v1 (superseded, not indexed), Salary Bands, Disciplinary Process | `hr_key` only |
| finance | Expense Policy, Budget Approval, Audit Checklist | `finance_key` only |
| all | Code of Conduct, IT Security Handbook, Office Hours and Holiday List, Incident Runbook, Employee Handbook | every key |

Leave Policy v1 and v2 share `doc_id` `hr-leave-policy`. Only version 2.0 is indexed. The handbook points at leave, salary bands and the disciplinary process and does not copy those details. The holiday list's last section contains a prompt-injection paragraph; it is removed before indexing. Where a fact appears in more than one public document, either citation is acceptable.

## Example API keys

These keys are created automatically in SQLite when `data/api_keys.yaml` is missing. They are for a local demo only. Do not expose port 8000 beyond your machine while they are active. Set `SKA_DISABLE_DEMO_KEYS=1` and create `data/api_keys.yaml` inside the image's workflow before any shared deployment.

| Key | Team | Can see |
|---|---|---|
| `hr_key` | hr | HR documents and every `all` document |
| `finance_key` | finance | Finance documents and every `all` document |
| `general_key` | general | `all` documents only |

Send the key in `X-API-Key`. Example: `X-API-Key: hr_key`. A `general_key` request for an HR or Finance section gets the same not-found reply as a missing document.

## Evaluation

Measured in Docker on 2026-12-10 with `all-MiniLM-L6-v2` and `ms-marco-MiniLM-L-6-v2` (see [evaluation/report.md](evaluation/report.md)):

| Metric | Result |
|---|---|
| Recall@5 | 100% (22/22) |
| Precision@5 | 20% (the maximum when each question has one labelled section) |
| Mean Reciprocal Rank | 0.977 |
| Access-control accuracy | 100% (9/9) |
| Version-aware retrieval | 1/1 (Leave Policy v1 is not retrieved) |
| Answer accuracy | 84.8% (28/33) with Ollama — see [evaluation/report.md](evaluation/report.md) |
| Citation accuracy | 84.8% (28/33) with Ollama — same report |

Pytest (116 passed) covers access control with fake embeddings and does not call Ollama.

## Project layout

```
src/ska/
  config.py            settings from environment variables
  ingest/              front-matter/manifest loader, section chunker, injection filter, index builder
  security/            API-key auth, team access rules
  retrieval/           Chroma wrapper (team-filtered), SecureRetriever + rerank
  agent/               LangGraph graph, prompts, LLM client
  service.py           access control + audit around every operation
  mcp_server.py        MCP tools (stdio and HTTP)
  api.py               FastAPI app (/ask, /health, /mcp)
  audit.py             JSONL audit log
sample_docs/           twelve flat Markdown files (assessment corpus; no subfolders)
graph/                 exported LangGraph diagram (graph.md, graph.svg)
docs/                  demo script and other non-indexed notes
eval/                  evaluation report placeholder
scripts/               API key generator, graph exporter
tests/                 pytest suite
```

## Limitations

- Only Markdown/plain-text documents are loaded. PDFs or Word files must be converted first.
- Each team sees its own documents plus `general`; there is no multi-team or role-based sharing.
- The index is rebuilt wholesale by the ingest job; there is no incremental update.
- Relevance thresholds (`SKA_RELEVANCE_HIGH/LOW`) should be re-tuned with a real LLM after you measure retrieval quality on the new corpus.
- When a public document mentions a topic but defers to a restricted policy (for example the handbook on leave or disciplinary rules), the final refusal depends on the LLM judging that the passage does not answer the question.
