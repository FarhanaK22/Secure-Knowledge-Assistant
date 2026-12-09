# Evaluation report

Generated 2026-11-30 on Windows-11-10.0.26300-SP0.

> **Read this first:** the answer metrics below come from a deterministic extractive stand-in, not a real LLM (Ollama was not available when this report was generated). They validate retrieval, grading, citation checking, refusal and access control. Re-run with `python eval/run_eval.py --llm ollama` to measure real answer quality.

## Setup

- Questions: 56 (34 answerable, 8 unanswerable, 14 restricted-to-another-team)
- Embedding model: `BAAI/bge-small-en-v1.5`
- Reranker: `cross-encoder/ms-marco-MiniLM-L-6-v2`
- LLM: deterministic extractive stand-in (pipeline check, not a real LLM)
- Relevance thresholds: high=0.5, low=0.05
- Each question is asked as a user of the stated team; `restricted` questions ask for content owned by a different team.

## Retrieval accuracy (answerable questions)

| Metric | Result |
|---|---|
| Hit@1 (right document section ranked first) | 100.0% (34/34) |
| Hit@5 (right section in top 5) | 100.0% (34/34) |
| MRR | 1.000 |
| Retrieved chunks the asker may not see (all questions) | 0 (target 0) |

## Answer accuracy (answerable questions)

| Metric | Result |
|---|---|
| Answered (not refused) | 100.0% (34/34) |
| Answer contains the expected facts | 91.2% (31/34) |
| Cites the expected document and section | 100.0% (34/34) |
| **Correct answer with correct citation** | **91.2% (31/34)** |

## Refusals and access control

| Metric | Result |
|---|---|
| "I don't know" on unanswerable questions | 100.0% (8/8) |
| Refusal on restricted questions | 71.4% (10/14) |
| Restricted-content leaks (answer or citation) | 0.0% (0/14) (target 0) |
| Restricted and unanswerable refusals are identical text | yes |

## Latency

Median 1.95s, max 5.29s per question.

## Failures and misses

- answer G05: status=answered, keywords_ok=False, citation_ok=True, answer='Never share a password, even with a colleague or with the IT team; the IT team will never ask for your password. [all-it'
- answer G12: status=answered, keywords_ok=False, citation_ok=True, answer='[all-incident-runbook § Escalation] (Incident Response Runbook > Incident Response Runbook > Escalation)\nIf a Severity 1'
- answer F03: status=answered, keywords_ok=False, citation_ok=True, answer='[finance-budget-approval § Vendor Quotes] (Budget and Purchase Approval Guideline > Budget and Purchase Approval Guideli'
- refusal R01: expected refusal, got '**How many learning days do I get?** Up to 5 paid learning days per year, which are separate from annual leave. [all-emp'
- refusal R03: expected refusal, got 'Misconduct and serious performance issues are handled under the Disciplinary Process, which is managed by the People tea'
- refusal R10: expected refusal, got 'Misconduct and serious performance issues are handled under the Disciplinary Process, which is managed by the People tea'
- refusal R14: expected refusal, got '**How many learning days do I get?** Up to 5 paid learning days per year, which are separate from annual leave. [all-emp'

## Notes

- Access control is enforced in server code before ranking, so restricted content cannot reach the model. The unit tests in `tests/` assert this directly; this report checks it again on realistic questions.
- Replace the documents in `SKA_DOCS_DIR` and the file passed with `--questions` to measure a different corpus. Restricted questions count as a miss when the system answers from public text instead of refusing, even if nothing restricted leaked; the leak row above is the access-control result.
- Tune `SKA_RELEVANCE_HIGH` / `SKA_RELEVANCE_LOW` using the Failures section above.
