"""ChromaDB wrapper.

Every read method REQUIRES ``allowed_teams`` and turns it into a metadata
filter, so no code path can read chunks without stating which teams may be
seen. Callers get the set from ``ska.security.acl.allowed_teams``.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection
from pathlib import Path

import chromadb

from ska.models import Chunk, SourceInfo

DEFAULT_COLLECTION = "ska_chunks"
_CLIENT_SETTINGS = chromadb.Settings(anonymized_telemetry=False)
_BATCH = 256


def _to_metadata(chunk: Chunk) -> dict:
    return {
        "doc_id": chunk.doc_id,
        "doc_title": chunk.doc_title,
        "section_id": chunk.section_id,
        "section_title": chunk.section_title,
        "section_path": chunk.section_path,
        "team": chunk.team,
        "version": chunk.version,
        "date": chunk.date,
        "chunk_index": chunk.chunk_index,
        "access_level": chunk.access_level,
        "source_file": chunk.source_file,
    }


def _to_chunk(chunk_id: str, text: str, meta: dict) -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        doc_id=meta["doc_id"],
        doc_title=meta["doc_title"],
        section_id=meta["section_id"],
        section_title=meta["section_title"],
        section_path=meta["section_path"],
        text=text,
        team=meta["team"],
        version=meta["version"],
        date=meta["date"],
        chunk_index=int(meta.get("chunk_index", 0)),
        access_level=str(meta.get("access_level") or ""),
        source_file=str(meta.get("source_file") or ""),
    )


def _team_filter(allowed_teams: Collection[str]) -> dict:
    return {"team": {"$in": sorted(allowed_teams)}}


class VectorStore:
    def __init__(self, client: chromadb.ClientAPI, collection_name: str = DEFAULT_COLLECTION):
        self._client = client
        self._name = collection_name
        self._collection = client.get_or_create_collection(
            collection_name, metadata={"hnsw:space": "cosine"}
        )

    @classmethod
    def persistent(cls, path: Path) -> "VectorStore":
        path.mkdir(parents=True, exist_ok=True)
        return cls(chromadb.PersistentClient(path=str(path), settings=_CLIENT_SETTINGS))

    @classmethod
    def in_memory(cls) -> "VectorStore":
        # Unique collection name: EphemeralClient instances share state.
        return cls(chromadb.EphemeralClient(settings=_CLIENT_SETTINGS), f"{DEFAULT_COLLECTION}_{uuid.uuid4().hex}")

    # -- writes (ingestion only) -------------------------------------------

    def rebuild(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        """Replace the whole index with ``chunks``."""
        self._client.delete_collection(self._name)
        self._collection = self._client.create_collection(
            self._name, metadata={"hnsw:space": "cosine"}
        )
        for start in range(0, len(chunks), _BATCH):
            batch = slice(start, start + _BATCH)
            self._collection.add(
                ids=[c.chunk_id for c in chunks[batch]],
                documents=[c.text for c in chunks[batch]],
                embeddings=embeddings[batch],
                metadatas=[_to_metadata(c) for c in chunks[batch]],
            )

    def count(self) -> int:
        return self._collection.count()

    # -- reads (always team-filtered) --------------------------------------

    def query(
        self, embedding: list[float], allowed_teams: Collection[str], n: int
    ) -> list[Chunk]:
        if not allowed_teams or n <= 0:
            return []
        total = self._collection.count()
        if total <= 0:
            return []
        # Chroma rejects n_results larger than the collection.
        result = self._collection.query(
            query_embeddings=[embedding],
            n_results=min(n, total),
            where=_team_filter(allowed_teams),
        )
        ids = (result.get("ids") or [[]])[0] or []
        documents = (result.get("documents") or [[]])[0] or []
        metadatas = (result.get("metadatas") or [[]])[0] or []
        return [
            _to_chunk(cid, text, meta)
            for cid, text, meta in zip(ids, documents, metadatas)
            if text is not None and meta is not None
        ]

    def get_section(
        self, allowed_teams: Collection[str], doc_id: str, section_id: str
    ) -> list[Chunk]:
        """All chunks of one section, in order. Empty if missing OR restricted."""
        if not allowed_teams:
            return []
        result = self._collection.get(
            where={
                "$and": [
                    {"doc_id": doc_id},
                    {"section_id": section_id},
                    _team_filter(allowed_teams),
                ]
            }
        )
        chunks = [
            _to_chunk(cid, text, meta)
            for cid, text, meta in zip(
                result["ids"], result["documents"], result["metadatas"]
            )
        ]
        return sorted(chunks, key=lambda c: c.chunk_index)

    def list_documents(self, allowed_teams: Collection[str]) -> list[SourceInfo]:
        if not allowed_teams:
            return []
        result = self._collection.get(
            where=_team_filter(allowed_teams), include=["metadatas"]
        )
        docs: dict[str, SourceInfo] = {}
        seen_sections: set[tuple[str, str]] = set()
        ordered = sorted(
            result["metadatas"], key=lambda m: (m["doc_id"], m["section_id"])
        )
        for meta in ordered:
            info = docs.setdefault(
                meta["doc_id"],
                SourceInfo(
                    doc_id=meta["doc_id"],
                    title=meta["doc_title"],
                    version=meta["version"],
                    date=meta["date"],
                ),
            )
            key = (meta["doc_id"], meta["section_id"])
            if key not in seen_sections:
                seen_sections.add(key)
                info.sections.append(
                    {"section_id": meta["section_id"], "title": meta["section_title"]}
                )
        return list(docs.values())
