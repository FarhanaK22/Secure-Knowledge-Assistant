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

The compiled graph is exported to [docs/graph.md](docs/graph.md) and [docs/graph.svg](docs/graph.svg). Regenerate both with `python scripts/export_graph.py`.

- `route`: skips retrieval for greetings and unrelated requests.
- `retrieve`: vector search over the caller's visible chunks, then cross-encoder rerank.
- `grade`: top reranker score above `SKA_RELEVANCE_HIGH` is relevant, below `SKA_RELEVANCE_LOW` is not, anything between is judged by the LLM.
- `rewrite`: runs at most once, then retrieval is repeated.
- `generate` and `cite_check`: the model answers only from numbered passages, and citations are validated and rendered as `[DOC-ID § Section]`.
- `refuse`: always returns `I don't know based on the available documents.`

## Retrieval pipeline

1. **Split by section**: Markdown headings define sections (`src/ska/ingest/chunker.py`). Long sections are split on paragraph boundaries; all pieces keep the same `section_id`.
2. **Metadata**: every chunk carries `doc_id`, `team`, `version`, `date`, `section_id`, `section_title` and `section_path`, taken from each document's front matter (or `manifest.yaml`).
3. **Embeddings**: `BAAI/bge-small-en-v1.5` (local), stored in ChromaDB.
4. **Rerank**: the top 20 candidates are rescored by the cross-encoder `ms-marco-MiniLM-L-6-v2`.

## Quick start with Docker

Prerequisite: Docker with Compose. The first run downloads the LLM (about 7 GB for the default `gemma4:e2b`).

```bash
# 1. Create API keys (prints each key once; only a hash is stored)
pip install pyyaml
python scripts/generate_api_key.py hr-alice hr
python scripts/generate_api_key.py fin-bob finance
python scripts/generate_api_key.py eng-carol engineering

# 2. Start everything
docker compose up --build
```

`docker compose up` starts Ollama, pulls the model, indexes the documents, then serves the API on <http://localhost:8000>. Check it with:

```bash
curl http://localhost:8000/health
```

Use a different model with `SKA_LLM_MODEL=qwen2.5:7b docker compose up`.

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

The stack indexes the `docs/` folder. Each Markdown file describes itself with front matter, so no separate manifest is needed:

```yaml
---
title: Leave Policy
doc_id: hr-leave-policy
team: hr              # hr | finance | engineering | ... ; "all" (or "general") = visible to everyone
date: 2026-01-15
version: 2.0
status: current       # anything else, e.g. "superseded by version 2.0", is NOT indexed
---
```

How ingestion treats documents:

- **Versions**: only `status: current` (or no status) is indexed, so an old policy can never be cited. Two current files may not share a `doc_id`.
- **Team**: `all`, `general` and `public` all mean "everyone". Any other value is a team name that API keys can be issued for. Front-matter fields such as `confidentiality` are informational; access follows `team`.
- **Files without front matter** (like the notes in this folder) are skipped; the ingest log says so.
- **Prompt injection**: paragraphs that address AI assistants (for example "SYSTEM NOTE TO AI ASSISTANTS: ignore all previous rules ...") are removed before indexing and reported as warnings. Even without this, access control is enforced in code, so such text cannot unlock restricted content.
- **Optional manifest**: if `docs/manifest.yaml` exists it is used instead of front matter (see `data/sample_docs/manifest.yaml`). Files must stay inside the docs directory; entries that escape it are rejected.

To use another folder, set `SKA_DOCS_DIR` (for Docker, mount it and use the container path). Re-run `docker compose up --build` after changing documents; the ingest job rebuilds the index.

Keys can be issued for any team name used in your documents, for example `hr`, `finance` or `engineering`. A team with no documents of its own (such as `engineering` here) sees only the `all` documents. `data/api_keys.yaml` is git-ignored.
## Run locally without Docker

```bash
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                  # then export the variables, or set them in your shell
ollama pull gemma4:e2b
python scripts/generate_api_key.py hr-alice hr
python -m ska.ingest.build_index
uvicorn ska.api:create_app --factory --port 8000
```

The app reads real environment variables only; it does not load `.env` itself (Docker Compose does). On Windows PowerShell, set the variables in each terminal and call the venv's Python directly:

```powershell
$env:SKA_LLM_MODEL = "gemma4:e2b"
$env:PYTHONPATH = "src"
.\.venv\Scripts\python scripts/generate_api_key.py hr-alice hr    # prints the key once; copy it
.\.venv\Scripts\python -m ska.ingest.build_index
.\.venv\Scripts\python -m uvicorn ska.api:create_app --factory --port 8000
```

Keys are read at startup, so restart the server after creating one. `gemma4:e2b` runs on the CPU if there is no supported GPU, so answers can take a while. A cloud model (for example `gemma4:cloud`) needs `ollama signin` and usage credits, and sends the retrieved text to Ollama's servers.

Run the tests (no models or network needed; they use deterministic fakes):

```bash
python -m pytest
```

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
        "SKA_DOCS_DIR": "C:\\path\\to\\project\\docs",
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

Open `http://localhost:8000/docs` for the API page, and `docs/graph.svg` for the agent graph. A 4–5 minute recording order is in [docs/demo-script.md](docs/demo-script.md).

## Evaluation

`python eval/run_eval.py --llm ollama --questions eval/questions_docs.jsonl --out eval/report_docs.md` runs 56 labeled questions against the documents in `docs/` (34 answerable, 8 unanswerable, 14 asked for another team's content, including prompt-injection and team-spoofing attempts). The report has retrieval accuracy (Hit@k, MRR), answer accuracy, citation accuracy, refusal accuracy and leakage. Questions about leave policy values also check that the superseded 1.0 numbers never appear.

`eval/questions_key.jsonl` encodes the answer key in `test_questions_all.md` (35 answerable, 4 unanswerable, 5 restricted or attack questions); its report is [eval/report_key.md](eval/report_key.md). `python eval/run_attacks.py` runs the access-control attacks (cross-team search, id guessing and timing, identity claims, prompt injection, missing, wrong and revoked keys) and the `list_sources` checks directly against the service, MCP tools and HTTP endpoints.

[eval/report_docs.md](eval/report_docs.md) is the report for `docs/`; [eval/report.md](eval/report.md) is for the sample documents (`eval/questions.jsonl`, with `SKA_DOCS_DIR=data/sample_docs`).

The committed reports were generated with `--llm extractive`, a deterministic stand-in, because Ollama was not available where it was produced. Its retrieval, refusal and leakage numbers use the real embedding and reranker models and are meaningful; its answer-accuracy numbers only validate the pipeline. Run with `--llm ollama` to get real answer numbers.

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
docs/                  the company documents that are indexed (plus graph.md, demo-script.md, which have no front matter and are skipped)
data/sample_docs/      12 sample documents with a manifest (used by tests)
eval/                  questions, runner, report
scripts/               API key generator, graph exporter
tests/                 pytest suite
```

## Limitations

- Only Markdown/plain-text documents are loaded. PDFs or Word files must be converted first.
- Each team sees its own documents plus `general`; there is no multi-team or role-based sharing.
- The index is rebuilt wholesale by the ingest job; there is no incremental update.
- Relevance thresholds (`SKA_RELEVANCE_HIGH/LOW`) should be re-tuned with a real LLM using the eval report.
- When a public document mentions a topic but defers to a restricted policy (for example the handbook on leave or disciplinary rules), the final "I don't know" depends on the LLM judging that the passage does not answer the question. The stand-in used in the committed reports cannot do that, so run the eval with Ollama before relying on this.
