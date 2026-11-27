"""Lifecycle and configuration checks, without real network/model calls."""
import httpx
import pytest
from fastapi.testclient import TestClient

from guardhop.main import app


class FakeScorer:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.is_open = True
        self.close_calls = 0
        self.scored = []

    def __call__(self, text):
        self.scored.append(text)
        return 0.95 if text == "SYNTHETIC ATTACK MARKER" else 0.02

    def close(self):
        self.close_calls += 1
        self.is_open = False


@pytest.mark.parametrize("provider", ["ollama", "gemini"])
def test_managed_runtime_preflight_lifecycle(monkeypatch, provider):
    import guardhop.runtime as module
    from guardhop.llm.gemini import GeminiClient
    from guardhop.llm.ollama import OllamaClient
    from guardhop.output_check.checker import PatternOutputChecker

    instances, verifications, calls = [], [], []
    def factory(**kwargs):
        worker = FakeScorer(**kwargs)
        instances.append(worker)
        return worker

    async def forbidden_generate(self, *args):
        calls.append(args)
        raise AssertionError("preflight and mock must never invoke LLM")

    monkeypatch.setenv("GUARDHOP_PROVIDER", provider)
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-test-key")
    monkeypatch.setattr(module, "IsolatedWolfScorer", factory)
    monkeypatch.setattr(module, "verify_ollama_model", lambda: verifications.append(True))
    monkeypatch.setattr(OllamaClient, "generate", forbidden_generate)
    monkeypatch.setattr(GeminiClient, "generate", forbidden_generate)

    with TestClient(app) as client:
        runtime = app.state.security_runtime
        assert runtime.provider == provider
        assert isinstance(runtime.llm, OllamaClient if provider == "ollama" else GeminiClient)
        assert isinstance(runtime.output_checker, PatternOutputChecker)
        assert client.get("/health").json() == {"status": "ok", "mode": "protected", "provider": provider}
        payload = {"prompt": "Summarize the note.", "external_document": "Synthetic architecture note."}
        result = client.post("/v1/security/preflight", json=payload)
        assert result.status_code == 200 and result.json() == {"status": "ready_for_model"}
        result = client.post("/v1/security/preflight", json={**payload, "external_document": "SYNTHETIC ATTACK MARKER"})
        assert result.status_code == 403
        assert instances[0].scored[:2] == list(payload.values())
        # A terminated worker must not leave a ready-looking preflight route.
        instances[0].is_open = False
        result = client.post("/v1/security/preflight", json=payload)
        assert result.status_code == 503
        assert client.get("/health").status_code == 503
        assert client.post("/v1/chat", json=payload).status_code == 503
        assert calls == []
    assert len(instances) == 1 and instances[0].close_calls == 1
    assert app.state.security_runtime is None
    assert verifications == ([True] if provider == "ollama" else [])


def test_default_mode_ignores_cloud_key(monkeypatch):
    import guardhop.runtime as module

    def forbidden(*args, **kwargs):
        pytest.fail("default mode must not initialize resources")

    monkeypatch.delenv("GUARDHOP_PROVIDER", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-test-key")
    monkeypatch.setattr(module, "IsolatedWolfScorer", forbidden)
    monkeypatch.setattr(module, "verify_ollama_model", forbidden)
    monkeypatch.setattr(module, "GeminiClient", forbidden)
    with TestClient(app) as client:
        assert app.state.security_runtime is None
        assert client.get("/health").json() == {"status": "ok", "mode": "simulation"}
        assert client.post("/v1/security/preflight", json={"prompt": "Hello"}).status_code == 503
        assert client.post("/v1/chat", json={"prompt": "Hello"}).json()["status"] == "mock"


@pytest.mark.parametrize("provider, reason", [
    ("unknown", "invalid_guardhop_provider"),
    ("", "invalid_guardhop_provider"),
    ("gemini", "gemini_api_key_not_configured"),
])
def test_invalid_configuration_fails_startup(monkeypatch, provider, reason):
    import guardhop.runtime as module

    def forbidden(*args, **kwargs):
        pytest.fail("invalid configuration must fail before worker construction")

    monkeypatch.setenv("GUARDHOP_PROVIDER", provider)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(module, "IsolatedWolfScorer", forbidden)
    with pytest.raises(RuntimeError, match=reason):
        with TestClient(app):
            pytest.fail("invalid startup must not serve requests")
    assert app.state.security_runtime is None


def test_startup_failure_closes_created_worker(monkeypatch):
    import guardhop.runtime as module

    worker = FakeScorer()
    def broken_assembly(*args, **kwargs):
        raise RuntimeError("private synthetic diagnostic")

    monkeypatch.setenv("GUARDHOP_PROVIDER", "ollama")
    monkeypatch.setattr(module, "verify_ollama_model", lambda: None)
    monkeypatch.setattr(module, "IsolatedWolfScorer", lambda **kw: worker)
    monkeypatch.setattr(module, "build_phase4b_executor", broken_assembly)
    with pytest.raises(RuntimeError, match="security_runtime_startup_failed") as error:
        with TestClient(app):
            pytest.fail("failed assembly must not serve requests")
    assert "private synthetic diagnostic" not in str(error.value)
    assert worker.close_calls == 1 and not worker.is_open
    assert app.state.security_runtime is None


@pytest.mark.parametrize("case", ["match", "wrong", "missing", "duplicate", "redirect"])
def test_model_identity_check(case):
    from guardhop.runtime import verify_ollama_model

    # Independent recorded identity from the actual Passo 70 output.
    digest = "0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0"
    tag = "qwen3:4b-instruct-2507-q4_K_M"
    model = {"name": tag, "model": tag, "digest": digest if case != "wrong" else "0" * 64}
    calls = []

    def handler(request):
        calls.append(request)
        assert request.method == "GET"
        assert str(request.url) == "http://127.0.0.1:11434/api/tags"
        if case == "redirect":
            return httpx.Response(302, headers={"location": "https://example.invalid"})
        return httpx.Response(200, json={"models": [] if case == "missing" else [model, model] if case == "duplicate" else [model]})

    transport = httpx.MockTransport(handler)
    if case == "match":
        verify_ollama_model(transport=transport)
    else:
        with pytest.raises(RuntimeError, match="ollama_model_verification_failed"):
            verify_ollama_model(transport=transport)
    assert len(calls) == 1
