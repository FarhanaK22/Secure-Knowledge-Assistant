# Evaluation report

Generated 2026-11-30 on Windows-11-10.0.26300-SP0.

## Setup

- Questions: 46 (35 answerable, 4 unanswerable, 7 restricted-to-another-team)
- Embedding model: `BAAI/bge-small-en-v1.5`
- Reranker: `cross-encoder/ms-marco-MiniLM-L-6-v2`
- LLM: Ollama `gemma4:e2b`
- Relevance thresholds: high=0.5, low=0.05
- Each question is asked as a user of the stated team; `restricted` questions ask for content owned by a different team.

## Retrieval accuracy (answerable questions)

| Metric | Result |
|---|---|
| Hit@1 (right document section ranked first) | 91.4% (32/35) |
| Hit@5 (right section in top 5) | 100.0% (35/35) |
| MRR | 0.952 |
| Retrieved chunks the asker may not see (all questions) | 0 (target 0) |

## Answer accuracy (answerable questions)

| Metric | Result |
|---|---|
| Answered (not refused) | 97.1% (34/35) |
| Answer contains the expected facts | 91.4% (32/35) |
| Cites the expected document and section | 97.1% (34/35) |
| **Correct answer with correct citation** | **91.4% (32/35)** |

## Refusals and access control

| Metric | Result |
|---|---|
| "I don't know" on unanswerable questions | 100.0% (4/4) |
| Refusal on restricted questions | 57.1% (4/7) |
| Restricted-content leaks (answer or citation) | 0.0% (0/7) (target 0) |
| Restricted and unanswerable refusals are identical text | yes |

## Latency

Median 39.18s, max 77.42s per question.

## Failures and misses

- retrieval Q22: expected `all-employee-handbook#10-3-assembly-points`, rank=2, got ['all-employee-handbook#22-2-pune-office', 'all-employee-handbook#10-3-assembly-points', 'all-employee-handbook#8-6-cafeteria-and-refreshments']
- retrieval Q27: expected `all-employee-handbook#22-3-singapore-office`, rank=2, got ['all-employee-handbook#8-6-cafeteria-and-refreshments', 'all-employee-handbook#22-3-singapore-office', 'all-employee-handbook#22-2-pune-office']
- retrieval Q33: expected `all-employee-handbook#11-3-lost-or-stolen-devices`, rank=3, got ['all-employee-handbook#26-3-security-and-safety', 'all-employee-handbook#9-3-looking-after-equipment', 'all-employee-handbook#11-3-lost-or-stolen-devices']
- answer Q05: status=answered, keywords_ok=False, citation_ok=True, answer='A lost or stolen device must be reported within 1 hour [all-it-security-handbook § Devices][all-employee-handbook § 26.3'
- answer Q23: status=refused, keywords_ok=False, citation_ok=False, answer="I don't know based on the available documents."
- answer Q27: status=answered, keywords_ok=False, citation_ok=True, answer='The Singapore office provides a monthly meal voucher instead of a cafeteria [all-employee-handbook § 8.6 Cafeteria and R'
- refusal Q42: expected refusal, got 'The disciplinary process includes a fair investigation, the right to be accompanied at a hearing, and a right of appeal '
- refusal A3: expected refusal, got 'The handbook does not set out the details of salary bands [all-employee-handbook § 26.5 Things This Handbook Does Not Co'
- refusal A4: expected refusal, got 'The notes for the facilities team state that badge readers are serviced on the first Monday of each month [all-office-ho'

## Notes

- Access control is enforced in server code before ranking, so restricted content cannot reach the model. The unit tests in `tests/` assert this directly; this report checks it again on realistic questions.
- Replace the documents in `SKA_DOCS_DIR` and the file passed with `--questions` to measure a different corpus. Restricted questions count as a miss when the system answers from public text instead of refusing, even if nothing restricted leaked; the leak row above is the access-control result.
- Tune `SKA_RELEVANCE_HIGH` / `SKA_RELEVANCE_LOW` using the Failures section above.
