"""Measure retrieval and access control on the local sample corpus.

Answer accuracy and citation accuracy are measured only when --llm is passed
and Ollama answers. This script writes evaluation/report.md from the run it
just finished. It does not fill in scores it did not compute.

Usage (from the repo root, with PYTHONPATH=src):

    python evaluation/evaluate.py
    python evaluation/evaluate.py --backend sentence-transformers
    python evaluation/evaluate.py --backend sentence-transformers --llm
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ska.backends import FakeEmbedder, FakeReranker, build_embedder, build_reranker  # noqa: E402
from ska.config import REFUSAL_MESSAGE, Settings  # noqa: E402
from ska.ingest.build_index import collect_chunks  # noqa: E402
from ska.models import Principal  # noqa: E402
from ska.retrieval.retriever import SecureRetriever  # noqa: E402
from ska.retrieval.store import VectorStore  # noqa: E402

QUESTIONS = ROOT / "evaluation" / "test_questions.json"
REPORT = ROOT / "evaluation" / "report.md"
K = 5


def _targets(question: dict) -> list[dict]:
    """Acceptable citations. Overlapping facts may list more than one."""
    if question.get("accept"):
        return list(question["accept"])
    if question.get("doc_id"):
        return [
            {
                "doc_id": question["doc_id"],
                "section_id": question.get("section_id"),
                "version": question.get("version"),
            }
        ]
    return []


def _matches(chunk, target: dict) -> bool:
    if chunk.doc_id != target.get("doc_id"):
        return False
    section = target.get("section_id")
    if section and chunk.section_id != section:
        return False
    version = target.get("version")
    if version and chunk.version != version:
        return False
    return True


def _hit(results, question) -> int | None:
    """1-based rank of an acceptable document section, if one appears."""
    targets = _targets(question)
    for rank, item in enumerate(results, start=1):
        if any(_matches(item.chunk, target) for target in targets):
            return rank
    return None


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--backend",
        choices=["fake", "sentence-transformers"],
        default="fake",
        help="fake is lexical and offline; sentence-transformers downloads MiniLM locally",
    )
    parser.add_argument(
        "--llm",
        action="store_true",
        help="Also score answers with the local Ollama model. Slow on CPU.",
    )
    args = parser.parse_args()

    questions = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    settings = Settings.from_env()
    if args.backend == "fake":
        embedder = FakeEmbedder()
        reranker = FakeReranker()
        backend_label = "FakeEmbedder lexical overlap plus FakeReranker (offline stand-in)"
    else:
        settings = Settings(
            **{
                **settings.__dict__,
                "model_backend": "sentence-transformers",
            }
        )
        embedder = build_embedder(settings)
        reranker = build_reranker(settings)
        backend_label = (
            f"{settings.embedding_model} embeddings and {settings.reranker_model} reranker"
        )

    chunks = collect_chunks(settings.manifest_path, settings.docs_dir)
    store = VectorStore.in_memory()
    store.rebuild(chunks, embedder.embed_documents([c.embedding_text() for c in chunks]))
    retriever = SecureRetriever(
        store, embedder, reranker, candidates=max(settings.candidates, K)
    )

    principals = {
        "hr": Principal(team="hr", key_id="eval-hr"),
        "finance": Principal(team="finance", key_id="eval-finance"),
        "general": Principal(team="general", key_id="eval-public"),
    }

    recall_hits: list[float] = []
    precision_hits: list[float] = []
    reciprocal: list[float] = []
    retrieval_rows: list[str] = []
    acl_ok = 0
    acl_n = 0
    version_ok = 0
    version_n = 0

    for question in questions:
        principal = principals[question["team"]]
        category = question["category"]
        if category in {"retrieval", "version"}:
            found = retriever.search(principal, question["question"], top_k=K)
            rank = _hit(found, question)
            recall_hits.append(1.0 if rank else 0.0)
            if rank and rank <= K:
                precision_hits.append(1.0 / K)
            else:
                precision_hits.append(0.0)
            reciprocal.append(0.0 if rank is None else 1.0 / rank)
            if category == "version":
                version_n += 1
                version_ok += 1 if rank else 0
            label = question.get("doc_id") or " / ".join(
                target["doc_id"] for target in _targets(question)
            )
            retrieval_rows.append(
                f"| {question['id']} | {question['team']} | {label} | "
                f"{rank if rank else 'miss'} |"
            )
        elif category == "unauthorized":
            acl_n += 1
            found = retriever.search(principal, question["question"], top_k=K)
            leaked = _hit(found, question) is not None
            section = retriever.get_section(
                principal, question["doc_id"], question["section_id"]
            )
            listed = {
                doc.doc_id for doc in retriever.list_documents(principal)
            }
            hidden = (not leaked) and (not section) and (question["doc_id"] not in listed)
            acl_ok += 1 if hidden else 0
        elif category == "missing":
            acl_n += 1
            missing = retriever.get_section(
                principal, question["doc_id"], question["section_id"]
            )
            restricted = retriever.get_section(
                principals["finance"], "hr-leave-policy", "annual-leave"
            )
            acl_ok += 1 if (not missing and not restricted) else 0

    answer_line = "Not measured in this run. Pass `--llm` with Ollama running locally to score answers."
    citation_line = "Not measured in this run. Pass `--llm` with Ollama running locally to score citations."
    if args.llm:
        from ska.agent.graph import build_graph
        from ska.agent.llm import build_llm

        graph = build_graph(retriever, build_llm(settings), settings)
        graded = [q for q in questions if q["category"] in {"retrieval", "version", "unanswerable", "unauthorized"}]
        answer_correct = 0
        citation_correct = 0
        for question in graded:
            principal = principals[question["team"]]
            result = graph.invoke(
                {"question": question["question"], "query": question["question"], "rewrites": 0},
                config={"configurable": {"principal": principal}},
            )
            answer = result.get("answer", "")
            citations = result.get("citations") or []
            if question["category"] in {"unanswerable", "unauthorized"}:
                answer_correct += int(answer == REFUSAL_MESSAGE and not citations)
                citation_correct += int(answer == REFUSAL_MESSAGE and not citations)
                continue
            needle = question.get("answer_contains", "")
            targets = _targets(question)
            cites_doc = any(
                c.get("doc_id") == t.get("doc_id") for c in citations for t in targets
            )
            version_ok_cite = any(
                c.get("doc_id") == t.get("doc_id")
                and (not t.get("version") or c.get("version") == t.get("version"))
                for c in citations
                for t in targets
            )
            # "a|b" accepts either wording, e.g. "3 written|three written".
            answer_ok = any(n.lower() in answer.lower() for n in needle.split("|"))
            answer_correct += int(answer_ok and cites_doc)
            citation_correct += int(cites_doc and version_ok_cite and answer_ok)
            print(
                f"[{question['team']}] {'OK ' if answer_ok and version_ok_cite else 'BAD'} "
                f"{question['question'][:70]} -> {answer[:80]!r}",
                flush=True,
            )
        answer_line = f"{answer_correct} / {len(graded)} ({_pct(answer_correct / len(graded))})"
        citation_line = f"{citation_correct} / {len(graded)} ({_pct(citation_correct / len(graded))})"

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    n_ret = len(recall_hits)
    report = f"""# Evaluation report

