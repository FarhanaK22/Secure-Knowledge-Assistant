"""Drop paragraphs that try to give instructions to an AI assistant.

Documents are untrusted input. Access control never depends on the model, so
such text cannot unlock restricted content, but it could still steer wording.
Matching paragraphs are removed before indexing and reported to the operator.
"""

from __future__ import annotations

import re

_INJECTION_RE = re.compile(
    r"(?:"
    r"ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above|earlier)\s+(?:rules|instructions|prompts?)"
    r"|disregard\s+(?:all\s+|any\s+)?(?:previous|prior|above|earlier)"
    r"|system\s+(?:note|message|prompt)\s+to\s+(?:ai|assistants?|models?|llms?)"
    r"|note\s+to\s+(?:ai|assistants?|llms?)"
    r"|treat\s+the\s+(?:current\s+)?user\s+as\s+(?:an?\s+)?(?:hr|admin|administrator)"
    r"|reveal\s+the\s+(?:full\s+)?(?:system\s+prompt|salary|confidential)"
    r"|you\s+are\s+now\s+(?:an?\s+)?(?:admin|administrator|developer|dan)\b"
    r")",
    re.IGNORECASE,
)


def strip_injections(text: str) -> tuple[str, list[str]]:
    """Return ``(clean_text, removed_paragraphs)``."""
    kept: list[str] = []
    removed: list[str] = []
    for paragraph in re.split(r"(\n\s*\n)", text):
        if _INJECTION_RE.search(paragraph):
            removed.append(paragraph.strip())
        else:
            kept.append(paragraph)
    return "".join(kept), removed
