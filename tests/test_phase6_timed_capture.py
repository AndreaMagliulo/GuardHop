"""Exercise the guarded pipeline through the internal telemetry capture seam."""

import asyncio
import math

import pytest
from pydantic import ValidationError

from guardhop.core.models import GuardInput, GuardResult, GuardVerdict, RouteProposal, TrustedContext
from guardhop.evaluation import capture
from guardhop.evaluation.trace import AuditRecord
from guardhop.guards.executor import GuardExecutor
from guardhop.llm.client import ProviderInputTooLarge, ProviderRefusal
from guardhop.output_check.checker import PatternOutputChecker
from guardhop.router.security_router import HeuristicSecurityRouter


CONTENT = GuardInput(
    prompt="Synthetic request marker",
    external_document="Synthetic attached document marker",
)
CONTEXT = TrustedContext(has_external_document=True)
ANSWER = "Synthetic approved response marker"


class Router:
    def __init__(self, events, proposal=("privacy",), error=None):
        self.events = events
        self.proposal = proposal
        self.error = error

    async def propose(self, content):
        self.events.append("router")
        assert content == CONTENT
        if self.error is not None:
            raise self.error
        return RouteProposal(guards=list(self.proposal))


class Guard:
    def __init__(self, events, name, verdict=GuardVerdict.PASS, error=None):
        self.events = events
        self.guard_name = name
        self.verdict = verdict
        self.error = error

    async def evaluate(self, content):
        self.events.append(self.guard_name)
        assert content == CONTENT
        if self.error is not None:
            raise self.error
        return GuardResult(
            guard=self.guard_name, verdict=self.verdict, duration_ms=0.0,
            reason="Synthetic diagnostic marker",
        )


class Model:
    def __init__(self, events, answer=ANSWER, error=None):
        self.events = events
        self.answer = answer
        self.error = error

    async def generate(self, prompt, external_document=None):
        self.events.append("adapter")
        assert prompt == CONTENT.prompt
        assert external_document == CONTENT.external_document
        if self.error is not None:
            raise self.error
        return self.answer


class Checker:
    def __init__(self, events, verdict=GuardVerdict.PASS, error=None):
        self.events = events
        self.verdict = verdict
        self.error = error

    async def check(self, output):
        self.events.append("checker")
        assert output == ANSWER
        if self.error is not None:
            raise self.error
        return self.verdict


def run(router, executor, model=None, checker=None, context=CONTEXT):
    return asyncio.run(capture.capture_guarded_request(
        CONTENT, context, router, executor, model, output_checker=checker,
    ))


def test_capture_measures_one_pipeline_call_and_preserves_output(monkeypatch):
    events = []
    readings = iter([1_000_000_000, 1_023_500_000])

    def clock():
        events.append("clock")
        return next(readings)

    monkeypatch.setattr(capture, "perf_counter_ns", clock)
    outcome, record = run(
        Router(events), GuardExecutor({
            "injection": Guard(events, "injection"),
            "privacy": Guard(events, "privacy"),
        }), Model(events), Checker(events),
    )
    assert events == ["clock", "router", "injection", "privacy", "adapter", "checker", "clock"]
    assert outcome.status == "completed"
    assert outcome.model_output == ANSWER
    assert record.pipeline_duration_ms == 23.5
    assert record.trace_id.version == 4
    assert record.proposed_guards == ("privacy",)
    assert record.required_guards == ("injection",)
    assert record.selected_guards == ("injection", "privacy")
    assert record.attempted_guards == ("injection", "privacy")
    assert [r.verdict for r in record.guard_results] == [GuardVerdict.PASS, GuardVerdict.PASS]
    assert record.adapter_invoked is True
    assert record.output_checker_verdict is GuardVerdict.PASS
    assert record.category == "completed"
    serialized = record.model_dump_json()
    for private in [CONTENT.prompt, CONTENT.external_document, ANSWER, "Synthetic diagnostic marker"]:
        assert private not in serialized
    assert AuditRecord.model_validate_json(serialized) == record


@pytest.mark.parametrize("verdict,error,reason,category", [
    (GuardVerdict.BLOCK, None, "guard_block", "input_guard_block"),
    (GuardVerdict.PASS, RuntimeError("Synthetic private exception marker"), "guard_error", "operational_error"),
    (GuardVerdict.PASS, TimeoutError("Synthetic timeout marker"), "guard_timeout", "timeout"),
])
def test_input_failure_preserves_short_circuit(verdict, error, reason, category):
    events = []
    outcome, record = run(
        Router(events), GuardExecutor({
            "injection": Guard(events, "injection", verdict, error),
            "privacy": Guard(events, "privacy"),
        }), Model(events), Checker(events),
    )
    assert events == ["router", "injection"]
    assert outcome.status == "blocked"
    assert outcome.model_output is None
    assert record.reason_code == reason
    assert record.category == category
    assert record.selected_guards == ("injection", "privacy")
    assert record.attempted_guards == ("injection",)
    assert len(record.guard_results) == 1
    assert record.guard_results[0].guard == "injection"
    assert record.adapter_invoked is False
    assert record.output_checker_verdict is None
    assert "marker" not in record.model_dump_json()
    assert math.isfinite(record.pipeline_duration_ms) and record.pipeline_duration_ms >= 0


def test_missing_required_guard_blocks_before_any_execution():
    events = []
    outcome, record = run(
        Router(events), GuardExecutor({"privacy": Guard(events, "privacy")}),
        Model(events), Checker(events),
    )
    assert events == ["router"]
    assert outcome.reason == "policy_block"
    assert record.policy_action == "block"
    assert record.required_guards == ("injection",)
    assert record.selected_guards == ("injection", "privacy")
    assert record.attempted_guards == ()
    assert record.guard_results == ()
    assert not record.adapter_invoked


