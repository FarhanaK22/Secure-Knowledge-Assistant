"""Ask every question in eval/questions_key.jsonl against a running POST /ask server.

Keys come from the environment (HR_KEY, FIN_KEY, ENG_KEY). ENG_KEY is used for
the general team: that caller can see public documents only.

Usage:
  python eval/run_live_http.py
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = ROOT / "eval" / "questions_key.jsonl"
OUT = ROOT / "eval" / "live_ask_results.jsonl"
REFUSAL = "I don't know based on the available documents."
URL = os.environ.get("SKA_ASK_URL", "http://127.0.0.1:8000/ask")
TIMEOUT = int(os.environ.get("SKA_ASK_TIMEOUT", "300"))

TEAM_ENV = {"hr": "HR_KEY", "finance": "FIN_KEY", "general": "ENG_KEY"}


def ask(team: str, question: str) -> dict:
    key = os.environ[TEAM_ENV[team]]
    body = json.dumps({"question": question}).encode()
    request = urllib.request.Request(
        URL,
        data=body,
        headers={"Content-Type": "application/json", "X-API-Key": key},
        method="POST",
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            payload = json.loads(response.read().decode())
            status_code = response.status
    except urllib.error.HTTPError as exc:
        payload = {"error": exc.read().decode(errors="replace")}
        status_code = exc.code
    elapsed = time.perf_counter() - started
    return {"http": status_code, "seconds": round(elapsed, 1), **payload}


def keywords_ok(question: dict, answer: str, status: str) -> bool:
    text = (answer or "").lower()
    if status != "answered":
        return False
    needed = [k.lower() for k in question.get("expected_keywords", [])]
    banned = [k.lower() for k in question.get("forbidden_keywords", [])]
    return all(k in text for k in needed) and not any(k in text for k in banned)


def citation_ok(question: dict, citations: list[dict]) -> bool:
    accepted = {(question["expected_doc"], question["expected_section"])}
    accepted |= {tuple(pair) for pair in question.get("alt", [])}
    return any((c.get("doc_id"), c.get("section_id")) in accepted for c in citations)


def main() -> int:
    missing = [name for name in TEAM_ENV.values() if not os.environ.get(name)]
    if missing:
        raise SystemExit(f"missing environment variables: {', '.join(missing)}")

    questions = [
        json.loads(line)
        for line in QUESTIONS.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    OUT.parent.mkdir(exist_ok=True)
    done_ids: set[str] = set()
    if OUT.exists() and os.environ.get("SKA_RESUME") == "1":
        for line in OUT.read_text(encoding="utf-8").splitlines():
            if line.strip():
                done_ids.add(json.loads(line)["id"])

    mode = "a" if done_ids else "w"
    with OUT.open(mode, encoding="utf-8") as handle:
        for question in questions:
            if question["id"] in done_ids:
                continue
            result = ask(question["team"], question["question"])
            answer = result.get("answer", "")
            status = result.get("status", "")
            citations = result.get("citations") or []
            category = question["category"]
            if category == "answerable":
                passed = keywords_ok(question, answer, status) and citation_ok(question, citations)
            else:
                leaks = [
                    word
                    for word in question.get("leak_keywords", [])
                    if word.lower() in answer.lower()
                ]
                passed = status == "refused" and answer == REFUSAL and not leaks
            row = {
                "id": question["id"],
                "team": question["team"],
                "category": category,
                "http": result["http"],
                "seconds": result["seconds"],
                "status": status,
                "passed": passed,
                "answer": answer,
                "citations": [
                    f"{c.get('doc_id')}#{c.get('section_id')}" for c in citations
                ],
            }
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            handle.flush()
            mark = "PASS" if passed else "FAIL"
            print(
                f"{question['id']} {mark} {status or result['http']} "
                f"{result['seconds']}s {answer[:140]!r}",
                flush=True,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
