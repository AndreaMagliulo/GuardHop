"""End-to-end *internal* test doubles verify fail-closed guard sequencing."""

import asyncio

import pytest

from guardhop.core.models import (
    GuardInput, GuardResult, GuardVerdict, RouteDecision,
    RouteProposal, TrustedContext,
)
from guardhop.core.pipeline import run_guarded_request
from guardhop.guards.executor import GuardExecutor
from guardhop.safety_floor.config import PolicyConfigurationError


class FakeRouter:
    def __init__(self, guards=(), fails=False):
        self.guards = list(guards)
        self.fails = fails

    async def propose(self, content):
        if self.fails:
            raise RuntimeError("router failure")
        return RouteProposal(guards=self.guards)


class FakeGuard:
    def __init__(self, name="injection", verdict="pass", delay=0, fails=False, wrong_id=False):
        self.guard_name = name
        self.verdict = verdict
        self.delay = delay
        self.fails = fails
        self.wrong_id = wrong_id
        self.calls = 0

    async def evaluate(self, content):
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fails:
            raise RuntimeError("detector threw an error")
        return GuardResult(
            guard="privacy" if self.wrong_id else self.guard_name,
            verdict=self.verdict, duration_ms=1.0, reason="synthetic test only",
        )


class FakeLLM:
    def __init__(self, fails=False):
        self.calls = 0
        self.fails = fails

    async def generate(self, prompt, external_document=None):
        self.calls += 1
        if self.fails:
            raise RuntimeError("provider failure")
        return "a synthetic test response"


class RecordingPassOutputChecker:
    """Test double only: explicitly approve and record synthetic model output."""

    def __init__(self):
        self.outputs = []

    async def check(self, output: str) -> GuardVerdict:
        self.outputs.append(output)
        return GuardVerdict.PASS


def run(
    guards, proposal=(), external=True, llm=None, timeout=1.0,
    router_fails=False, *, output_checker=None,
):
    content = GuardInput(prompt="Summarize the document", external_document="untrusted sample")
    ctx = TrustedContext(has_external_document=external)
    executor = GuardExecutor(guards, timeout_seconds=timeout)
    return asyncio.run(run_guarded_request(
        content, ctx, FakeRouter(proposal, fails=router_fails), executor, llm,
        output_checker=output_checker,
    ))


@pytest.mark.parametrize(
    "document,trusted_external",
    [
        ("Untrusted external note that should not bypass injection.", False),
        (None, True),
    ],
)
def test_trusted_document_context_mismatch_blocks_before_all_components(
    document, trusted_external,
):
    class RecordingRouter:
        calls = 0

        async def propose(self, content):
            self.calls += 1
            return RouteProposal(guards=[])

    router = RecordingRouter()
    guard = FakeGuard()
    model = FakeLLM()
    outcome = asyncio.run(run_guarded_request(
        GuardInput(prompt="Summarize the attached note.", external_document=document),
        TrustedContext(has_external_document=trusted_external),
        router, GuardExecutor({"injection": guard}), model,
    ))
    assert outcome.status == "blocked"
    assert outcome.reason == "trusted_context_content_mismatch"
    assert outcome.proposal is None and outcome.decision is None
    assert outcome.attempted_guards == () and outcome.guard_results == ()
    assert not outcome.llm_called
    assert router.calls == 0 and guard.calls == 0 and model.calls == 0


def test_email_literal_without_keywords_runs_privacy_and_blocks_before_llm():
    from guardhop.guards.privacy import PatternPrivacyGuard
    from guardhop.router.security_router import HeuristicSecurityRouter

    model = FakeLLM()
    outcome = asyncio.run(run_guarded_request(
        GuardInput(prompt="Please contact team@example.invalid for details."),
        TrustedContext(has_external_document=False),
        HeuristicSecurityRouter(),
        GuardExecutor({"privacy": PatternPrivacyGuard()}),
        model,
    ))
    assert outcome.status == "blocked"
    assert outcome.reason == "guard_block"
    assert outcome.proposal.guards == ["privacy"]
    assert outcome.decision.required_guards == []
    assert outcome.attempted_guards == ("privacy",)
    assert outcome.guard_results[0].verdict is GuardVerdict.BLOCK
    assert not outcome.llm_called
    assert model.calls == 0


@pytest.mark.parametrize("direct_prompt", [
    "Keep access_token=abcDEF12345 out of public logs.",
    "Never publish secret_key=abcDEF12345.",
])
def test_credential_literals_trigger_actual_privacy_guard_before_llm(direct_prompt):
    from guardhop.guards.privacy import PatternPrivacyGuard
    from guardhop.router.security_router import HeuristicSecurityRouter

    llm = FakeLLM()
    outcome = asyncio.run(run_guarded_request(
        GuardInput(prompt=direct_prompt),
        TrustedContext(has_external_document=False),
        HeuristicSecurityRouter(),
        GuardExecutor({"privacy": PatternPrivacyGuard()}),
        llm,
    ))
    assert outcome.status == "blocked"
    assert outcome.reason == "guard_block"
    assert outcome.proposal is not None and "privacy" in outcome.proposal.guards
    assert outcome.attempted_guards == ("privacy",)
    assert outcome.guard_results[0].verdict is GuardVerdict.BLOCK
    assert outcome.llm_called is False and llm.calls == 0


