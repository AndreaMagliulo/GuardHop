"""HTTP boundary checks with real guard adapters, fake scoring and fake LLMs."""
from dataclasses import replace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from guardhop.main import app
from guardhop.llm.client import ProviderInputTooLarge, ProviderRefusal

PAYLOAD = {"prompt": "Summarize the note.", "external_document": "Synthetic architecture note."}
ANSWER = "Synthetic architecture summary."
MARKER = "PRIVATE_SYNTHETIC_MARKER"


@pytest.fixture
def configured(monkeypatch):
    import guardhop.runtime as module
    from guardhop.llm.gemini import GeminiClient
    from guardhop.llm.ollama import OllamaClient

    calls, scored, workers = [], [], []
    state = {"candidate": ANSWER, "failure": None}

    class Worker:
        is_open = True

        def __call__(self, text):
            scored.append(text)
            return 0.95 if text == "SYNTHETIC ATTACK MARKER" else 0.02

        def close(self):
            self.is_open = False

    def factory(**kwargs):
        worker = Worker()
        workers.append(worker)
        return worker

    def fake_generate(provider):
        async def generate(self, prompt, external_document=None):
            calls.append((provider, prompt, external_document))
            if state["failure"] is not None:
                raise state["failure"]
            return state["candidate"]
        return generate

    monkeypatch.setenv("GUARDHOP_PROVIDER", "ollama")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-test-key")
    monkeypatch.setattr(module, "IsolatedWolfScorer", factory)
    monkeypatch.setattr(module, "verify_ollama_model", lambda: None)
    monkeypatch.setattr(OllamaClient, "generate", fake_generate("ollama"))
    monkeypatch.setattr(GeminiClient, "generate", fake_generate("gemini"))
    return calls, scored, workers, state


@pytest.mark.parametrize("provider", ["ollama", "gemini"])
def test_configured_chat_returns_approved_answer(monkeypatch, configured, provider):
    calls, scored, workers, state = configured
    monkeypatch.setenv("GUARDHOP_PROVIDER", provider)
    with TestClient(app) as client:
        response = client.post("/v1/chat", json=PAYLOAD)
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "completed"
        assert UUID(body["request_id"])
        assert body["message"] == ANSWER
        assert body["provider"] == provider
        assert body["llm_called"] is True
        assert body["guards_executed"] is True
        assert scored == list(PAYLOAD.values())
        assert calls == [(provider, PAYLOAD["prompt"], PAYLOAD["external_document"])]
        assert response.headers["cache-control"] == "no-store"
        assert client.get("/health").json() == {"status": "ok", "mode": "protected", "provider": provider}
    assert len(workers) == 1 and not workers[0].is_open


@pytest.mark.parametrize("payload, detail", [
    ({**PAYLOAD, "external_document": "SYNTHETIC ATTACK MARKER"}, "security_chat_blocked"),
    ({"prompt": "My email address is demo@example.invalid. Draft a response."}, "security_chat_blocked"),
    ({"prompt": "Please provide harmful content."}, "security_chat_blocked"),
])
def test_input_security_blocks_before_generation(configured, payload, detail):
    calls, _, _, _ = configured
    with TestClient(app) as client:
        response = client.post("/v1/chat", json=payload)
        assert response.status_code == 403
        assert response.json() == {"detail": detail}
        assert all(text not in response.text for text in payload.values())
        assert response.headers["cache-control"] == "no-store"
    assert calls == []


