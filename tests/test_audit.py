import json

import pytest

from ska import audit
from ska.security.auth import AuthError
from tests.conftest import HR_KEY


def read_log(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_every_call_is_logged_with_required_fields(service, settings, hr):
    service.search_knowledge(hr, "annual leave days")
    service.get_document_section(hr, "hr-leave-policy", "annual-leave")
    service.list_sources(hr)
    service.ask(hr, "How many days of annual leave do I get?")

    records = read_log(settings.audit_log)
    assert [r["tool"] for r in records] == [
        "search_knowledge",
        "get_document_section",
        "list_sources",
        "ask",
    ]
    for r in records:
        assert set(r) == {
            "ts",
            "request_id",
            "team",
            "key_id",
            "tool",
            "query",
            "outcome",
            "latency_ms",
        }
        assert r["request_id"]
        assert r["team"] == "hr" and r["key_id"] == "hr-alice"
    assert records[0]["query"] == "annual leave days"
    assert [r["outcome"] for r in records] == ["results", "found", "ok", "answered"]


def test_log_never_contains_content_or_raw_keys(service, settings, keystore, hr):
    service.get_document_section(hr, "hr-leave-policy", "annual-leave")
    service.ask(hr, f"leave policy? my key is {HR_KEY} and ska_" + "A" * 30)
    service.authenticate(HR_KEY, "ask")
    text = settings.audit_log.read_text(encoding="utf-8")
    assert HR_KEY not in text
    assert "A" * 30 not in text
    assert "[REDACTED_KEY]" in text
    assert "24 days" not in text  # document content never logged


def test_failed_authentication_is_logged_as_unknown_team(service, settings):
    with pytest.raises(AuthError):
        service.authenticate("ska_wrong_key_value_000000000000000", "ask")
    (record,) = read_log(settings.audit_log)
    assert record["team"] == "unknown" and record["key_id"] is None
    assert record["outcome"] == audit.UNAUTHORIZED
    assert "wrong_key" not in json.dumps(record)


def test_not_found_outcome_is_logged(service, settings, finance):
    service.get_document_section(finance, "hr-leave-policy", "annual-leave")
    (record,) = read_log(settings.audit_log)
    assert record["outcome"] == "not_found"
    assert record["team"] == "finance"


def test_query_is_truncated():
    assert len(audit.redact("x" * 5000)) == audit.MAX_QUERY_CHARS


def test_sqlite_audit_stores_metadata_only(service, settings, hr):
    import sqlite3

    service.search_knowledge(hr, f"annual leave {HR_KEY}")
    conn = sqlite3.connect(settings.sqlite_path)
    query, team, request_id = conn.execute(
        "SELECT query, team, request_id FROM audit_events"
    ).fetchone()
    conn.close()
    assert team == "hr" and request_id
    assert HR_KEY not in query
    assert "24 days" not in query
    assert "[REDACTED_KEY]" in query
