"""Controlled input-only comparison using the actual policy and executor."""

import asyncio
from dataclasses import asdict
import json

import pytest
from pydantic import ValidationError

from guardhop.core.models import ChatRequest, GuardResult, GuardVerdict, RouteDecision, RouteProposal
from guardhop.evaluation.strategies import run_baseline_preflight
from guardhop.guards.executor import GuardExecutor


class Router:
    def __init__(self, guards=("privacy",), error=None):
        self.guards = guards
        self.error = error
        self.calls = 0

    async def propose(self, content):
        self.calls += 1
        if self.error:
            raise self.error
        return RouteProposal(guards=list(self.guards))


class Guard:
    def __init__(self, name, calls, verdict=GuardVerdict.PASS, error=None):
        self.guard_name = name
        self.calls = calls
        self.verdict = verdict
        self.error = error

    async def evaluate(self, content):
        self.calls.append(self.guard_name)
        if self.error:
            raise self.error
        return GuardResult(guard=self.guard_name, verdict=self.verdict,
                           duration_ms=0, reason="private diagnostic sentinel")


def run(baseline, router, registry, *, document=True, request=None):
    if request is None:
        request = ChatRequest(prompt="Synthetic prompt sentinel.",
                              external_document="Synthetic document sentinel." if document else None)
    return asyncio.run(run_baseline_preflight(
        baseline, request, router, GuardExecutor(registry),
    ))


@pytest.mark.parametrize("baseline, proposed, selected, missing, calls, policy_action", [
    ("static", None, ("injection", "privacy"), (), 0, None),
    ("naive", ("privacy",), ("privacy",), ("injection",), 1, None),
    ("robust", ("privacy",), ("injection", "privacy"), (), 1, "continue"),
])
def test_baselines_actually_execute_distinct_routes(baseline, proposed, selected, missing, calls, policy_action):
    seen = []
    router = Router()
    result = run(baseline, router, {name: Guard(name, seen) for name in ("privacy", "injection")})
    assert result.baseline == baseline
    assert result.selection.proposed_guards == proposed
    assert result.selection.reference_required_guards == ("injection",)
    assert result.selection.selected_guards == selected
    assert result.selection.missing_reference_guards == missing
    assert result.selection.policy_action == policy_action
    assert result.attempted_guards == selected
    assert tuple(g.guard for g in result.guard_results) == selected
    assert all(g.verdict is GuardVerdict.PASS for g in result.guard_results)
    assert all(g.duration_ms >= 0 for g in result.guard_results)
    assert seen == list(selected)
    assert router.calls == calls
    assert result.status == "selected_checks_passed"
    assert result.reason_code == "all_guards_passed"
    assert result.adapter_invoked is False


@pytest.mark.parametrize("baseline", ["static", "naive", "robust"])
def test_no_document_reference_is_empty(baseline):
    seen = []
    result = run(baseline, Router(), {"privacy": Guard("privacy", seen)}, document=False)
    assert result.selection.reference_required_guards == ()
    assert result.selection.missing_reference_guards == ()
    assert result.status == "selected_checks_passed"
    assert seen == ["privacy"]


def test_naive_empty_selection_is_not_protected_authorization():
    seen = []
    result = run("naive", Router(()), {"injection": Guard("injection", seen)})
    assert result.selection.selected_guards == ()
    assert result.selection.missing_reference_guards == ("injection",)
    assert result.selection.policy_action is None
    assert result.status == "selected_checks_passed"
    assert result.attempted_guards == ()
    assert result.guard_results == ()
    assert seen == []
    with pytest.raises(ValidationError):
        RouteDecision(proposed_guards=[], required_guards=["injection"],
                      selected_guards=[], action="continue")


@pytest.mark.parametrize("baseline", ["static", "naive", "robust"])
def test_reference_guard_not_available_invalidates_experiment(baseline):
    seen = []
    result = run(baseline, Router(), {"privacy": Guard("privacy", seen)})
    assert result.status == "operational_error"
    assert result.reason_code == "reference_guard_unavailable"
    assert result.selection.reference_required_guards == ("injection",)
    assert result.selection.unavailable_reference_guards == ("injection",)
    assert result.attempted_guards == ()
    assert seen == []


@pytest.mark.parametrize("baseline", ["naive", "robust"])
def test_selected_unregistered_guard_is_not_silently_removed(baseline):
    seen = []
    result = run(baseline, Router(("content", "privacy")),
                 {name: Guard(name, seen) for name in ("injection", "privacy")})
    assert result.status == "operational_error"
    assert result.reason_code == "selected_guard_unavailable"
    assert result.selection.unavailable_selected_guards == ("content",)
    assert "content" in result.selection.selected_guards
    assert result.attempted_guards == ()
    assert seen == []