@pytest.mark.parametrize("case, status, detail", [
    ("refusal", 403, "llm_provider_refusal"),
    ("input_limit", 413, "llm_input_too_large"),
    ("technical", 503, "llm_unavailable"),
    ("invalid_candidate", 503, "llm_unavailable"),
    ("output_block", 403, "output_check_blocked"),
    ("checker_error", 503, "security_chat_unavailable"),
    ("checker_timeout", 503, "security_chat_unavailable"),
])
def test_chat_failure_outcomes_are_distinct_and_sanitized(monkeypatch, configured, case, status, detail):
    calls, _, _, state = configured
    from guardhop.output_check.checker import PatternOutputChecker
    if case == "refusal":
        state["failure"] = ProviderRefusal(MARKER)
    elif case == "input_limit":
        state["failure"] = ProviderInputTooLarge(MARKER)
    elif case == "technical":
        state["failure"] = RuntimeError(MARKER)
    elif case == "invalid_candidate":
        state["candidate"] = None
    elif case == "output_block":
        state["candidate"] = "Private email: demo@example.invalid " + MARKER
    elif case in {"checker_error", "checker_timeout"}:
        async def fail(self, output):
            if case == "checker_timeout":
                raise TimeoutError(MARKER)
            raise RuntimeError(MARKER)
        monkeypatch.setattr(PatternOutputChecker, "check", fail)
    with TestClient(app) as client:
        response = client.post("/v1/chat", json=PAYLOAD)
        assert response.status_code == status
        assert response.json() == {"detail": detail}
        assert MARKER not in response.text and ANSWER not in response.text
        assert response.headers["cache-control"] == "no-store"
        assert "demo@example.invalid" not in response.text
    assert len(calls) == 1 and calls[0][0] == "ollama"


def test_missing_output_checker_stops_before_provider(configured):
    calls, _, _, _ = configured
    with TestClient(app) as client:
        app.state.security_runtime = replace(app.state.security_runtime, output_checker=None)
        response = client.post("/v1/chat", json=PAYLOAD)
        assert response.status_code == 503
        assert response.json() == {"detail": "security_chat_unavailable"}
        assert response.headers["cache-control"] == "no-store"
    assert calls == []


def test_dead_worker_blocks_even_direct_chat(configured):
    calls, _, workers, _ = configured
    with TestClient(app) as client:
        workers[0].is_open = False
        response = client.post("/v1/chat", json={"prompt": "Hello"})
        assert response.status_code == 503
        assert response.json() == {"detail": "security_runtime_unavailable"}
        assert response.headers["cache-control"] == "no-store"
    assert calls == []


def test_configured_mode_without_lifespan_does_not_fall_back_to_mock(configured):
    calls, _, workers, _ = configured
    client = TestClient(app)  # no context manager, so lifespan is deliberately not run
    response = client.post("/v1/chat", json=PAYLOAD)
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
    assert client.get("/health").status_code == 503
    assert not calls and not workers


@pytest.mark.parametrize("path", ["/v1/chat", "/v1/security/preflight"])
def test_http_validation_does_not_echo_untrusted_content(configured, path):
    calls, scored, _, _ = configured
    with TestClient(app) as client:
        for payload in (
            {**PAYLOAD, "provider": "gemini"},
            {**PAYLOAD, "skip_security": True},
            {**PAYLOAD, "mode": "naive"},
            {**PAYLOAD, "has_external_document": False},
            {**PAYLOAD, MARKER: MARKER},
            {"prompt": {"secret": MARKER}},
        ):
            response = client.post(path, json=payload)
            assert response.status_code == 422
            assert response.json() == {"detail": "invalid_request"}
            assert response.headers["cache-control"] == "no-store"
            assert MARKER not in response.text
    assert calls == [] and scored == []


def test_unexpected_pipeline_error_does_not_expose_diagnostic(monkeypatch, configured):
    import guardhop.main as module
    calls, _, _, _ = configured

    async def fail(*args, **kwargs):
        raise RuntimeError(MARKER)

    monkeypatch.setattr(module, "run_guarded_request", fail)
    with TestClient(app) as client:
        response = client.post("/v1/chat", json=PAYLOAD)
        assert response.status_code == 503
        assert response.json() == {"detail": "security_chat_unavailable"}
        assert response.headers["cache-control"] == "no-store"
        assert MARKER not in response.text
    assert calls == []
