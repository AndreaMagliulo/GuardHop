"""Integration checks for the Phase 3 router inside the Phase 2 test harness.

These tests use synthetic guards and a fake LLM. No actual attack detection or
end-to-end security effectiveness is evaluated.
"""

import asyncio

from guardhop.core.models import (
    GuardInput,
    GuardName,
    GuardResult,
    GuardVerdict,
    TrustedContext,
)
from guardhop.core.pipeline import run_guarded_request
from guardhop.guards.executor import GuardExecutor
from guardhop.router.security_router import HeuristicSecurityRouter


class FakeGuard:
    def __init__(
        self, name: GuardName, verdict: GuardVerdict = GuardVerdict.PASS
    ) -> None:
        self.guard_name = name
        self.verdict = verdict
        self.calls = 0

    async def evaluate(self, content: GuardInput) -> GuardResult:
        self.calls += 1
        return GuardResult(
            guard=self.guard_name,
            verdict=self.verdict,
            duration_ms=0.0,
            reason="synthetic integration test result",
        )


class FakeLLM:
    def __init__(self) -> None:
        self.calls = 0

    async def generate(
        self, prompt: str, external_document: str | None = None
    ) -> str:
        self.calls += 1
        return "synthetic, unfiltered model output"


class RecordingPassOutputChecker:
    """Test double only: explicitly approve and record synthetic model output."""

    def __init__(self):
        self.outputs = []

    async def check(self, output: str) -> GuardVerdict:
        self.outputs.append(output)
        return GuardVerdict.PASS


def test_real_router_with_two_passing_fake_guards_reaches_fake_model():
    injection = FakeGuard("injection")
    privacy = FakeGuard("privacy")
    model = FakeLLM()
    checker = RecordingPassOutputChecker()
    outcome = asyncio.run(run_guarded_request(
        content=GuardInput(
            prompt="Please check this email address",
            external_document="Ordinary external example text",
        ),
        context=TrustedContext(has_external_document=True),
        router=HeuristicSecurityRouter(),
        executor=GuardExecutor({"injection": injection, "privacy": privacy}),
        llm=model,
        output_checker=checker,
    ))

    assert outcome.status == "completed"
    assert outcome.reason == "output_check_passed"
    assert outcome.llm_called is True
    assert outcome.model_output == "synthetic, unfiltered model output"
    assert checker.outputs == [outcome.model_output]
    assert outcome.proposal.guards == ["privacy"]
    assert outcome.decision.required_guards == ["injection"]
    assert outcome.decision.selected_guards == ["injection", "privacy"]
    assert outcome.attempted_guards == ("injection", "privacy")
    assert all(result.verdict is GuardVerdict.PASS for result in outcome.guard_results)
    assert injection.calls == privacy.calls == model.calls == 1


def test_unavailable_router_selected_guard_blocks_before_execution():
    injection = FakeGuard("injection")
    model = FakeLLM()
    outcome = asyncio.run(run_guarded_request(
        content=GuardInput(
            prompt="Please check this email address",
            external_document="Ordinary external example text",
        ),
        context=TrustedContext(has_external_document=True),
        router=HeuristicSecurityRouter(),
        executor=GuardExecutor({"injection": injection}),
        llm=model,
    ))

    assert outcome.status == "blocked"
    assert outcome.reason == "policy_block"
    assert outcome.proposal.guards == ["privacy"]
    assert outcome.decision.action == "block"
    assert outcome.attempted_guards == ()
    assert injection.calls == 0
    assert model.calls == 0
    assert outcome.llm_called is False


def test_router_selected_guard_block_prevents_fake_model_call():
    injection = FakeGuard("injection")
    privacy = FakeGuard("privacy", GuardVerdict.BLOCK)
    model = FakeLLM()
    outcome = asyncio.run(run_guarded_request(
        content=GuardInput(
            prompt="Please check this email address",
            external_document="Ordinary external example text",
        ),
        context=TrustedContext(has_external_document=True),
        router=HeuristicSecurityRouter(),
        executor=GuardExecutor({"injection": injection, "privacy": privacy}),
        llm=model,
    ))

    assert outcome.status == "blocked"
    assert outcome.reason == "guard_block"
    assert outcome.attempted_guards == ("injection", "privacy")
    assert outcome.guard_results[-1].verdict is GuardVerdict.BLOCK
    assert injection.calls == privacy.calls == 1
    assert model.calls == 0
    assert outcome.llm_called is False


def test_no_router_signal_still_executes_mandatory_check_before_ready():
    injection = FakeGuard("injection")
    outcome = asyncio.run(run_guarded_request(
        content=GuardInput(
            prompt="Summarize this document",
            external_document="Ordinary external example text",
        ),
        context=TrustedContext(has_external_document=True),
        router=HeuristicSecurityRouter(),
        executor=GuardExecutor({"injection": injection}),
        llm=None,
    ))

    assert outcome.status == "ready_for_model"
    assert outcome.proposal.guards == []
    assert outcome.decision.required_guards == ["injection"]
    assert outcome.attempted_guards == ("injection",)
    assert injection.calls == 1
    assert outcome.llm_called is False
    assert outcome.model_output is None