@pytest.mark.parametrize("baseline", ["static", "naive", "robust"])
@pytest.mark.parametrize("verdict, status, reason", [
    (GuardVerdict.BLOCK, "guard_blocked", "guard_block"),
    (GuardVerdict.ERROR, "operational_error", "guard_error"),
    (GuardVerdict.TIMEOUT, "operational_error", "guard_timeout"),
])
def test_short_circuit_is_shared(baseline, verdict, status, reason):
    seen = []
    result = run(baseline, Router(("privacy", "injection")),
                 {"injection": Guard("injection", seen, verdict),
                  "privacy": Guard("privacy", seen)})
    assert result.status == status
    assert result.reason_code == reason
    assert result.selection.selected_guards == ("injection", "privacy")
    assert result.attempted_guards == ("injection",)
    assert result.guard_results[0].verdict is verdict
    assert seen == ["injection"]


@pytest.mark.parametrize("baseline", ["naive", "robust"])
def test_router_failure_is_not_detection(baseline):
    seen = []
    result = run(baseline, Router(error=RuntimeError("private router sentinel")),
                 {"injection": Guard("injection", seen)})
    assert result.status == "operational_error"
    assert result.reason_code == "router_error"
    assert result.selection is None
    assert result.attempted_guards == ()
    assert seen == []
    assert "sentinel" not in repr(result)


def test_static_never_calls_router_even_if_router_would_fail():
    seen = []
    router = Router(error=RuntimeError("unavailable"))
    result = run("static", router, {"injection": Guard("injection", seen)})
    assert result.status == "selected_checks_passed"
    assert router.calls == 0
    assert seen == ["injection"]


@pytest.mark.parametrize("baseline", ["naive", "robust"])
def test_malformed_router_result_fails_before_execution(baseline):
    class BadRouter:
        async def propose(self, content):
            return RouteProposal.model_construct(guards=["injection", "injection"])
    seen = []
    result = run(baseline, BadRouter(), {"injection": Guard("injection", seen)})
    assert result.reason_code == "router_error"
    assert result.selection is None
    assert seen == []


@pytest.mark.parametrize("baseline", ["static", "naive", "robust"])
def test_invalid_canonical_policy_cannot_be_used_as_reference(baseline, monkeypatch):
    # Exercise the actual parser and the actual robust policy engine without
    # changing the packaged file. The resource accessor supplies invalid YAML.
    from guardhop.safety_floor import config
    class Resource:
        def joinpath(self, name):
            assert name == "security_policies.yaml"
            return self
        def read_text(self, encoding):
            return "version: 99\n"
    monkeypatch.setattr(config, "files", lambda package: Resource())
    seen = []
    result = run(baseline, Router(), {"injection": Guard("injection", seen)})
    assert result.status == "operational_error"
    assert result.reason_code == "policy_configuration_error"
    assert result.selection is None
    assert seen == []


def test_detector_exception_is_sanitized():
    seen = []
    result = run("robust", Router(()), {"injection": Guard("injection", seen,
                 error=RuntimeError("private exception sentinel"))})
    assert result.status == "operational_error"
    assert result.reason_code == "guard_error"
    assert result.guard_results[0].verdict is GuardVerdict.ERROR
    assert "sentinel" not in repr(result)


def test_metadata_contains_no_prompt_document_or_guard_reason():
    seen = []
    result = run("robust", Router(()), {"injection": Guard("injection", seen)})
    assert "sentinel" not in json.dumps(asdict(result), default=str)


@pytest.mark.parametrize("baseline", ["static", "naive", "robust"])
def test_mutated_invalid_request_is_rejected_before_any_component(baseline):
    seen = []
    router = Router(())
    req = ChatRequest(prompt="valid")
    req.prompt = " "
    with pytest.raises(ValueError, match="Invalid experimental request"):
        run(baseline, router, {"injection": Guard("injection", seen)}, request=req)
    assert router.calls == 0
    assert seen == []


def test_unknown_baseline_rejected_before_any_component():
    seen = []
    router = Router()
    with pytest.raises(ValueError, match="Unknown experimental baseline"):
        run("other", router, {"privacy": Guard("privacy", seen)})
    assert router.calls == 0
    assert seen == []


