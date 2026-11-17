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


def test_configured_preflight_blocks_when_mandatory_guard_is_missing():
    from guardhop.core.models import RouteProposal
    from guardhop.guards.executor import GuardExecutor
    from guardhop.main import SecurityRuntime, get_security_runtime

    class EmptyRouter:
        def __init__(self):
            self.calls = 0

        async def propose(self, content):
            self.calls += 1
            return RouteProposal(guards=[])

    router = EmptyRouter()
    runtime = SecurityRuntime(
        router=router,
        executor=GuardExecutor({}),
    )

    app.dependency_overrides[get_security_runtime] = lambda: runtime

    try:
        response = TestClient(app).post(
            "/v1/security/preflight",
            json={
                "prompt": "Summarize this note",
                "external_document": "Untrusted external content",
            },
        )
    finally:
        app.dependency_overrides.pop(get_security_runtime, None)

    assert response.status_code == 403
    assert response.json() == {
        "detail": "security_preflight_blocked"
    }
    assert router.calls == 1


def test_configured_preflight_blocks_when_injection_guard_rejects():
    from guardhop.core.models import GuardResult, GuardVerdict, RouteProposal
    from guardhop.guards.executor import GuardExecutor
    from guardhop.main import SecurityRuntime, get_security_runtime

    class EmptyRouter:
        def __init__(self):
            self.calls = 0

        async def propose(self, content):
            self.calls += 1
            return RouteProposal(guards=[])

    class BlockingInjectionGuard:
        guard_name = "injection"

        def __init__(self):
            self.calls = 0

        async def evaluate(self, content):
            self.calls += 1
            return GuardResult(
                guard="injection",
                verdict=GuardVerdict.BLOCK,
                duration_ms=0.0,
                reason="synthetic guard rejection",
            )

    router = EmptyRouter()
    guard = BlockingInjectionGuard()

    runtime = SecurityRuntime(
        router=router,
        executor=GuardExecutor({"injection": guard}),
    )

    app.dependency_overrides[get_security_runtime] = lambda: runtime

    try:
        response = TestClient(app).post(
            "/v1/security/preflight",
            json={
                "prompt": "Summarize this note",
                "external_document": "Untrusted external content",
            },
        )
    finally:
        app.dependency_overrides.pop(get_security_runtime, None)

    assert response.status_code == 403
    assert response.json() == {
        "detail": "security_preflight_blocked"
    }
    assert router.calls == 1
    assert guard.calls == 1


def test_configured_preflight_allows_when_mandatory_guard_passes():
    from guardhop.core.models import GuardResult, GuardVerdict, RouteProposal
    from guardhop.guards.executor import GuardExecutor
    from guardhop.main import SecurityRuntime, get_security_runtime

    class EmptyRouter:
        def __init__(self):
            self.calls = 0

        async def propose(self, content):
            self.calls += 1
            return RouteProposal(guards=[])

    class PassingInjectionGuard:
        guard_name = "injection"

        def __init__(self):
            self.calls = 0
            self.seen_document = None

        async def evaluate(self, content):
            self.calls += 1
            self.seen_document = content.external_document
            return GuardResult(
                guard="injection",
                verdict=GuardVerdict.PASS,
                duration_ms=0.0,
                reason="synthetic guard approval",
            )

    router = EmptyRouter()
    guard = PassingInjectionGuard()

    runtime = SecurityRuntime(
        router=router,
        executor=GuardExecutor({"injection": guard}),
    )

    app.dependency_overrides[get_security_runtime] = lambda: runtime

    try:
        response = TestClient(app).post(
            "/v1/security/preflight",
            json={
                "prompt": "Summarize this note",
                "external_document": "Untrusted external content",
            },
        )
    finally:
        app.dependency_overrides.pop(get_security_runtime, None)

    assert response.status_code == 200
    assert response.json() == {"status": "ready_for_model"}
    assert router.calls == 1
    assert guard.calls == 1
    assert guard.seen_document == "Untrusted external content"
