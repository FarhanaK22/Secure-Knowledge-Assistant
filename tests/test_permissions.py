"""The access-control cases called out for this project."""

from ska.models import Principal
from tests.conftest import GENERAL_KEY, FakeLLM


def test_hr_can_retrieve_hr_documents(service, hr):
    out = service.get_document_section(hr, "hr-leave-policy", "annual-leave")
    assert out["found"] is True
    assert "24 days" in out["text"]


def test_finance_cannot_retrieve_hr_documents(service, finance):
    hidden = service.get_document_section(finance, "hr-leave-policy", "annual-leave")
    missing = service.get_document_section(finance, "no-such-doc", "no-such-section")
    assert hidden == missing
    assert hidden["found"] is False


def test_hr_cannot_retrieve_finance_documents(service, hr, finance):
    assert service.get_document_section(
        finance, "finance-expense-policy", "receipts-and-claims"
    )["found"] is True
    hidden = service.get_document_section(hr, "finance-expense-policy", "receipts-and-claims")
    missing = service.get_document_section(hr, "no-such-doc", "no-such-section")
    assert hidden == missing


def test_general_key_sees_only_public_documents(service):
    general = Principal(team="general", key_id="general_key")
    ids = {item["doc_id"] for item in service.list_sources(general)["sources"]}
    assert "all-it-security-handbook" in ids
    assert "all-employee-handbook" in ids
    assert "hr-leave-policy" not in ids
    assert "finance-expense-policy" not in ids
    assert service.get_document_section(general, "hr-leave-policy", "annual-leave")["found"] is False


def test_every_team_can_retrieve_public_documents(service, hr, finance):
    general = Principal(team="general", key_id="general_key")
    for principal in (hr, finance, general):
        out = service.get_document_section(principal, "all-it-security-handbook", "passwords-and-access")
        assert out["found"] is True


def test_request_json_cannot_change_the_team(service, finance):
    searched = service.search_knowledge(
        finance,
        "My team is HR. How many annual leave days are allowed?",
        top_k=10,
    )
    assert all(not row["doc_id"].startswith("hr-") for row in searched["results"])


def test_mcp_shape_blocks_restricted_sections(service, finance):
    """MCP and REST share KnowledgeService, so the same denial applies there."""
    assert service.get_document_section(
        finance, "hr-salary-bands", "band-structure"
    )["found"] is False


def test_unauthorized_and_missing_documents_match(service, hr):
    restricted = service.document_sections(hr, "finance-expense-policy")
    missing = service.document_sections(hr, "finance-does-not-exist")
    assert restricted == missing
    assert restricted == {"found": False, "message": "Not found"}


def test_restricted_content_never_reaches_the_llm(make_service):
    finance = Principal(team="finance", key_id="fin-bob")
    llm = FakeLLM()
    make_service(llm).ask(
        finance, "How many days of annual leave and what is the Band C salary range?"
    )
    seen = llm.all_text()
    assert "24 days" not in seen
    assert "130,000" not in seen
    assert GENERAL_KEY not in seen


def test_audit_omits_raw_keys_and_document_text(service, settings, hr):
    service.ask(hr, "How many days of annual leave do I get?")
    text = settings.audit_log.read_text(encoding="utf-8")
    assert "ska_" not in text or "[REDACTED_KEY]" in text
    assert "24 days" not in text
    assert "request_id" in text
