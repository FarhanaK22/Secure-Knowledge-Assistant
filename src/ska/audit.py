"""Append-only JSONL audit log.

Each line records: time, team, key id, tool, query, outcome and latency.
It never contains raw API keys or document/answer content.
"""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

# Outcomes
ANSWERED = "answered"
REFUSED = "refused"
RESULTS = "results"
NO_RESULTS = "no_results"
FOUND = "found"
NOT_FOUND = "not_found"
OK = "ok"
UNAUTHORIZED = "unauthorized"
ERROR = "error"

MAX_QUERY_CHARS = 500
_KEY_PATTERN = re.compile(r"ska_[A-Za-z0-9_\-]{20,}")


def redact(text: str) -> str:
    """Mask anything shaped like one of our API keys, then truncate."""
    return _KEY_PATTERN.sub("[REDACTED_KEY]", text)[:MAX_QUERY_CHARS]


class AuditLogger:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)

    def log(
        self,
        *,
        team: str,
        key_id: str | None,
        tool: str,
        query: str,
        outcome: str,
        latency_ms: float,
    ) -> None:
        record = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "team": team,
            "key_id": key_id,
            "tool": tool,
            "query": redact(query),
            "outcome": outcome,
            "latency_ms": round(latency_ms, 1),
        }
        line = json.dumps(record, ensure_ascii=False)
        with self._lock, open(self._path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
