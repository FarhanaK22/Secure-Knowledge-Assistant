"""Split a Markdown/text document into sections and chunks."""

from __future__ import annotations

import re

from ska.models import Chunk, DocumentMeta

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
MAX_CHUNK_CHARS = 1200


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "section"


def _split_long(text: str, limit: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split on paragraph boundaries so each piece stays under ``limit``."""
    pieces: list[str] = []
    current = ""
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        while len(para) > limit:  # a single oversized paragraph
            pieces.append(para[:limit])
            para = para[limit:]
        if current and len(current) + len(para) + 2 > limit:
            pieces.append(current)
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        pieces.append(current)
    return pieces


def _sections(markdown: str, default_title: str) -> list[tuple[str, str, str]]:
    """Return ``(title, path, body)`` for every heading-delimited section."""
    sections: list[tuple[str, str, str]] = []
    stack: list[tuple[int, str]] = []  # (level, title)
    title, path, body = default_title, default_title, []

    def flush() -> None:
        text = "\n".join(body).strip()
        if text:
            sections.append((title, path, text))

    in_fence = False
    for line in markdown.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        match = None if in_fence else HEADING_RE.match(line)
        if match:
            flush()
            level, heading = len(match.group(1)), match.group(2)
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, heading))
            title = heading
            path = " > ".join(t for _, t in stack)
            body = []
        else:
            body.append(line)
    flush()
    return sections


def chunk_document(doc: DocumentMeta, markdown: str) -> list[Chunk]:
    """Chunk one document; every chunk inherits team/version/date metadata."""
    chunks: list[Chunk] = []
    used_ids: dict[str, int] = {}
    for title, path, body in _sections(markdown, default_title=doc.title):
        base = slugify(title)
        count = used_ids.get(base, 0)
        used_ids[base] = count + 1
        section_id = base if count == 0 else f"{base}-{count + 1}"

        for index, piece in enumerate(_split_long(body)):
            suffix = "" if index == 0 else f"~{index}"
            chunks.append(
                Chunk(
                    chunk_id=f"{doc.doc_id}#{section_id}{suffix}",
                    doc_id=doc.doc_id,
                    doc_title=doc.title,
                    section_id=section_id,
                    section_title=title,
                    section_path=path,
                    text=piece,
                    team=doc.team,
                    version=doc.version,
                    date=doc.date,
                    chunk_index=index,
                    access_level=doc.access_level,
                    source_file=doc.source_file,
                )
            )
    return chunks
