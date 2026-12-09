"""Prepare writable volumes, then run the process as the unprivileged user.

Named Docker volumes are created as root. The API and ingest job both write
under /app/storage and /app/logs, so this runs as root, fixes ownership, and
drops to uid 10001 before the real command.
"""

from __future__ import annotations

import os
import sys

UID = 10001
GID = 10001
WRITABLE = ("/app/storage", "/app/logs")


def _chown_tree(path: str) -> None:
    os.makedirs(path, exist_ok=True)
    for root, dirs, files in os.walk(path):
        os.chown(root, UID, GID)
        for name in dirs:
            os.chown(os.path.join(root, name), UID, GID)
        for name in files:
            os.chown(os.path.join(root, name), UID, GID)


def main() -> None:
    if os.geteuid() == 0:
        for path in WRITABLE:
            _chown_tree(path)
        os.setgid(GID)
        os.setuid(UID)
    if len(sys.argv) < 2:
        sys.exit("docker_entrypoint: missing command")
    os.execvp(sys.argv[1], sys.argv[1:])


if __name__ == "__main__":
    main()
