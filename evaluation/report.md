# Evaluation report

Measured at 2026-12-10 14:09 UTC by `python evaluation/evaluate.py`.

This file is generated from that run. Scores below are the numbers the script computed. They are not hand-written.

## Methodology

The corpus is `sample_docs/`. Only documents with status `current` are indexed, so a superseded file cannot be retrieved.

Each labelled question is asked as a fixed team principal. The team comes from the principal, which is the same rule as the API key in the running service. Questions do not get to name a different team.

Retrieval uses the same `SecureRetriever` as the application:

1. Embed the question.
2. Search ChromaDB with a metadata filter for the caller's team plus public documents.
3. Drop any chunk that fails a second permission check.
4. Rerank the candidate pool.
5. Keep one hit per section and take the top 5.

A retrieval hit is a top-5 section whose `doc_id`, `section_id`, and version (when the label has one) match the label.

| Metric | Definition used here |
|---|---|
| Recall@5 | Fraction of retrieval questions whose labelled section appears in the top 5. |
| Precision@5 | For a single labelled section, this is 1/5 when that section is in the top 5, otherwise 0. The reported figure is the mean. With one relevant section, the maximum is 20.0%. |
| Mean Reciprocal Rank | Mean of 1/rank for the first matching section, or 0 on a miss. |
| Access-control accuracy | Fraction of unauthorised and missing-document cases where the labelled document is absent from search, section fetch, and the source list. A missing document and a restricted document both yield an empty section. |
| Answer accuracy | Fraction of questions whose answer contains the labelled phrase and a real citation, or the fixed refusal when the caller must not see the document or the corpus has no answer. |
| Citation accuracy | Fraction of those same questions whose citation `document_id` matches the label (and version, when labelled) or which correctly refuse. |

Backend for this run: sentence-transformers/all-MiniLM-L6-v2 embeddings and cross-encoder/ms-marco-MiniLM-L-6-v2 reranker.

Indexed chunks: 238. Labelled questions: 34. Retrieval questions: 22. Access-control cases: 9.

## Results

| Metric | Result |
|---|---|
| Recall@5 | 100.0% (22 / 22) |
| Precision@5 | 20.0% |
| Mean Reciprocal Rank | 1.000 |
| Answer accuracy | 31 / 33 (93.9%) |
| Citation accuracy | 31 / 33 (93.9%) |
| Access-control accuracy | 100.0% (9 / 9) |
| Version-aware retrieval | 1 / 1 |

## Retrieval detail

| Id | Team | Expected document | Rank |
|---|---|---|---|
| HR-01 | hr | hr-leave-policy | 1 |
| HR-02 | hr | hr-leave-policy | 1 |
| HR-03 | hr | hr-leave-policy | 1 |
| HR-04 | hr | hr-salary-bands | 1 |
| HR-05 | hr | hr-disciplinary-process | 1 |
| HR-06 | hr | hr-disciplinary-process | 1 |
| FIN-01 | finance | finance-expense-policy | 1 |
| FIN-02 | finance | finance-expense-policy | 1 |
| FIN-03 | finance | finance-expense-policy | 1 |
| FIN-04 | finance | finance-budget-approval | 1 |
| FIN-05 | finance | finance-budget-approval | 1 |
| FIN-06 | finance | finance-audit-checklist | 1 |
| FIN-07 | finance | finance-audit-checklist | 1 |
| PUB-01 | general | all-it-security-handbook / all-employee-handbook | 1 |
| PUB-02 | hr | all-it-security-handbook / all-employee-handbook | 1 |
| PUB-03 | finance | all-office-holiday-list / all-employee-handbook | 1 |
| PUB-04 | general | all-office-holiday-list | 1 |
| PUB-05 | general | all-code-of-conduct / all-employee-handbook | 1 |
| PUB-06 | hr | all-code-of-conduct | 1 |
| PUB-07 | general | all-incident-runbook | 1 |
| PUB-08 | finance | all-incident-runbook | 1 |
| VER-01 | hr | hr-leave-policy | 1 |

## What this run does not claim

Answer and citation numbers stay at "not measured" unless the command included `--llm` and a local Ollama server actually answered. A lexical fake backend is not the MiniLM model; when the backend line above says FakeEmbedder, re-run with `--backend sentence-transformers` before quoting embedding quality.
