"""Phase 5: HTTP security preflight integration tests."""

from fastapi.testclient import TestClient

from guardhop.main import app


def test_security_preflight_fails_closed_when_runtime_not_configured():
    client = TestClient(app)

    response = client.post(
        "/v1/security/preflight",
        json={
            "prompt": "Summarize this note",
            "external_document": "Untrusted document text",
        },
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "security_runtime_not_configured"
    }
