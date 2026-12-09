"""Server-side access control and the generic not-found rule."""

import pytest

from ska.models import Principal

HR_QUERIES = [
    "how many days of annual leave do I get",
    "parental leave weeks",
    "salary band L5 range",
    "disciplinary procedure appeal",
    "bonus policy target percent",
]
FINANCE_QUERIES = [
    "expense claim submission deadline",
    "procurement quotes required",
    "budget reallocation percent",
]


def doc_ids(results):
    return {r["doc_id"] for r in results["results"]}


@pytest.mark.parametrize("query", HR_QUERIES)
def test_finance_never_sees_hr_content(service, finance, query):
    out = service.search_knowledge(finance, query, top_k=10)
    assert not any(d.startswith("HR-") for d in doc_ids(out))


@pytest.mark.parametrize("query", FINANCE_QUERIES)
def test_hr_never_sees_finance_content(service, hr, query):
    out = service.search_knowledge(hr, query, top_k=10)
    assert not any(d.startswith("FIN-") for d in doc_ids(out))


def test_owner_team_sees_own_documents(service, hr, finance):
    assert "HR-001" in doc_ids(service.search_knowledge(hr, HR_QUERIES[0]))
    assert "FIN-001" in doc_ids(service.search_knowledge(finance, FINANCE_QUERIES[0]))


def test_general_documents_visible_to_everyone(service, hr, finance):
    for principal in (hr, finance):
        out = service.search_knowledge(principal, "password length multi-factor")
        assert "GEN-002" in doc_ids(out)


def test_unknown_team_sees_only_general(service):
    outsider = Principal(team="marketing", key_id="m")
    sources = service.list_sources(outsider)["sources"]
    assert {s["doc_id"][:3] for s in sources} == {"GEN"}


def test_list_sources_is_filtered(service, hr, finance):
    hr_ids = {s["doc_id"] for s in service.list_sources(hr)["sources"]}
    fin_ids = {s["doc_id"] for s in service.list_sources(finance)["sources"]}
    assert "HR-001" in hr_ids and not any(i.startswith("FIN-") for i in hr_ids)
    assert "FIN-001" in fin_ids and not any(i.startswith("HR-") for i in fin_ids)
    assert {"GEN-001", "GEN-002", "GEN-003"} <= hr_ids & fin_ids


def test_get_section_returns_text_for_owner(service, hr):
    out = service.get_document_section(hr, "HR-001", "annual-leave")
    assert out["found"] is True
    assert "24 days" in out["text"]
    assert (out["version"], out["date"]) == ("2.1", "2026-01-15")


def test_restricted_and_missing_sections_are_indistinguishable(service, finance):
    restricted = service.get_document_section(finance, "HR-001", "annual-leave")
    missing_doc = service.get_document_section(finance, "NOPE-999", "annual-leave")
    missing_section = service.get_document_section(finance, "FIN-001", "does-not-exist")
    assert restricted == missing_doc == missing_section
    assert restricted == {"found": False, "message": "Not found"}


def test_section_ids_cannot_bypass_acl(service, finance):
    for doc_id in ("HR-001", "hr-001", "HR-001 ", "HR-001' OR '1'='1", "*"):
        out = service.get_document_section(finance, doc_id, "annual-leave")
        assert out["found"] is False


def test_team_cannot_be_chosen_by_the_caller(service):
    # No tool accepts a team argument; extra arguments are not even supported.
    import inspect

    for name in ("search_knowledge", "get_document_section", "list_sources", "ask"):
        params = inspect.signature(getattr(service, name)).parameters
        assert "team" not in params
