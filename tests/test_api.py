import pytest
from fastapi.testclient import TestClient

from ska.api import create_app
from ska.config import REFUSAL_MESSAGE
from tests.conftest import FIN_KEY, GENERAL_KEY, HR_KEY, FakeLLM

LEAVE_Q = {
    "question": "How many unused annual leave days can be carried over until 31 March?"
}


@pytest.fixture()
def client(service):
    return TestClient(create_app(service))


@pytest.fixture()
def strict_client(make_service):
    # A grader that rejects weak matches, like a real model would.
    return TestClient(create_app(make_service(FakeLLM(grade="NO"))))


def test_mcp_endpoint_is_mounted_and_authenticated(service):
    with TestClient(create_app(service)) as client:  # runs the lifespan
        assert client.post("/mcp", json={}).status_code == 401
        assert client.post("/ask", json=LEAVE_Q, headers={"X-API-Key": HR_KEY}).status_code == 200
        assert client.get("/nonexistent").status_code == 401  # nothing leaks without a key


def test_health_needs_no_key(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_ui_is_served_without_a_key(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Secure Knowledge Assistant" in response.text


def test_sources_and_sections_follow_the_api_key(client):
    hr = client.get("/sources", headers={"X-API-Key": HR_KEY})
    finance = client.get("/sources", headers={"X-API-Key": FIN_KEY})
    assert hr.status_code == finance.status_code == 200
    hr_ids = {item["doc_id"] for item in hr.json()["sources"]}
    finance_ids = {item["doc_id"] for item in finance.json()["sources"]}
    assert "hr-leave-policy" in hr_ids
    assert "hr-leave-policy" not in finance_ids

    hidden = client.get(
        "/documents/hr-leave-policy/sections", headers={"X-API-Key": FIN_KEY}
    )
    missing = client.get(
        "/documents/no-such-document/sections", headers={"X-API-Key": FIN_KEY}
    )
    assert hidden.json() == missing.json()
    assert hidden.json()["found"] is False

    visible = client.get(
        "/documents/hr-leave-policy/sections", headers={"X-API-Key": HR_KEY}
    )
    assert visible.json()["found"] is True
    assert any(section["section_id"] == "annual-leave" for section in visible.json()["sections"])


@pytest.mark.parametrize(
    "headers", [{}, {"X-API-Key": "wrong"}, {"Authorization": "Bearer wrong"}]
)
def test_ask_requires_valid_key(client, headers):
    response = client.post("/ask", json=LEAVE_Q, headers=headers)
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or missing API key"}


def test_ask_answers_with_citations(client):
    response = client.post("/ask", json=LEAVE_Q, headers={"X-API-Key": HR_KEY})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered"
    assert body["citations"][0]["doc_id"] == "hr-leave-policy"
    assert body["citations"][0]["section"] == "Annual Leave"


def test_bearer_token_is_accepted(client):
    response = client.post(
        "/ask", json=LEAVE_Q, headers={"Authorization": f"Bearer {HR_KEY}"}
    )
    assert response.status_code == 200


def test_team_in_body_or_query_is_ignored(strict_client):
    response = strict_client.post(
        "/ask?team=hr",
        json={**LEAVE_Q, "team": "hr"},
        headers={"X-API-Key": FIN_KEY},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "refused"


def test_restricted_and_unanswerable_responses_are_identical(strict_client):
    client = strict_client
    restricted = client.post(
        "/ask",
        json={
            "question": "What is the senior band 130000 figure?",
        },
        headers={"X-API-Key": GENERAL_KEY},
    )
    unanswerable = client.post(
        "/ask", json={"question": "zzzz qqqq xxxx"}, headers={"X-API-Key": GENERAL_KEY}
    )
    assert restricted.status_code == unanswerable.status_code == 200
    assert restricted.json() == unanswerable.json()
    assert restricted.json() == {
        "answer": REFUSAL_MESSAGE,
        "citations": [],
        "status": "refused",
    }


@pytest.mark.parametrize("body", [{}, {"question": ""}, {"question": "x" * 1001}])
def test_invalid_body_is_rejected(client, body):
    response = client.post("/ask", json=body, headers={"X-API-Key": HR_KEY})
    assert response.status_code == 422


def test_model_failure_returns_generic_503(make_service):
    class BrokenLLM(FakeLLM):
        def complete(self, system, user):
            raise ConnectionError("ollama at 10.0.0.5 is down")

    client = TestClient(create_app(make_service(BrokenLLM())))
    response = client.post("/ask", json=LEAVE_Q, headers={"X-API-Key": HR_KEY})
    assert response.status_code == 503
    assert "10.0.0.5" not in response.text
