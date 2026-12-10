"""API-key authentication.

The key file stores only SHA-256 hashes of keys, never the keys themselves.
A key maps to a team, and that mapping is the ONLY source of a caller's team.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from pathlib import Path

import yaml

from ska.config import normalise_team
from ska.models import Principal

KEY_PREFIX = "ska_"


class AuthError(Exception):
    """Raised for a missing or invalid API key."""


def hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def generate_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(32)


@dataclass(frozen=True)
class _KeyRecord:
    key_id: str
    team: str
    sha256: str


class KeyStore:
    def __init__(self, records: list[_KeyRecord]) -> None:
        self._records = records

    @classmethod
    def from_file(cls, path: Path) -> "KeyStore":
        with open(path, encoding="utf-8") as fh:
            raw = yaml.safe_load(fh) or {}
        records = [
            _KeyRecord(
                key_id=str(item["key_id"]),
                team=normalise_team(str(item["team"])),
                sha256=str(item["sha256"]).strip().lower(),
            )
            for item in raw.get("keys") or []
        ]
        return cls(records)

    @classmethod
    def open_sqlite(cls, path: Path, *, seed_demo: bool = True) -> "KeyStore":
        """Load the key registry from SQLite, seeding local demo keys if empty."""
        from ska.database.connection import connect
        from ska.security.demo_keys import DEMO_KEYS

        conn = connect(path)
        try:
            count = conn.execute("SELECT COUNT(*) AS n FROM api_keys").fetchone()["n"]
            if count == 0 and seed_demo:
                conn.executemany(
                    "INSERT INTO api_keys (key_id, team, sha256) VALUES (?, ?, ?)",
                    [
                        (key_id, normalise_team(team), hash_key(raw))
                        for key_id, team, raw in DEMO_KEYS
                    ],
                )
                conn.commit()
            rows = conn.execute(
                "SELECT key_id, team, sha256 FROM api_keys ORDER BY key_id"
            ).fetchall()
        finally:
            conn.close()
        return cls(
            [
                _KeyRecord(
                    key_id=str(row["key_id"]),
                    team=normalise_team(str(row["team"])),
                    sha256=str(row["sha256"]).strip().lower(),
                )
                for row in rows
            ]
        )

    @classmethod
    def from_hashes(cls, entries: list[tuple[str, str, str]]) -> "KeyStore":
        """Build from ``(key_id, team, sha256)`` tuples (used by tests)."""
        return cls([_KeyRecord(k, normalise_team(t), h) for k, t, h in entries])

    def authenticate(self, raw_key: str | None) -> Principal:
        """Return the principal for ``raw_key`` or raise ``AuthError``."""
        if not raw_key:
            raise AuthError("missing API key")
        digest = hash_key(raw_key)
        match: _KeyRecord | None = None
        for record in self._records:  # no early exit: constant work per call
            stored = record.sha256
            # compare_digest requires equal lengths; a bad hash file must not 500.
            if len(stored) == len(digest) and hmac.compare_digest(stored, digest):
                match = record
            else:
                hmac.compare_digest(digest, digest)
        if match is None:
            raise AuthError("invalid API key")
        return Principal(team=match.team, key_id=match.key_id)


def extract_key(headers) -> str | None:
    """Read the key from ``X-API-Key`` or ``Authorization: Bearer``."""
    key = headers.get("x-api-key")
    if key:
        return key.strip()
    auth = headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None
