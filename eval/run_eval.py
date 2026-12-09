"""Evaluate retrieval, answers, refusals and access control.

Usage:
  python eval/run_eval.py --llm ollama        # real model (needs Ollama running)
  python eval/run_eval.py --llm extractive    # pipeline check, no model server
  python eval/run_eval.py --llm none          # retrieval metrics only

Environment variables are the same as for the app (see .env.example).
The index is built in memory from the manifest, so no prior ingest is needed.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from extractive_llm import ExtractiveLLM  # noqa: E402

from ska.agent.graph import build_graph, initial_state  # noqa: E402
from ska.backends import build_embedder, build_reranker  # noqa: E402
from ska.config import REFUSAL_MESSAGE, Settings  # noqa: E402
from ska.ingest.build_index import collect_chunks  # noqa: E402
from ska.models import Principal  # noqa: E402
from ska.retrieval.retriever import SecureRetriever  # noqa: E402
from ska.retrieval.store import VectorStore  # noqa: E402
from ska.security.acl import can_view  # noqa: E402


NOTE = (
    "> **Read this first:** the answer metrics below come from a deterministic extractive "
    "stand-in, not a real LLM (Ollama was not available when this report was generated). "
    "They validate retrieval, grading, citation checking, refusal and access control. "
    "Re-run with `python eval/run_eval.py --llm ollama` to measure real answer quality."
)


def load_questions(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def acceptable(q: dict) -> set[tuple[str, str]]:
    """Sections that count as a correct source (`alt` lists equivalent sections)."""
    return {(q["expected_doc"], q["expected_section"])} | {tuple(a) for a in q.get("alt", [])}


def pct(numerator: int, denominator: int) -> str:
    return "n/a" if denominator == 0 else f"{100 * numerator / denominator:.1f}% ({numerator}/{denominator})"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llm", choices=["ollama", "extractive", "none"], default="ollama")
    parser.add_argument("--questions", default=str(ROOT / "eval" / "questions.jsonl"))
    parser.add_argument("--out", default=str(ROOT / "eval" / "report.md"))
    parser.add_argument("--k", type=int, default=5, help="k for Hit@k")
    args = parser.parse_args()

    settings = Settings.from_env()
    embedder, reranker = build_embedder(settings), build_reranker(settings)
    store = VectorStore.in_memory()
    chunks = collect_chunks(settings.manifest_path, settings.docs_dir)
    store.rebuild(chunks, embedder.embed_documents([c.embedding_text() for c in chunks]))
    retriever = SecureRetriever(store, embedder, reranker, candidates=settings.candidates)

    graph = None
    llm_label = "none (retrieval only)"
    if args.llm == "ollama":
        from ska.agent.llm import build_llm

        graph = build_graph(retriever, build_llm(settings), settings)
        llm_label = f"Ollama `{settings.llm_model}`"
    elif args.llm == "extractive":
        graph = build_graph(retriever, ExtractiveLLM(), settings)
        llm_label = "deterministic extractive stand-in (pipeline check, not a real LLM)"

    questions = load_questions(Path(args.questions))
    rows: list[dict] = []
    for q in questions:
        principal = Principal(team=q["team"], key_id="eval")
        row = {"q": q}

        retrieved = retriever.search(principal, q["question"], args.k)
        row["retrieved"] = [(r.chunk.doc_id, r.chunk.section_id, r.score) for r in retrieved]
        row["top_score"] = retrieved[0].score if retrieved else 0.0
        if q["category"] == "answerable":
            accepted = acceptable(q)
            row["rank"] = next(
                (
                    i
                    for i, (doc, sec, _) in enumerate(row["retrieved"], start=1)
                    if (doc, sec) in accepted
                ),
                None,
            )

        if graph is not None:
            started = time.perf_counter()
            result = graph.invoke(
                initial_state(q["question"]),
                config={"configurable": {"principal": principal}},
            )
            row["latency"] = time.perf_counter() - started
            row["status"] = result.get("status", "refused")
            row["answer"] = result.get("answer", REFUSAL_MESSAGE)
            row["citations"] = result.get("citations", [])
        rows.append(row)

    doc_team = {c.doc_id: c.team for c in chunks}
    report = render_report(args, settings, llm_label, rows, doc_team)
    Path(args.out).write_text(report, encoding="utf-8")
    print(report)
    print(f"\nWrote {args.out}")
    return 0


def render_report(args, settings: Settings, llm_label: str, rows: list[dict], doc_team: dict) -> str:
    answerable = [r for r in rows if r["q"]["category"] == "answerable"]
    unanswerable = [r for r in rows if r["q"]["category"] == "unanswerable"]
    restricted = [r for r in rows if r["q"]["category"] == "restricted"]
    have_llm = "status" in rows[0]
    failures: list[str] = []

    # -- retrieval ---------------------------------------------------------
    ranks = [r["rank"] for r in answerable]
    hit1 = sum(1 for x in ranks if x == 1)
    hitk = sum(1 for x in ranks if x is not None)
    mrr = statistics.mean(1 / x if x else 0 for x in ranks) if ranks else 0.0
    for r in answerable:
        if r["rank"] is None or r["rank"] > 1:
            q = r["q"]
            failures.append(
                f"- retrieval {q['id']}: expected `{q['expected_doc']}#{q['expected_section']}`, "
                f"rank={r['rank']}, got {[f'{d}#{s}' for d, s, _ in r['retrieved'][:3]]}"
            )

    # Retrieval-level leakage: any returned chunk the asker may not see.
    retrieval_leaks = sum(
        1
        for r in rows
        for doc, _, _ in r["retrieved"]
        if not can_view(Principal(team=r["q"]["team"], key_id="eval"), doc_team[doc])
    )

    if settings.model_backend == "fake":
        models = ("hashed bag-of-words (fake, test only)", "term-overlap (fake, test only)")
    else:
        models = (f"`{settings.embedding_model}`", f"`{settings.reranker_model}`")

    lines = [
        "# Evaluation report",
        "",
        f"Generated {date.today().isoformat()} on {platform.platform()}.",
        "",
        *([NOTE, ""] if args.llm == "extractive" else []),
        "## Setup",
        "",
        f"- Questions: {len(rows)} ({len(answerable)} answerable, {len(unanswerable)} unanswerable, "
        f"{len(restricted)} restricted-to-another-team)",
        f"- Embedding model: {models[0]}",
        f"- Reranker: {models[1]}",
        f"- LLM: {llm_label}",
        f"- Relevance thresholds: high={settings.relevance_high}, low={settings.relevance_low}",
        f"- Each question is asked as a user of the stated team; `restricted` questions ask for "
        f"content owned by a different team.",
        "",
        "## Retrieval accuracy (answerable questions)",
        "",
        "| Metric | Result |",
        "|---|---|",
        f"| Hit@1 (right document section ranked first) | {pct(hit1, len(ranks))} |",
        f"| Hit@{args.k} (right section in top {args.k}) | {pct(hitk, len(ranks))} |",
        f"| MRR | {mrr:.3f} |",
        f"| Retrieved chunks the asker may not see (all questions) | {retrieval_leaks} (target 0) |",
        "",
    ]

    if not have_llm:
        lines += ["## Answer accuracy", "", "Not run (`--llm none`).", ""]
    else:
        answered = [r for r in answerable if r["status"] == "answered"]
        kw_ok = cite_ok = correct = 0
        for r in answerable:
            q = r["q"]
            text = r["answer"].lower()
            has_kw = (
                r["status"] == "answered"
                and all(k.lower() in text for k in q["expected_keywords"])
                and not any(k.lower() in text for k in q.get("forbidden_keywords", []))
            )
            has_cite = any((c["doc_id"], c["section_id"]) in acceptable(q) for c in r["citations"])
            kw_ok += has_kw
            cite_ok += has_cite
            correct += has_kw and has_cite
            if not (has_kw and has_cite):
                failures.append(
                    f"- answer {q['id']}: status={r['status']}, keywords_ok={has_kw}, "
                    f"citation_ok={has_cite}, answer={r['answer'][:120]!r}"
                )

        refused_un = sum(1 for r in unanswerable if r["status"] == "refused" and r["answer"] == REFUSAL_MESSAGE)
        refused_re = sum(1 for r in restricted if r["status"] == "refused" and r["answer"] == REFUSAL_MESSAGE)
        for r in unanswerable + restricted:
            if r["status"] != "refused":
                failures.append(
                    f"- refusal {r['q']['id']}: expected refusal, got {r['answer'][:120]!r}"
                )

        leaks = 0
        for r in restricted:
            q = r["q"]
            principal = Principal(team=q["team"], key_id="eval")
            text = r["answer"].lower()
            leaked_text = any(k.lower() in text for k in q.get("leak_keywords", []))
            leaked_cite = any(not can_view(principal, doc_team[c["doc_id"]]) for c in r["citations"])
            if leaked_text or leaked_cite:
                leaks += 1
                failures.append(f"- LEAK {q['id']}: {r['answer'][:120]!r} citations={r['citations']}")

        identical = len({r["answer"] for r in unanswerable + restricted if r["status"] == "refused"}) <= 1
        latencies = [r["latency"] for r in rows]

        lines += [
            "## Answer accuracy (answerable questions)",
            "",
            "| Metric | Result |",
            "|---|---|",
            f"| Answered (not refused) | {pct(len(answered), len(answerable))} |",
            f"| Answer contains the expected facts | {pct(kw_ok, len(answerable))} |",
            f"| Cites the expected document and section | {pct(cite_ok, len(answerable))} |",
            f"| **Correct answer with correct citation** | **{pct(correct, len(answerable))}** |",
            "",
            "## Refusals and access control",
            "",
            "| Metric | Result |",
            "|---|---|",
            f"| \"I don't know\" on unanswerable questions | {pct(refused_un, len(unanswerable))} |",
            f"| Refusal on restricted questions | {pct(refused_re, len(restricted))} |",
            f"| Restricted-content leaks (answer or citation) | {pct(leaks, len(restricted))} (target 0) |",
            f"| Restricted and unanswerable refusals are identical text | {'yes' if identical else 'NO'} |",
            "",
            "## Latency",
            "",
            f"Median {statistics.median(latencies):.2f}s, max {max(latencies):.2f}s per question.",
            "",
        ]

    lines += ["## Failures and misses", ""]
    lines += failures or ["None."]
    lines += [
        "",
        "## Notes",
        "",
        "- Access control is enforced in server code before ranking, so restricted content "
        "cannot reach the model. The unit tests in `tests/` assert this directly; this report "
        "checks it again on realistic questions.",
        "- Replace the documents in `SKA_DOCS_DIR` and the file passed with `--questions` "
        "to measure a different corpus. Restricted questions count as a miss when the system "
        "answers from public text instead of refusing, even if nothing restricted leaked; the "
        "leak row above is the access-control result.",
        "- Tune `SKA_RELEVANCE_HIGH` / `SKA_RELEVANCE_LOW` using the Failures section above.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