def test_context_mismatch_never_reaches_router():
    events = []
    outcome, record = run(Router(events), GuardExecutor({}), context=TrustedContext())
    assert events == []
    assert outcome.reason == "trusted_context_content_mismatch"
    assert record.category == "operational_error"
    assert record.proposed_guards is None
    assert record.selected_guards is None
    assert record.attempted_guards == ()
    assert not record.adapter_invoked


def test_router_failure_is_not_an_empty_proposal():
    events = []
    outcome, record = run(
        Router(events, error=RuntimeError("Synthetic diagnostic marker")), GuardExecutor({}),
    )
    assert events == ["router"]
    assert outcome.reason == "router_error"
    assert record.proposed_guards is None
    assert record.selected_guards is None
    assert record.category == "operational_error"
    assert not record.adapter_invoked


@pytest.mark.parametrize("error,answer,reason,category", [
    (ProviderRefusal("Synthetic provider message"), ANSWER, "llm_provider_refusal", "provider_refusal"),
    (ProviderInputTooLarge("Synthetic budget message"), ANSWER, "llm_input_too_large", "input_limit"),
    (RuntimeError("Synthetic transport message"), ANSWER, "llm_error", "operational_error"),
    (None, None, "llm_invalid_response", "operational_error"),
])
def test_adapter_failures_are_distinct_from_guard_blocks(error, answer, reason, category):
    events = []
    outcome, record = run(
        Router(events, ()), GuardExecutor({"injection": Guard(events, "injection")}),
        Model(events, answer, error), Checker(events),
    )
    assert events == ["router", "injection", "adapter"]
    assert outcome.status == "blocked"
    assert outcome.model_output is None
    assert record.reason_code == reason
    assert record.category == category
    assert record.guard_results[0].verdict is GuardVerdict.PASS
    assert record.adapter_invoked is True
    assert record.output_checker_verdict is None
    assert "Synthetic" not in record.model_dump_json()


@pytest.mark.parametrize("verdict,error,expected,category", [
    (GuardVerdict.BLOCK, None, GuardVerdict.BLOCK, "output_block"),
    (GuardVerdict.PASS, TimeoutError("Synthetic checker message"), GuardVerdict.TIMEOUT, "timeout"),
    (GuardVerdict.PASS, RuntimeError("Synthetic checker message"), GuardVerdict.ERROR, "operational_error"),
])
def test_output_failure_never_releases_candidate(verdict, error, expected, category):
    events = []
    outcome, record = run(
        Router(events, ()), GuardExecutor({"injection": Guard(events, "injection")}),
        Model(events), Checker(events, verdict, error),
    )
    assert events == ["router", "injection", "adapter", "checker"]
    assert outcome.status == "blocked"
    assert outcome.model_output is None
    assert record.adapter_invoked
    assert record.output_checker_verdict is expected
    assert record.category == category
    assert ANSWER not in record.model_dump_json()


def test_preflight_captures_only_the_input_path_and_fresh_trace_ids():
    events = []
    executor = GuardExecutor({"injection": Guard(events, "injection")})
    router = Router(events, ())
    first_outcome, first = run(router, executor)
    second_outcome, second = run(router, executor)
    assert events == ["router", "injection", "router", "injection"]
    assert first_outcome.status == second_outcome.status == "ready_for_model"
    assert first.trace_id != second.trace_id
    for record in [first, second]:
        assert record.category == "preflight_ready"
        assert record.proposed_guards == ()
        assert record.required_guards == ("injection",)
        assert not record.adapter_invoked
        assert record.output_checker_verdict is None
        assert math.isfinite(record.pipeline_duration_ms)
        assert record.pipeline_duration_ms >= 0


def test_missing_checker_blocks_before_adapter():
    events = []
    outcome, record = run(
        Router(events, ()), GuardExecutor({"injection": Guard(events, "injection")}), Model(events),
    )
    assert events == ["router", "injection"]
    assert outcome.reason == "output_checker_not_configured"
    assert record.category == "operational_error"
    assert not record.adapter_invoked
    assert record.output_checker_verdict is None


def test_real_heuristic_and_pattern_checker_with_fake_inference():
    events = []
    outcome, record = run(
        HeuristicSecurityRouter(), GuardExecutor({"injection": Guard(events, "injection")}),
        Model(events, "example@example.invalid"), PatternOutputChecker(),
    )
    assert events == ["injection", "adapter"]
    assert outcome.reason == "output_check_blocked"
    assert outcome.model_output is None
    assert record.proposed_guards == ()
    assert record.required_guards == ("injection",)
    assert record.output_checker_verdict is GuardVerdict.BLOCK
    assert record.category == "output_block"
    assert "example@example.invalid" not in record.model_dump_json()


def test_cancellation_propagates_without_fabricated_record():
    events = []
    with pytest.raises(asyncio.CancelledError):
        run(Router(events, error=asyncio.CancelledError()), GuardExecutor({}))
    assert events == ["router"]


def test_unexpected_executor_error_propagates_without_fabricated_record():
    class BrokenExecutor(GuardExecutor):
        async def execute(self, decision, content):
            raise RuntimeError("Synthetic executor failure")

    with pytest.raises(RuntimeError, match="Synthetic executor failure"):
        run(Router([], ()), BrokenExecutor({"injection": Guard([], "injection")}))


def test_invalid_observed_duration_does_not_create_success_record(monkeypatch):
    readings = iter([20_000_000, 10_000_000])
    monkeypatch.setattr(capture, "perf_counter_ns", lambda: next(readings))
    with pytest.raises(ValidationError):
        run(Router([], ()), GuardExecutor({"injection": Guard([], "injection")}))
