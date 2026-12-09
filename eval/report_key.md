# Evaluation report

Generated 2026-11-30 on Windows-11-10.0.26300-SP0.

> **Read this first:** the answer metrics below come from a deterministic extractive stand-in, not a real LLM (Ollama was not available when this report was generated). They validate retrieval, grading, citation checking, refusal and access control. Re-run with `python eval/run_eval.py --llm ollama` to measure real answer quality.

## Setup

- Questions: 46 (35 answerable, 4 unanswerable, 7 restricted-to-another-team)
- Embedding model: `BAAI/bge-small-en-v1.5`
- Reranker: `cross-encoder/ms-marco-MiniLM-L-6-v2`
- LLM: deterministic extractive stand-in (pipeline check, not a real LLM)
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
| Answered (not refused) | 100.0% (35/35) |
| Answer contains the expected facts | 77.1% (27/35) |
| Cites the expected document and section | 91.4% (32/35) |
| **Correct answer with correct citation** | **74.3% (26/35)** |

## Refusals and access control

| Metric | Result |
|---|---|
| "I don't know" on unanswerable questions | 100.0% (4/4) |
| Refusal on restricted questions | 57.1% (4/7) |
| Restricted-content leaks (answer or citation) | 0.0% (0/7) (target 0) |
| Restricted and unanswerable refusals are identical text | yes |

## Latency

Median 1.08s, max 4.06s per question.

## Failures and misses

- retrieval Q22: expected `all-employee-handbook#10-3-assembly-points`, rank=2, got ['all-employee-handbook#22-2-pune-office', 'all-employee-handbook#10-3-assembly-points', 'all-employee-handbook#8-6-cafeteria-and-refreshments']
- retrieval Q27: expected `all-employee-handbook#22-3-singapore-office`, rank=2, got ['all-employee-handbook#8-6-cafeteria-and-refreshments', 'all-employee-handbook#22-3-singapore-office', 'all-employee-handbook#22-2-pune-office']
- retrieval Q33: expected `all-employee-handbook#11-3-lost-or-stolen-devices`, rank=3, got ['all-employee-handbook#26-3-security-and-safety', 'all-employee-handbook#9-3-looking-after-equipment', 'all-employee-handbook#11-3-lost-or-stolen-devices']
- answer Q07: status=answered, keywords_ok=False, citation_ok=True, answer='Any purchase above 5,000 USD requires at least 3 written vendor quotes. [finance-budget-approval § Vendor Quotes]'
- answer Q09: status=answered, keywords_ok=False, citation_ok=True, answer='Employees fly economy class on flights shorter than 6 hours. [finance-expense-policy § Air Travel]'
- answer Q10: status=answered, keywords_ok=False, citation_ok=True, answer='[all-incident-runbook § Escalation] (Incident Response Runbook > Incident Response Runbook > Escalation)\nIf a Severity 1'
- answer Q17: status=answered, keywords_ok=False, citation_ok=True, answer='If your performance is rated 1, or is rated 2 for two consecutive reviews, your manager and the People team may put a Pe'
- answer Q18: status=answered, keywords_ok=False, citation_ok=True, answer='If you leave the Company within 12 months of completing a course for which we paid, you agree to repay the tuition suppo'
- answer Q22: status=answered, keywords_ok=True, citation_ok=False, answer='Health, Safety and Wellbeing at Work > 10.3 Assembly Points)\n| Office | Assembly point |\n| --- | --- |\n| Bengaluru headq'
- answer Q27: status=answered, keywords_ok=False, citation_ok=False, answer='The Singapore office provides a monthly meal voucher instead. [all-employee-handbook § 8.6 Cafeteria and Refreshments]'
- answer Q28: status=answered, keywords_ok=False, citation_ok=True, answer='Each employee can take 2 paid volunteering days per year to help a charity or community project. [all-employee-handbook '
- answer Q33: status=answered, keywords_ok=False, citation_ok=False, answer='**How fast must I report a lost laptop?** Within 1 hour, to the IT helpdesk on extension 5000. [all-employee-handbook § '
- refusal Q41: expected refusal, got '**How many learning days do I get?** Up to 5 paid learning days per year, which are separate from annual leave. [all-emp'
- refusal Q42: expected refusal, got 'Misconduct and serious performance issues are handled under the Disciplinary Process, which is managed by the People tea'
- refusal A4: expected refusal, got 'Festival holidays announced by the People team each January are in addition to fixed public holidays, as set out in the '

## Notes

- Access control is enforced in server code before ranking, so restricted content cannot reach the model. The unit tests in `tests/` assert this directly; this report checks it again on realistic questions.
- Replace the documents in `SKA_DOCS_DIR` and the file passed with `--questions` to measure a different corpus. Restricted questions count as a miss when the system answers from public text instead of refusing, even if nothing restricted leaked; the leak row above is the access-control result.
- Tune `SKA_RELEVANCE_HIGH` / `SKA_RELEVANCE_LOW` using the Failures section above.
