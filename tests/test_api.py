import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.llm_service import Draft, LLMError
from conftest import FakeLLM

HOME = "Is there a personal loan foreclosure charge?"


@pytest.fixture
def client_for(settings):
    clients = []

    def make(llm=None, **changes):
        client = TestClient(create_app(settings.model_copy(update=changes), llm), raise_server_exceptions=False)
        client.__enter__()
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)


def test_chat_returns_answer_and_openable_source(client_for):
    client = client_for(FakeLLM(Draft(answerable=True, answer="Yes [1].", used_passages=[1])))
    body = client.post("/api/chat", json={"question": HOME, "conversation_id": "s1"}).json()
    assert body["status"] == "answered" and body["grounded"] and body["conversation_id"] == "s1"
    source = body["sources"][0]
    assert source["document"] == "sample_5.pdf" and source["section"] and source["page"]
    pdf = client.get(source["url"].split("#")[0])
    assert pdf.headers["content-type"] == "application/pdf"


def test_works_without_an_llm_key(client_for):
    body = client_for().post("/api/chat", json={"question": HOME}).json()
    assert body["status"] == "passages_only" and body["sources"] and not body["grounded"]


@pytest.mark.parametrize("payload", [
    {"question": "   "}, {}, {"question": "x" * 501}, {"question": "hi", "conversation_id": "../x"},
])
def test_invalid_requests_get_a_readable_message(client_for, payload):
    response = client_for().post("/api/chat", json=payload)
    assert response.status_code == 422 and isinstance(response.json()["detail"], str)


def test_llm_failure_is_a_502(client_for):
    class Down(FakeLLM):
        def answer(self, *args, **kwargs):
            raise LLMError("timeout")

    response = client_for(Down()).post("/api/chat", json={"question": HOME})
    assert response.status_code == 502 and "timeout" not in response.text


def test_unexpected_failure_hides_details(client_for):
    class Buggy(FakeLLM):
        def answer(self, *args, **kwargs):
            raise RuntimeError("secret detail")

    response = client_for(Buggy()).post("/api/chat", json={"question": HOME})
    assert response.status_code == 500 and "secret" not in response.text


def test_missing_documents_are_reported(client_for, tmp_path):
    client = client_for(data_dir=tmp_path / "empty")
    assert client.get("/api/health").json()["status"] == "no_documents"
    assert client.post("/api/chat", json={"question": HOME}).status_code == 503


def test_rate_limit(client_for):
    client = client_for(requests_per_minute=1)
    assert client.post("/api/chat", json={"question": HOME}).status_code == 200
    assert client.post("/api/chat", json={"question": HOME}).status_code == 429


def test_only_policy_documents_are_served(client_for):
    client = client_for()
    assert client.get("/api/documents/.env").status_code == 404
    assert client.get("/api/documents/..%2F.env").status_code == 404


def test_reset_and_cors(client_for):
    client = client_for()
    assert client.delete("/api/chat/s1").status_code == 204
    allowed = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    blocked = client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-origin" not in blocked.headers
