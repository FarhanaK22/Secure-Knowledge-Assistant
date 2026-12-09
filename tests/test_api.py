import pytest
from fastapi.testclient import TestClient

from ska.api import create_app
from ska.config import REFUSAL_MESSAGE
from tests.conftest import ENG_KEY, FIN_KEY, HR_KEY, FakeLLM

LEAVE_Q = {"question": "How many days of annual leave do I get?"}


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
    assert body["citations"][0]["doc_id"] == "HR-001"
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
        json={"question": "What is the annual leave allowance and salary band L5 range?"},
        headers={"X-API-Key": ENG_KEY},
    )
    unanswerable = client.post(
        "/ask", json={"question": "zzzz qqqq xxxx"}, headers={"X-API-Key": ENG_KEY}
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
