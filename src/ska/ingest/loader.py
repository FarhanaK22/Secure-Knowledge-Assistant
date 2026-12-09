"""Find documents and their metadata.

Two sources of metadata are supported:

* ``manifest.yaml`` next to the documents (if the file exists), or
* YAML front matter at the top of every Markdown file::

      ---
      title: Leave Policy
      doc_id: hr-leave-policy
      team: hr            # "all" (or "general") = visible to everyone
      date: 2026-01-15
      version: 2.0
      status: current     # anything else, e.g. "superseded by 2.0", is not indexed
      ---

Files without front matter are skipped. Only documents whose status is
"current" (or missing) are indexed, so an outdated version can never be cited.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

import yaml

from ska.config import normalise_team
from ska.models import DocumentMeta

log = logging.getLogger("ska.ingest")

REQUIRED_FIELDS = ("file", "doc_id", "title", "team", "version", "date")
FRONT_MATTER_FIELDS = ("doc_id", "title", "team", "version", "date")
_FRONT_MATTER_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)


class ManifestError(ValueError):
    """Raised when the manifest or a document's front matter is malformed."""


def split_front_matter(text: str) -> tuple[dict[str, str], str]:
    """Return ``(metadata, body)``. Values stay strings, so version ``1.10`` is
    not turned into ``1.1`` and dates are not reformatted."""
    match = _FRONT_MATTER_RE.match(text.lstrip("\ufeff"))
    if not match:
        return {}, text
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split(":", 1)
        meta[key.strip().lower()] = value.strip().strip("'\"")
    return meta, text[match.end():]


def is_current(status: str | None) -> bool:
    return not status or status.strip().lower().startswith("current")


def _inside(root: Path, path: Path) -> bool:
    return root in path.parents


def load_manifest(manifest_path: Path, docs_dir: Path) -> list[DocumentMeta]:
    """Return validated document metadata from ``manifest.yaml``.

    Every file must live inside ``docs_dir`` (no path traversal) and every
    ``doc_id`` must be unique.
    """
    with open(manifest_path, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}

    entries = raw.get("documents")
    if not isinstance(entries, list) or not entries:
        raise ManifestError("manifest must contain a non-empty 'documents' list")

    root = docs_dir.resolve()
    seen: set[str] = set()
    docs: list[DocumentMeta] = []
    for entry in entries:
        missing = [f for f in REQUIRED_FIELDS if not entry.get(f)]
        if missing:
            raise ManifestError(f"manifest entry {entry!r} is missing {missing}")

        doc_id = str(entry["doc_id"])
        if doc_id in seen:
            raise ManifestError(f"duplicate doc_id {doc_id!r}")
        seen.add(doc_id)

        path = (root / str(entry["file"])).resolve()
        if not _inside(root, path):
            raise ManifestError(f"{entry['file']!r} is outside the docs directory")
        if not path.is_file():
            raise ManifestError(f"{entry['file']!r} does not exist")

        docs.append(
            DocumentMeta(
                doc_id=doc_id,
                title=str(entry["title"]),
                team=normalise_team(str(entry["team"])),
                version=str(entry["version"]),
                date=str(entry["date"]),
                path=str(path),
            )
        )
    return docs


def load_front_matter_docs(docs_dir: Path) -> list[DocumentMeta]:
    """Scan ``docs_dir`` for Markdown files that carry front matter."""
    root = docs_dir.resolve()
    seen: dict[str, str] = {}
    docs: list[DocumentMeta] = []
    for path in sorted(root.rglob("*.md")):
        if not _inside(root, path.resolve()):
            continue  # e.g. a symlink pointing outside the docs directory
        meta, _ = split_front_matter(path.read_text(encoding="utf-8"))
        rel = path.relative_to(root).as_posix()
        if not meta:
            log.info("skipped %s: no front matter", rel)
            continue
        if not is_current(meta.get("status")):
            log.info("skipped %s: status %r (only current documents are indexed)", rel, meta["status"])
            continue
        missing = [f for f in FRONT_MATTER_FIELDS if not meta.get(f)]
        if missing:
            raise ManifestError(f"{rel}: front matter is missing {missing}")
        doc_id = meta["doc_id"]
        if doc_id in seen:
            raise ManifestError(
                f"duplicate doc_id {doc_id!r} in {seen[doc_id]} and {rel}; "
                "mark the older version with a non-current status"
            )
        seen[doc_id] = rel
        docs.append(
            DocumentMeta(
                doc_id=doc_id,
                title=meta["title"],
                team=normalise_team(meta["team"]),
                version=meta["version"],
                date=meta["date"],
                path=str(path.resolve()),
            )
        )
    if not docs:
        raise ManifestError(f"no documents with front matter found in {docs_dir}")
    return docs


def load_documents(manifest_path: Path, docs_dir: Path) -> list[DocumentMeta]:
    """Use the manifest if it exists, otherwise read front matter."""
    if manifest_path.is_file():
        return load_manifest(manifest_path, docs_dir)
    return load_front_matter_docs(docs_dir)
