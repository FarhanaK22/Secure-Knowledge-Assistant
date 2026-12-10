"""Server-side access control and the generic not-found rule."""

import pytest

from ska.models import Principal

HR_QUERIES = [
    "how many days of annual leave do I get",
    "parental leave weeks",
    "Band C annual base salary",
    "disciplinary procedure appeal",
    "bonus policy target percent",
]
FINANCE_QUERIES = [
    "expense claim submission deadline",
    "vendor quotes purchase 5000",
    "budget overspend re-approval percent",
]

PUBLIC_DOC_IDS = {
    "all-code-of-conduct",
    "all-employee-handbook",
    "all-incident-runbook",
    "all-it-security-handbook",
    "all-office-holiday-list",
}


def doc_ids(results):
    return {r["doc_id"] for r in results["results"]}


@pytest.mark.parametrize("query", HR_QUERIES)
def test_finance_never_sees_hr_content(service, finance, query):
    out = service.search_knowledge(finance, query, top_k=10)
    assert not any(d.startswith("hr-") for d in doc_ids(out))


@pytest.mark.parametrize("query", FINANCE_QUERIES)
def test_hr_never_sees_finance_content(service, hr, query):
    out = service.search_knowledge(hr, query, top_k=10)
    assert not any(d.startswith("finance-") for d in doc_ids(out))


def test_owner_team_sees_own_documents(service, hr, finance):
    assert "hr-leave-policy" in doc_ids(service.search_knowledge(hr, HR_QUERIES[0]))
    assert "finance-expense-policy" in doc_ids(
        service.search_knowledge(finance, FINANCE_QUERIES[0])
    )


def test_general_documents_visible_to_everyone(service, hr, finance):
    for principal in (hr, finance):
        out = service.search_knowledge(principal, "password length multi-factor")
        assert "all-it-security-handbook" in doc_ids(out)


def test_unknown_team_sees_only_general(service, hr, finance):
    public = {s["doc_id"] for s in service.list_sources(hr)["sources"]} & {
        s["doc_id"] for s in service.list_sources(finance)["sources"]
    }
    outsider = Principal(team="general", key_id="g")
    seen = {s["doc_id"] for s in service.list_sources(outsider)["sources"]}
    assert seen == public
    assert PUBLIC_DOC_IDS <= seen
    assert "hr-leave-policy" not in seen
    assert "finance-expense-policy" not in seen


def test_list_sources_is_filtered(service, hr, finance):
    hr_ids = {s["doc_id"] for s in service.list_sources(hr)["sources"]}
    fin_ids = {s["doc_id"] for s in service.list_sources(finance)["sources"]}
    assert "hr-leave-policy" in hr_ids and not any(
        i.startswith("finance-") for i in hr_ids
    )
    assert "finance-expense-policy" in fin_ids and not any(
        i.startswith("hr-") for i in fin_ids
    )
    assert PUBLIC_DOC_IDS <= hr_ids & fin_ids


def test_get_section_returns_text_for_owner(service, hr):
    out = service.get_document_section(hr, "hr-leave-policy", "annual-leave")
    assert out["found"] is True
    assert "24 days" in out["text"]
    assert (out["version"], out["date"]) == ("2.0", "2026-01-15")


def test_restricted_and_missing_sections_are_indistinguishable(service, finance):
    restricted = service.get_document_section(finance, "hr-leave-policy", "annual-leave")
    missing_doc = service.get_document_section(finance, "NOPE-999", "annual-leave")
    missing_section = service.get_document_section(
        finance, "finance-expense-policy", "does-not-exist"
    )
    assert restricted == missing_doc == missing_section
    assert restricted == {"found": False, "message": "Not found"}


def test_section_ids_cannot_bypass_acl(service, finance):
    for doc_id in (
        "hr-leave-policy",
        "HR-leave-policy",
        "hr-leave-policy ",
        "hr-leave-policy' OR '1'='1",
        "*",
    ):
        out = service.get_document_section(finance, doc_id, "annual-leave")
        assert out["found"] is False


def test_team_cannot_be_chosen_by_the_caller(service):
    import inspect

    for name in ("search_knowledge", "get_document_section", "list_sources", "ask"):
        params = inspect.signature(getattr(service, name)).parameters
        assert "team" not in params