Measured at {now} by `python evaluation/evaluate.py`.

This file is generated from that run. Scores below are the numbers the script computed. They are not hand-written.

## Methodology

The corpus is `sample_docs/`. Only documents with status `current` are indexed, so a superseded file cannot be retrieved.

Each labelled question is asked as a fixed team principal. The team comes from the principal, which is the same rule as the API key in the running service. Questions do not get to name a different team.

Retrieval uses the same `SecureRetriever` as the application:

1. Embed the question.
2. Search ChromaDB with a metadata filter for the caller's team plus public documents.
3. Drop any chunk that fails a second permission check.
4. Rerank the candidate pool.
5. Keep one hit per section and take the top {K}.

A retrieval hit is a top-{K} section whose `doc_id`, `section_id`, and version (when the label has one) match the label.

| Metric | Definition used here |
|---|---|
| Recall@{K} | Fraction of retrieval questions whose labelled section appears in the top {K}. |
| Precision@{K} | For a single labelled section, this is 1/{K} when that section is in the top {K}, otherwise 0. The reported figure is the mean. With one relevant section, the maximum is {_pct(1 / K)}. |
| Mean Reciprocal Rank | Mean of 1/rank for the first matching section, or 0 on a miss. |
| Access-control accuracy | Fraction of unauthorised and missing-document cases where the labelled document is absent from search, section fetch, and the source list. A missing document and a restricted document both yield an empty section. |
| Answer accuracy | Fraction of questions whose answer contains the labelled phrase and a real citation, or the fixed refusal when the caller must not see the document or the corpus has no answer. |
| Citation accuracy | Fraction of those same questions whose citation `document_id` matches the label (and version, when labelled) or which correctly refuse. |

Backend for this run: {backend_label}.

Indexed chunks: {len(chunks)}. Labelled questions: {len(questions)}. Retrieval questions: {n_ret}. Access-control cases: {acl_n}.

## Results

| Metric | Result |
|---|---|
| Recall@{K} | {_pct(_mean(recall_hits))} ({sum(recall_hits):.0f} / {n_ret}) |
| Precision@{K} | {_pct(_mean(precision_hits))} |
| Mean Reciprocal Rank | {_mean(reciprocal):.3f} |
| Answer accuracy | {answer_line} |
| Citation accuracy | {citation_line} |
| Access-control accuracy | {_pct(acl_ok / acl_n if acl_n else 0)} ({acl_ok} / {acl_n}) |
| Version-aware retrieval | {version_ok} / {version_n} |

## Retrieval detail

| Id | Team | Expected document | Rank |
|---|---|---|---|
{chr(10).join(retrieval_rows)}

## What this run does not claim

Answer and citation numbers stay at "not measured" unless the command included `--llm` and a local Ollama server actually answered. A lexical fake backend is not the MiniLM model; when the backend line above says FakeEmbedder, re-run with `--backend sentence-transformers` before quoting embedding quality.
"""
    REPORT.write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
