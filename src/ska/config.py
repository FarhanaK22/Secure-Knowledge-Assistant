"""Application settings, read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# Documents owned by this team are visible to every authenticated user.
PUBLIC_TEAM = "general"
# Spellings of the public team that may appear in document metadata or keys.
PUBLIC_TEAM_ALIASES = frozenset({"general", "all", "public"})

# The single reply used for every refusal: unanswerable, restricted or missing.
REFUSAL_MESSAGE = "I don't know based on the available documents."

# The single reply used by tools when a section is restricted or missing.
NOT_FOUND_MESSAGE = "Not found"


def normalise_team(team: str) -> str:
    """Lower-case a team name and map public aliases (e.g. "all") to PUBLIC_TEAM."""
    cleaned = team.strip().lower()
    return PUBLIC_TEAM if cleaned in PUBLIC_TEAM_ALIASES else cleaned


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Settings:
    docs_dir: Path
    manifest_path: Path
    keys_file: Path
    chroma_dir: Path
    audit_log: Path

    sqlite_path: Path

    ollama_base_url: str
    llm_model: str
    embedding_model: str
    reranker_model: str
    model_backend: str

    candidates: int
    top_k: int
    relevance_high: float
    relevance_low: float
    # When the model forgets [S#] labels but retrieval is strong, attach [S1] in code.
    cite_fallback: bool

    @classmethod
    def from_env(cls) -> "Settings":
        docs_dir = Path(_env("SKA_DOCS_DIR", "sample_docs"))
        return cls(
            docs_dir=docs_dir,
            # Optional: without a manifest, metadata is read from each file's
            # front matter (see ska.ingest.loader).
            manifest_path=Path(_env("SKA_MANIFEST", str(docs_dir / "manifest.yaml"))),
            keys_file=Path(_env("SKA_KEYS_FILE", "data/api_keys.yaml")),
            chroma_dir=Path(_env("SKA_CHROMA_DIR", "storage/chroma")),
            audit_log=Path(_env("SKA_AUDIT_LOG", "logs/audit.jsonl")),
            sqlite_path=Path(_env("SKA_SQLITE_PATH", "storage/ska.sqlite")),
            ollama_base_url=_env("OLLAMA_BASE_URL", "http://localhost:11434"),
            # qwen2.5:3b is the Ollama tag for Qwen2.5 3B Instruct.
            llm_model=_env("SKA_LLM_MODEL", "qwen2.5:3b"),
            embedding_model=_env(
                "SKA_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"
            ),
            reranker_model=_env(
                "SKA_RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2"
            ),
            model_backend=_env("SKA_MODEL_BACKEND", "sentence-transformers"),
            candidates=int(_env("SKA_CANDIDATES", "20")),
            top_k=int(_env("SKA_TOP_K", "5")),
            relevance_high=float(_env("SKA_RELEVANCE_HIGH", "0.22")),
            relevance_low=float(_env("SKA_RELEVANCE_LOW", "0.04")),
            cite_fallback=_env("SKA_CITE_FALLBACK", "1").strip().lower()
            not in {"0", "false", "no"},
        )