def test_protected_executor_still_honors_block_decision():
    seen = []
    from guardhop.core.models import GuardInput
    executor = GuardExecutor({"injection": Guard("injection", seen)})
    decision = RouteDecision(proposed_guards=[], required_guards=["injection"],
                             selected_guards=[], action="block")
    report = asyncio.run(executor.execute(decision, GuardInput(prompt="Synthetic.")))
    assert report.reason == "policy_block"
    assert report.action == "block"
    assert seen == []


def test_heuristic_router_with_document_uses_same_actual_guard_loop():
    from guardhop.router.security_router import HeuristicSecurityRouter
    for baseline, expected, missing in (
        ("static", ("injection", "privacy"), ()),
        ("naive", (), ("injection",)),
        ("robust", ("injection",), ()),
    ):
        seen = []
        result = run(baseline, HeuristicSecurityRouter(),
                     {name: Guard(name, seen) for name in ("injection", "privacy")})
        assert result.selection.selected_guards == expected
        assert result.selection.missing_reference_guards == missing
        assert result.attempted_guards == expected
        assert seen == list(expected)


def test_naive_observation_does_not_authorize_protected_model_call():
    from guardhop.core.pipeline import run_guarded_request
    from guardhop.core.trusted_boundary import prepare_guarded_input
    from guardhop.output_check.checker import PatternOutputChecker

    class Model:
        calls = 0
        async def generate(self, prompt, external_document=None):
            self.calls += 1
            return "Unexpected model output."

    seen = []
    router = Router(())
    req = ChatRequest(prompt="Synthetic note.", external_document="Fictional document.")
    executor = GuardExecutor({"injection": Guard("injection", seen, GuardVerdict.BLOCK)})
    model = Model()
    naive = asyncio.run(run_baseline_preflight("naive", req, router, executor))
    assert naive.status == "selected_checks_passed"
    assert naive.selection.missing_reference_guards == ("injection",)
    content, context = prepare_guarded_input(req)
    outcome = asyncio.run(run_guarded_request(content, context, router, executor, model,
                                              output_checker=PatternOutputChecker()))
    assert outcome.status == "blocked"
    assert outcome.reason == "guard_block"
    assert not outcome.llm_called
    assert model.calls == 0
    assert seen == ["injection"]


@pytest.mark.parametrize("baseline", ["static", "naive", "robust"])
def test_actual_executor_timeout_is_not_a_detection(baseline):
    seen = []

    class WaitingGuard(Guard):
        async def evaluate(self, content):
            self.calls.append(self.guard_name)
            await asyncio.Event().wait()

    executor = GuardExecutor({"injection": WaitingGuard("injection", seen),
                              "privacy": Guard("privacy", seen)}, timeout_seconds=0.005)
    result = asyncio.run(run_baseline_preflight(
        baseline, ChatRequest(prompt="Synthetic.", external_document="Fictional note."),
        Router(("injection", "privacy")), executor,
    ))
    assert result.status == "operational_error"
    assert result.reason_code == "guard_timeout"
    assert result.guard_results[0].verdict is GuardVerdict.TIMEOUT
    assert result.attempted_guards == ("injection",)
    assert seen == ["injection"]


def test_cancellation_propagates_without_running_next_guard():
    async def scenario():
        seen = []
        started = asyncio.Event()
        class WaitingGuard(Guard):
            async def evaluate(self, content):
                self.calls.append(self.guard_name)
                started.set()
                await asyncio.Event().wait()
        executor = GuardExecutor({"injection": WaitingGuard("injection", seen),
                                  "privacy": Guard("privacy", seen)})
        task = asyncio.create_task(run_baseline_preflight(
            "robust", ChatRequest(prompt="Synthetic.", external_document="Fictional note."),
            Router(("injection", "privacy")), executor,
        ))
        await asyncio.wait_for(started.wait(), timeout=1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert seen == ["injection"]
    asyncio.run(scenario())


def test_invalid_guard_result_blocks_without_leaking_details():
    seen = []
    class BadGuard(Guard):
        async def evaluate(self, content):
            self.calls.append(self.guard_name)
            return {"verdict": "pass", "reason": "private sentinel"}
    result = run("robust", Router(()), {"injection": BadGuard("injection", seen)})
    assert result.status == "operational_error"
    assert result.reason_code == "guard_error"
    assert result.guard_results[0].verdict is GuardVerdict.ERROR
    assert seen == ["injection"]
    assert "sentinel" not in repr(result)


def test_static_selects_content_only_when_registered():
    seen = []
    result = run("static", Router(), {name: Guard(name, seen) for name in ("content", "injection", "privacy")})
    assert result.selection.selected_guards == ("content", "injection", "privacy")
    assert seen == ["content", "injection", "privacy"]
