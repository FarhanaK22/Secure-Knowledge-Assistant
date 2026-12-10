# Evaluation report

The measured report is [evaluation/report.md](../evaluation/report.md). It was produced on the twelve-file flat `sample_docs/` corpus with `all-MiniLM-L6-v2` and `ms-marco-MiniLM-L-6-v2`.

| Metric | Result |
|---|---|
| Recall@5 | 100% (22/22) |
| Access-control accuracy | 100% (9/9) |
| Answer accuracy | 84.8% (28/33) |
| Citation accuracy | 84.8% (28/33) |

Regenerate from the repo root:

```bash
python evaluation/evaluate.py --backend sentence-transformers
python evaluation/evaluate.py --backend sentence-transformers --llm
```

For Docker with Ollama, see the command in [README.md](../README.md#evaluation).