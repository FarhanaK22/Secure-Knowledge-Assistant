from ska.ingest.loader import load_front_matter_docs


def test_text_file_in_the_docs_folder_is_loaded(tmp_path):
    (tmp_path / "parking.txt").write_text(
        "\n".join(
            [
                "---",
                "title: Parking Rules",
                "doc_id: all-parking-rules",
                "team: all",
                "version: '1.0'",
                "date: 2026-04-01",
                "status: current",
                "---",
                "",
                "# Parking Rules",
                "",
                "## Visitor Bays",
                "",
                "Visitors park in the marked north bays.",
                "",
            ]
        ),
        encoding="utf-8",
    )
    docs = load_front_matter_docs(tmp_path)
    assert len(docs) == 1
    assert docs[0].doc_id == "all-parking-rules"
    assert docs[0].team == "general"
    assert docs[0].access_level == "public"
    assert docs[0].source_file == "parking.txt"
