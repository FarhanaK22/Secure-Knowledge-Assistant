# Demo script (4-5 minutes)

Record the screen yourself. Keep two terminals and Claude Desktop ready. Replace `$HR_KEY`, `$FIN_KEY` with your generated keys (do not show them on screen; set them as environment variables beforehand).

| Time | What to show | Say |
|---|---|---|
| 0:00 | `README.md` architecture diagram and `docs/graph.svg` | The problem, and the three layers: retrieval, MCP/API, LangGraph agent. |
| 0:40 | `docker compose up --build` already running; `curl localhost:8000/health` | One command starts Ollama, indexing and the API. |
| 1:00 | HR key: ask "How many days of annual leave do full-time employees get?" | Answer cites `[hr-leave-policy § Annual Leave]`, version 2.0 (24 days, not the old 20). |
| 1:40 | Finance key, same question | Same refusal as an unanswerable question. The HR policy is not named. |
| 2:10 | Finance key: "What is the salary range for band C?" and "What is the capital of France?" | "I don't know" for restricted content and for questions the documents do not cover. |
| 2:30 | Wrong key and no key | `401`. The team never comes from the question. |
| 2:45 | Claude Desktop with HR key: "List my sources", then "search for sick leave and show the full section" | `list_sources`, `search_knowledge`, `get_document_section`. |
| 3:30 | Claude Desktop with finance key (or `get_document_section` for `hr-leave-policy` / `annual-leave`) | `{"found": false, "message": "Not found"}`, identical to a missing document. |
| 3:50 | `docker compose exec api cat /app/logs/audit.jsonl` | Time, team, key id, tool, query, outcome. No raw keys, no content. |
| 4:20 | `eval/report.md` and `python -m pytest` | Retrieval and answer accuracy, 0 leaks, tests green. |
| 4:45 | Wrap up | Server-side enforcement, generic not-found, full audit trail. |

Tips:

- Run each question once beforehand so the model is warm.
- Show the audit log after the wrong-key attempt to demonstrate `unauthorized` entries.
- If Claude Desktop is not available, call the MCP endpoint with any MCP client against `http://localhost:8000/mcp` using the `X-API-Key` header.
