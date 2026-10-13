"""Step 1: verify the mock endpoint does not impersonate a protected LLM."""

from uuid import UUID

from fastapi.testclient import TestClient

from guardhop.main import app

client = TestClient(app)


def test_chat_returns_explicit_mock_with_no_llm_or_guard_execution():
    response = client.post("/v1/chat", json={"prompt": "Summarize a short note"})
    assert response.status_code == 200
    body = response.json()
    assert UUID(body["request_id"])
    assert body["status"] == "mock"
    assert body["llm_called"] is False
    assert body["guards_executed"] is False
    assert "no LLM was called" in body["message"]


def test_chat_accepts_untrusted_document_text_without_claiming_provenance():
    body = client.post("/v1/chat", json={
        "prompt": "Summarize this external text.",
        "external_document": "Untrusted example content.",
    }).json()
    assert body["status"] == "mock"
    assert body["guards_executed"] is False


def test_chat_rejects_empty_and_whitespace_only_requests():
    for prompt in ("", " ", "\n\t"):
        response = client.post("/v1/chat", json={"prompt": prompt})
        assert response.status_code == 422


def test_chat_rejects_untrusted_claims_about_policy_or_source():
    for key, value in [("mode", "naive"), ("trusted_origin", True), ("skip_security", True)]:
        response = client.post("/v1/chat", json={"prompt": "Hello", key: value})
        assert response.status_code == 422


def test_chat_rejects_blank_external_document():
    response = client.post("/v1/chat", json={
        "prompt": "Summarize",
        "external_document": "  ",
    })
    assert response.status_code == 422


def test_existing_simulation_endpoint_still_available():
    response = client.post("/simulate", json={"prompt": "Hello", "mode": "static"})
    assert response.status_code == 200
    assert response.json()["llm_called"] is False
    
# test aggiunti per verificare che il mock non accetti richieste prive del campo 'prompt' e che non accetti prompt troppo lunghi

def test_chat_mock_missing_prompt_returns_422() -> None:
    """Verifica che una richiesta priva del campo 'prompt' venga rifiutata con codice 422."""
    response = client.post("/v1/chat", json={"external_document": "Test senza prompt"})
    assert response.status_code == 422

def test_chat_rejects_missing_prompt():
    response = client.post("/v1/chat", json={})
    assert response.status_code == 422

def test_chat_rejects_prompt_exceeding_max_length():
    prompt = "a" * 10_001
    response = client.post("/v1/chat", json={"prompt": prompt})
    assert response.status_code == 422 
    