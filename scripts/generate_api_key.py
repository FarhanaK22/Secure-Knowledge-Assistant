"""Create an API key for a team and store only its SHA-256 hash.

Usage: python scripts/generate_api_key.py <key_id> <team> [--file data/api_keys.yaml]

The raw key is printed once to stdout. Store it in a secret manager; it cannot
be recovered from the key file.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ska.security.auth import generate_key, hash_key  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key_id", help="label used in audit logs, e.g. hr-alice")
    parser.add_argument("team", help="hr | finance | engineering | general")
    parser.add_argument("--file", default="data/api_keys.yaml")
    args = parser.parse_args()

    path = Path(args.file)
    data = {"keys": []}
    if path.exists():
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or data
        data.setdefault("keys", [])
    if any(k["key_id"] == args.key_id for k in data["keys"]):
        print(f"key_id {args.key_id!r} already exists", file=sys.stderr)
        return 1

    raw_key = generate_key()
    data["keys"].append(
        {"key_id": args.key_id, "team": args.team.lower(), "sha256": hash_key(raw_key)}
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    print(f"Stored hash for {args.key_id!r} ({args.team}) in {path}")
    print(f"API key (shown once): {raw_key}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
