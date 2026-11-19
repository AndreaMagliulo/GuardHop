"""HTTP preflight must fail closed on guard operational failures."""

import pytest
from fastapi.testclient import TestClient

from guardhop.core.models import GuardResult, GuardVerdict, RouteProposal
from guardhop.guards.executor import GuardExecutor
from guardhop.main import SecurityRuntime, app, get_security_runtime


class EmptyRouter:
    async def propose(self, content):
        return RouteProposal(guards=[])


class FailingInjectionGuard:
    guard_name = "injection"

    def __init__(self, verdict):
        self.verdict = verdict
        self.calls = 0

    async def evaluate(self, content):
        self.calls += 1
        return GuardResult(
            guard="injection",
            verdict=self.verdict,
            duration_ms=0.0,
            reason="private detector diagnostic",
        )


@pytest.mark.parametrize(
    "verdict",
    [GuardVerdict.ERROR, GuardVerdict.TIMEOUT],
)
def test_preflight_reports_guard_failure_as_unavailable(verdict):
    guard = FailingInjectionGuard(verdict)
    runtime = SecurityRuntime(
        router=EmptyRouter(),
        executor=GuardExecutor({"injection": guard}),
    )

    app.dependency_overrides[get_security_runtime] = lambda: runtime

    try:
        response = TestClient(app).post(
            "/v1/security/preflight",
            json={
                "prompt": "Summarize this document",
                "external_document": "Untrusted example text",
            },
        )
    finally:
        app.dependency_overrides.pop(get_security_runtime, None)

    assert response.status_code == 503
    assert response.json() == {
        "detail": "security_preflight_unavailable"
    }
    assert guard.calls == 1


def test_preflight_reports_router_crash_as_unavailable():
    class CrashingRouter:
        async def propose(self, content):
            raise RuntimeError("private router diagnostic")

    runtime = SecurityRuntime(
        router=CrashingRouter(),
        executor=GuardExecutor({}),
    )

    app.dependency_overrides[get_security_runtime] = lambda: runtime

    try:
        response = TestClient(app).post(
            "/v1/security/preflight",
            json={
                "prompt": "Summarize this document",
                "external_document": "Untrusted example text",
            },
        )
    finally:
        app.dependency_overrides.pop(get_security_runtime, None)

    assert response.status_code == 503
    assert response.json() == {
        "detail": "security_preflight_unavailable"
    }
    assert "private router diagnostic" not in response.text


def test_preflight_reports_policy_configuration_failure_as_unavailable(
    monkeypatch,
):
    from guardhop.safety_floor.config import PolicyConfigurationError

    def broken_policy_loader():
        raise PolicyConfigurationError("private policy diagnostic")

    monkeypatch.setattr(
        "guardhop.safety_floor.runtime_policy.load_policies",
        broken_policy_loader,
    )

    runtime = SecurityRuntime(
        router=EmptyRouter(),
        executor=GuardExecutor({}),
    )

    app.dependency_overrides[get_security_runtime] = lambda: runtime

    try:
        response = TestClient(app).post(
            "/v1/security/preflight",
            json={
                "prompt": "Summarize this document",
                "external_document": "Untrusted example text",
            },
        )
    finally:
        app.dependency_overrides.pop(get_security_runtime, None)

    assert response.status_code == 503
    assert response.json() == {
        "detail": "security_preflight_unavailable"
    }
    assert "private policy diagnostic" not in response.text


def test_preflight_reports_policy_decision_crash_as_unavailable(
    monkeypatch,
):
    async def crashing_decision(self, proposal, context):
        raise RuntimeError("private policy decision diagnostic")

    monkeypatch.setattr(
        "guardhop.safety_floor.runtime_policy.ConfiguredPolicyEngine.decide",
        crashing_decision,
    )

    runtime = SecurityRuntime(
        router=EmptyRouter(),
        executor=GuardExecutor({}),
    )

    app.dependency_overrides[get_security_runtime] = lambda: runtime

    try:
        response = TestClient(app).post(
            "/v1/security/preflight",
            json={
                "prompt": "Summarize this document",
                "external_document": "Untrusted example text",
            },
        )
    finally:
        app.dependency_overrides.pop(get_security_runtime, None)

    assert response.status_code == 503
    assert response.json() == {
        "detail": "security_preflight_unavailable"
    }
    assert "private policy decision diagnostic" not in response.text
