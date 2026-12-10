"""Append-only JSONL audit log.

Each line records: time, team, key id, tool, query, outcome and latency.
It never contains raw API keys or document/answer content.
"""

from __future__ import annotations

import json
import re
import threading
import uuid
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
    def __init__(self, path: Path, sqlite_path: Path | None = None) -> None:
        self._path = path
        self._sqlite_path = sqlite_path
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
        request_id: str | None = None,
    ) -> str:
        record = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "request_id": request_id or str(uuid.uuid4()),
            "team": team,
            "key_id": key_id,
            "tool": tool,
            "query": redact(query),
            "outcome": outcome,
            "latency_ms": round(latency_ms, 1),
        }
        line = json.dumps(record, ensure_ascii=False)
        with self._lock:
            with open(self._path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
            if self._sqlite_path is not None:
                self._write_sqlite(record)
        return record["request_id"]

    def _write_sqlite(self, record: dict) -> None:
        from ska.database.connection import connect

        conn = connect(self._sqlite_path)
        try:
            conn.execute(
                """
                INSERT INTO audit_events
                    (ts, request_id, team, key_id, tool, query, outcome, latency_ms)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record["ts"],
                    record["request_id"],
                    record["team"],
                    record["key_id"],
                    record["tool"],
                    record["query"],
                    record["outcome"],
                    record["latency_ms"],
                ),
            )
            conn.commit()
        finally:
            conn.close()
