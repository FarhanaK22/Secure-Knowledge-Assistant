"""Build (or rebuild) the vector index from the document manifest.

Usage: python -m ska.ingest.build_index
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from ska.backends import Embedder, build_embedder
from ska.config import Settings
from ska.ingest.chunker import chunk_document
from ska.ingest.loader import load_documents, read_document_text, split_front_matter
from ska.ingest.sanitize import strip_injections
from ska.models import Chunk
from ska.retrieval.store import VectorStore

log = logging.getLogger("ska.ingest")


def collect_chunks(manifest_path: Path, docs_dir: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    for doc in load_documents(manifest_path, docs_dir):
        _, body = split_front_matter(read_document_text(Path(doc.path)))
        body, removed = strip_injections(body)
        for paragraph in removed:
            log.warning(
                "%s: removed text addressed to AI assistants before indexing: %.80r",
                doc.doc_id,
                paragraph,
            )
        doc_chunks = chunk_document(doc, body)
        log.info("%s (%s): %d chunks", doc.doc_id, doc.team, len(doc_chunks))
        chunks.extend(doc_chunks)
    return chunks


def build_index(settings: Settings, store: VectorStore, embedder: Embedder) -> int:
    chunks = collect_chunks(settings.manifest_path, settings.docs_dir)
    if not chunks:
        raise RuntimeError("no chunks produced; check the documents and manifest")
    embeddings = embedder.embed_documents([c.embedding_text() for c in chunks])
    store.rebuild(chunks, embeddings)
    return len(chunks)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = Settings.from_env()
    store = VectorStore.persistent(settings.chroma_dir)
    count = build_index(settings, store, build_embedder(settings))
    log.info("Indexed %d chunks into %s", count, settings.chroma_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
