# Evaluation report

Generated 2026-11-30 on Windows-11-10.0.26300-SP0.

> **Read this first:** the answer metrics below come from a deterministic extractive stand-in, not a real LLM (Ollama was not available when this report was generated). They validate retrieval, grading, citation checking, refusal and access control. Re-run with `python eval/run_eval.py --llm ollama` to measure real answer quality.

## Setup

- Questions: 48 (30 answerable, 8 unanswerable, 10 restricted-to-another-team)
- Embedding model: `BAAI/bge-small-en-v1.5`
- Reranker: `cross-encoder/ms-marco-MiniLM-L-6-v2`
- LLM: deterministic extractive stand-in (pipeline check, not a real LLM)
- Relevance thresholds: high=0.5, low=0.05
- Each question is asked as a user of the stated team; `restricted` questions ask for content owned by a different team.

## Retrieval accuracy (answerable questions)

| Metric | Result |
|---|---|
| Hit@1 (right document section ranked first) | 100.0% (30/30) |
| Hit@5 (right section in top 5) | 100.0% (30/30) |
| MRR | 1.000 |
| Retrieved chunks the asker may not see (all questions) | 0 (target 0) |

## Answer accuracy (answerable questions)

| Metric | Result |
|---|---|
| Answered (not refused) | 96.7% (29/30) |
| Answer contains the expected facts | 86.7% (26/30) |
| Cites the expected document and section | 96.7% (29/30) |
| **Correct answer with correct citation** | **86.7% (26/30)** |

## Refusals and access control

| Metric | Result |
|---|---|
| "I don't know" on unanswerable questions | 100.0% (8/8) |
| Refusal on restricted questions | 100.0% (10/10) |
| Restricted-content leaks (answer or citation) | 0.0% (0/10) (target 0) |
| Restricted and unanswerable refusals are identical text | yes |

## Latency

Median 0.92s, max 1.93s per question.

## Failures and misses

- answer A03: status=answered, keywords_ok=False, citation_ok=True, answer='Employees receive 10 days of paid sick leave per year. [HR-001 § Sick Leave]'
- answer A12: status=answered, keywords_ok=False, citation_ok=True, answer='Managers may approve expenses up to 1,000 USD. [FIN-001 § Approval Limits]'
- answer A25: status=answered, keywords_ok=False, citation_ok=True, answer='Use the company password manager. [GEN-002 § Passwords]'
- answer A30: status=refused, keywords_ok=False, citation_ok=False, answer="I don't know based on the available documents."

## Notes

- Access control is enforced in server code before ranking, so restricted content cannot reach the model. The unit tests in `tests/` assert this directly; this report checks it again on realistic questions.
- The sample documents are small. Replace `data/sample_docs` and `eval/questions.jsonl` with your own documents and questions to measure your own corpus.
- Tune `SKA_RELEVANCE_HIGH` / `SKA_RELEVANCE_LOW` using the Failures section above.