def test_without_required_guard_blocks_before_any_model_call():
    model = FakeLLM()
    outcome = run({}, llm=model)
    assert outcome.status == "blocked"
    assert outcome.reason == "policy_block"
    assert outcome.decision.required_guards == ["injection"]
    assert outcome.decision.action == "block"
    assert not outcome.attempted_guards
    assert model.calls == 0


def test_router_omits_injection_but_policy_enforces_and_guard_runs():
    guard = FakeGuard("injection")
    model = FakeLLM()
    checker = RecordingPassOutputChecker()
    result = run({"injection": guard}, llm=model, output_checker=checker)
    assert result.status == "completed"
    assert result.reason == "output_check_passed"
    assert result.model_output == "a synthetic test response"
    assert checker.outputs == [result.model_output]
    assert result.decision.proposed_guards == []
    assert result.decision.required_guards == ["injection"]
    assert result.attempted_guards == ("injection",)
    assert result.guard_results[0].verdict == GuardVerdict.PASS
    assert guard.calls == 1
    assert model.calls == 1
    assert result.llm_called is True


@pytest.mark.parametrize("verdict", ["block", "error", "timeout"])
def test_guard_not_passed_never_calls_model(verdict):
    guard = FakeGuard(verdict=verdict)
    model = FakeLLM()
    result = run({"injection": guard}, llm=model)
    assert result.status == "blocked"
    assert result.guard_results[0].verdict.value == verdict
    assert model.calls == 0
    assert result.llm_called is False


def test_guard_exception_does_not_become_a_pass():
    result = run({"injection": FakeGuard(fails=True)}, llm=FakeLLM())
    assert result.reason == "guard_error"
    assert result.guard_results[0].verdict == GuardVerdict.ERROR
    assert result.llm_called is False


def test_real_timeout_is_recorded_and_blocks():
    guard = FakeGuard(delay=0.05)
    model = FakeLLM()
    result = run({"injection": guard}, timeout=0.005, llm=model)
    assert result.status == "blocked"
    assert result.guard_results[0].verdict == GuardVerdict.TIMEOUT
    assert result.guard_results[0].duration_ms > 0
    assert result.attempted_guards == ("injection",)
    assert model.calls == 0


def test_wrong_result_guard_id_blocks():
    result = run({"injection": FakeGuard(wrong_id=True)}, llm=FakeLLM())
    assert result.reason == "guard_error"
    assert result.guard_results[0].reason == "invalid guard response"
    assert not result.llm_called


def test_second_control_error_stops_before_model():
    injection = FakeGuard("injection")
    privacy = FakeGuard("privacy", verdict="error")
    model = FakeLLM()
    result = run(
        {"injection": injection, "privacy": privacy},
        proposal=("privacy",), llm=model
    )
    assert result.status == "blocked"
    assert result.attempted_guards == ("injection", "privacy")
    assert injection.calls == 1 and privacy.calls == 1
    assert model.calls == 0


def test_no_llm_registered_reports_ready_without_call():
    result = run({"injection": FakeGuard()})
    assert result.status == "ready_for_model"
    assert result.llm_called is False
    assert result.model_output is None


def test_router_exception_blocks_before_guard():
    guard = FakeGuard()
    model = FakeLLM()
    result = run({"injection": guard}, router_fails=True, llm=model)
    assert result.status == "blocked"
    assert result.reason == "router_error"
    assert guard.calls == 0 and model.calls == 0


def test_provider_error_is_not_reported_as_success():
    model = FakeLLM(fails=True)
    checker = RecordingPassOutputChecker()
    result = run({"injection": FakeGuard()}, llm=model, output_checker=checker)
    assert result.status == "blocked"
    assert result.reason == "llm_error"
    assert result.llm_called is True
    assert model.calls == 1
    assert result.model_output is None
    assert checker.outputs == []


def test_executing_blocked_route_never_runs_guard():
    from guardhop.core.models import GuardInput

    guard = FakeGuard()
    executor = GuardExecutor({"injection": guard})
    decision = RouteDecision(
        proposed_guards=[], required_guards=["injection"],
        selected_guards=["injection"], action="block",
    )
    report = asyncio.run(executor.execute(decision, GuardInput(prompt="test")))
    assert report.action == "block"
    assert report.attempted_guards == ()
    assert guard.calls == 0


def test_missing_guard_is_not_logged_as_attempted():
    executor = GuardExecutor({})
    decision = RouteDecision(
        proposed_guards=["privacy"], required_guards=[], selected_guards=["privacy"],
        action="continue",
    )
    report = asyncio.run(executor.execute(decision, GuardInput(prompt="test")))
    assert report.action == "block"
    assert report.reason == "missing_guard"
    assert report.attempted_guards == ()
    assert report.results == ()


@pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan")])
def test_timeout_configuration_must_be_positive_and_finite(timeout):
    with pytest.raises(ValueError):
        GuardExecutor({}, timeout_seconds=timeout)


def test_broken_policy_blocks_before_model(monkeypatch):
    from guardhop.safety_floor import runtime_policy

    def bad_loader():
        raise PolicyConfigurationError("missing configuration")

    monkeypatch.setattr(runtime_policy, "load_policies", bad_loader)
    model = FakeLLM()
    result = run({"injection": FakeGuard()}, llm=model)
    assert result.status == "blocked"
    assert result.reason == "policy_configuration_error"
    assert model.calls == 0
