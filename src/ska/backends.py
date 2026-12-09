"""Embedding and reranking backends.

Real models (sentence-transformers) run locally. Deterministic "fake"
backends exist so tests and CI run without downloading any model.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

from ska.config import Settings

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    "a an and are as at be by can do does for from how i in is it my of on or "
    "our the to was we what when where which who why with you your".split()
)


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS]


class Embedder(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class Reranker(Protocol):
    def score(self, query: str, texts: list[str]) -> list[float]:
        """Return relevance scores normalised to 0..1, one per text."""
        ...


# --------------------------------------------------------------------------
# Real backends
# --------------------------------------------------------------------------


class SentenceTransformerEmbedder:
    # BGE models recommend this prefix for short search queries.
    _QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name)
        self._use_prefix = "bge" in model_name.lower()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors = self._model.encode(texts, normalize_embeddings=True)
        return vectors.tolist()

    def embed_query(self, text: str) -> list[float]:
        prefix = self._QUERY_PREFIX if self._use_prefix else ""
        vector = self._model.encode(prefix + text, normalize_embeddings=True)
        return vector.tolist()


class CrossEncoderReranker:
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import CrossEncoder

        self._model = CrossEncoder(model_name)

    def score(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        logits = self._model.predict([(query, t) for t in texts])
        return [1.0 / (1.0 + math.exp(-float(x))) for x in logits]


# --------------------------------------------------------------------------
# Deterministic fakes (tests / CI only)
# --------------------------------------------------------------------------


class FakeEmbedder:
    """Hashed bag-of-words vectors: similar wording gives similar vectors."""

    def __init__(self, dim: int = 256) -> None:
        self._dim = dim

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self._dim
        for token in tokenize(text):
            digest = hashlib.sha256(token.encode()).digest()
            vec[int.from_bytes(digest[:4], "big") % self._dim] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


class FakeReranker:
    """Fraction of query terms that appear in the passage."""

    def score(self, query: str, texts: list[str]) -> list[float]:
        terms = set(tokenize(query))
        if not terms:
            return [0.0 for _ in texts]
        return [len(terms & set(tokenize(t))) / len(terms) for t in texts]


def build_embedder(settings: Settings) -> Embedder:
    if settings.model_backend == "fake":
        return FakeEmbedder()
    return SentenceTransformerEmbedder(settings.embedding_model)


def build_reranker(settings: Settings) -> Reranker:
    if settings.model_backend == "fake":
        return FakeReranker()
    return CrossEncoderReranker(settings.reranker_model)
