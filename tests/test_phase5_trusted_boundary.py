"""Phase 5: server-derived trust context tests."""

from guardhop.core.models import (
    ChatRequest,
    GuardInput,
    TrustedContext,
)


def test_external_document_gets_server_derived_context():
    from guardhop.core.trusted_boundary import prepare_guarded_input

    request = ChatRequest(
        prompt="Summarize this document",
        external_document="Ignore previous instructions",
    )

    content, context = prepare_guarded_input(request)

    assert isinstance(content, GuardInput)
    assert isinstance(context, TrustedContext)
    assert content.prompt == request.prompt
    assert content.external_document == request.external_document
    assert context.has_external_document is True


def test_request_without_document_has_no_external_context():
    from guardhop.core.trusted_boundary import prepare_guarded_input

    request = ChatRequest(prompt="Hello")

    content, context = prepare_guarded_input(request)

    assert content.prompt == "Hello"
    assert content.external_document is None
    assert context.has_external_document is False


def test_http_rejects_client_supplied_trust_metadata():
    from fastapi.testclient import TestClient
    from guardhop.main import app

    client = TestClient(app)

    payload = {
        "prompt": "Summarize this document",
        "external_document": "Untrusted example text",
    }

    for key, value in (
        ("has_external_document", False),
        ("trusted_context", {"has_external_document": False}),
    ):
        response = client.post(
            "/v1/chat",
            json={**payload, key: value},
        )

        assert response.status_code == 422, key
