import pytest

from ska.ingest.chunker import chunk_document, slugify
from ska.ingest.loader import ManifestError, load_manifest
from ska.models import DocumentMeta

DOC = DocumentMeta(
    doc_id="X-1", title="Test Doc", team="hr", version="2.0", date="2026-01-01", path="x"
)


def test_splits_by_heading_and_keeps_metadata():
    md = "# Test Doc\n\nintro\n\n## One\n\nalpha\n\n## Two\n\nbeta\n"
    chunks = chunk_document(DOC, md)
    assert [c.section_title for c in chunks] == ["Test Doc", "One", "Two"]
    assert [c.section_id for c in chunks] == ["test-doc", "one", "two"]
    for c in chunks:
        assert (c.team, c.version, c.date, c.doc_id) == ("hr", "2.0", "2026-01-01", "X-1")
        assert c.chunk_id.startswith("X-1#")


def test_nested_headings_build_a_path():
    md = "# Doc\n\n## A\n\n### A1\n\ntext\n"
    chunk = chunk_document(DOC, md)[0]
    assert chunk.section_path == "Doc > A > A1"


def test_duplicate_headings_get_unique_ids():
    md = "## Notes\n\none\n\n## Notes\n\ntwo\n"
    ids = [c.section_id for c in chunk_document(DOC, md)]
    assert ids == ["notes", "notes-2"]


def test_long_section_is_split_but_keeps_section_id():
    para = "word " * 150  # 750 chars
    md = f"## Big\n\n{para}\n\n{para}\n\n{para}\n"
    chunks = chunk_document(DOC, md)
    assert len(chunks) > 1
    assert {c.section_id for c in chunks} == {"big"}
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    assert len({c.chunk_id for c in chunks}) == len(chunks)


def test_hash_inside_code_fence_is_not_a_heading():
    md = "## Real\n\n```\n# not a heading\n```\n"
    assert [c.section_title for c in chunk_document(DOC, md)] == ["Real"]


def test_slugify():
    assert slugify("Annual Leave (2026)!") == "annual-leave-2026"
    assert slugify("???") == "section"


def test_manifest_rejects_path_traversal(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (tmp_path / "secret.md").write_text("x")
    manifest = docs / "manifest.yaml"
    manifest.write_text(
        "documents:\n  - {file: ../secret.md, doc_id: A, title: T, team: hr, version: '1', date: 2026-01-01}\n"
    )
    with pytest.raises(ManifestError):
        load_manifest(manifest, docs)


def test_manifest_rejects_duplicate_ids(tmp_path):
    (tmp_path / "a.md").write_text("# a")
    manifest = tmp_path / "manifest.yaml"
    entry = "{file: a.md, doc_id: A, title: T, team: hr, version: '1', date: 2026-01-01}"
    manifest.write_text(f"documents:\n  - {entry}\n  - {entry}\n")
    with pytest.raises(ManifestError):
        load_manifest(manifest, tmp_path)


def test_production_corpus_loads_from_front_matter():
    from pathlib import Path

    from ska.ingest.loader import load_front_matter_docs

    root = Path(__file__).resolve().parents[1] / "sample_docs"
    docs = load_front_matter_docs(root)
    assert len(docs) == 11
    assert {d.team for d in docs} == {"general", "hr", "finance"}
