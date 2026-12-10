"""Plain data types shared across the package."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class DocumentMeta:
    doc_id: str
    title: str
    team: str
    version: str
    date: str
    path: str  # absolute path of the source file
    access_level: str = "restricted"  # derived from team; never taken from the caller
    source_file: str = ""


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    doc_title: str
    section_id: str
    section_title: str
    section_path: str
    text: str
    team: str
    version: str
    date: str
    chunk_index: int = 0
    access_level: str = "restricted"
    source_file: str = ""

    def embedding_text(self) -> str:
        """Text that is embedded: section context improves recall."""
        return f"{self.doc_title} > {self.section_path}\n{self.text}"


@dataclass(frozen=True)
class RetrievedChunk:
    chunk: Chunk
    score: float  # reranker score normalised to 0..1


@dataclass(frozen=True)
class Principal:
    """An authenticated caller. The team always comes from the API key."""

    team: str
    key_id: str


@dataclass
class SourceInfo:
    doc_id: str
    title: str
    version: str
    date: str
    sections: list[dict] = field(default_factory=list)
