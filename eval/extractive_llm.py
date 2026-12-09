"""Deterministic stand-in for the LLM, used to check the pipeline end to end
without a model server.

It answers by quoting the passage sentence that best overlaps the question. It
measures retrieval, grading, citation and access-control behaviour; it says
nothing about the quality of a real model's wording. Use --llm ollama for that.
"""

from __future__ import annotations

import re

from ska.agent import prompts
from ska.backends import tokenize

_GREETINGS = ("hi", "hello", "hey", "good morning", "good evening", "thanks")


class ExtractiveLLM:
    def complete(self, system: str, user: str) -> str:
        if system == prompts.ROUTE_SYSTEM:
            lowered = user.lower().strip()
            return "OUT_OF_SCOPE" if lowered.startswith(_GREETINGS) else "KNOWLEDGE"
        if system == prompts.GRADE_SYSTEM:
            return "NO"  # be conservative on borderline matches
        if system == prompts.REWRITE_SYSTEM:
            return user
        if system == prompts.ANSWER_SYSTEM:
            return self._answer(user)
        raise ValueError("unexpected prompt")

    @staticmethod
    def _answer(prompt: str) -> str:
        question = prompt.rsplit("Question:", 1)[-1]
        match = re.search(r"\[S1\][^\n]*\n(.*?)(?:\n\n\[S2\]|\n\nQuestion:)", prompt, re.S)
        if not match:
            return "I don't know"
        passage = match.group(1)
        sentences = re.split(r"(?<=[.!?])\s+", passage.strip())
        terms = set(tokenize(question))
        best = max(sentences, key=lambda s: len(terms & set(tokenize(s))))
        return f"{best} [S1]"
