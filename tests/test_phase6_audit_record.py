"""Metadata-only projection of observed guarded-pipeline outcomes."""

from uuid import UUID

import pytest
from pydantic import ValidationError

from guardhop.core.models import GuardResult, GuardVerdict, RouteDecision, RouteProposal
from guardhop.core.pipeline import PipelineOutcome
from guardhop.evaluation.trace import AuditRecord, make_audit_record


TRACE_ID = UUID("00000000-0000-4000-8000-000000000088")


def project(outcome, duration=12.5):
    return make_audit_record(
        outcome, trace_id=TRACE_ID, pipeline_duration_ms=duration,
    )


def test_audit_record_keeps_policy_adjustment_and_short_circuit_separate():
    proposal = RouteProposal(guards=["privacy"])
    decision = RouteDecision(
        proposed_guards=["privacy"], required_guards=["injection"],
        selected_guards=["injection", "privacy"], action="continue",
    )
    result = GuardResult(
        guard="injection", verdict=GuardVerdict.BLOCK, duration_ms=2.5,
        reason="synthetic private diagnostic that must not be logged",
    )
    record = project(PipelineOutcome(
        status="blocked", reason="guard_block", proposal=proposal, decision=decision,
        attempted_guards=("injection",), guard_results=(result,),
    ))
    assert record.schema_version == 1
    assert record.trace_id == TRACE_ID
    assert record.proposed_guards == ("privacy",)
    assert record.required_guards == ("injection",)
    assert record.selected_guards == ("injection", "privacy")
    assert record.policy_action == "continue"
    assert record.attempted_guards == ("injection",)
    assert len(record.guard_results) == 1
    assert record.guard_results[0].guard == "injection"
    assert record.guard_results[0].verdict is GuardVerdict.BLOCK
    assert record.guard_results[0].duration_ms == 2.5
    assert record.category == "input_guard_block"
    assert record.adapter_invoked is False
    assert record.output_checker_verdict is None
    assert record.pipeline_duration_ms == 12.5
    # The skipped privacy guard has no invented verdict or duration.
    raw = record.model_dump_json()
    assert "private diagnostic" not in raw
    assert "reason" not in record.model_dump()["guard_results"][0]
    assert AuditRecord.model_validate_json(raw) == record
    proposal.guards.clear()
    decision.selected_guards.clear()
    assert record.proposed_guards == ("privacy",)
    assert record.selected_guards == ("injection", "privacy")


def test_missing_route_is_not_an_empty_route():
    failed = project(PipelineOutcome(status="blocked", reason="router_error"))
    assert failed.proposed_guards is None
    assert failed.required_guards is None
    assert failed.selected_guards is None
    assert failed.policy_action is None
    empty = project(PipelineOutcome(
        status="ready_for_model", reason="guard_execution_passed_no_model",
        proposal=RouteProposal(), decision=RouteDecision(
            proposed_guards=[], required_guards=[], selected_guards=[], action="continue",
        ),
    ))
    assert empty.proposed_guards == ()
    assert empty.required_guards == ()
    assert empty.selected_guards == ()
    assert empty.category == "preflight_ready"
    assert empty.adapter_invoked is False
    assert empty.output_checker_verdict is None


@pytest.mark.parametrize("reason, category, verdict", [
    ("trusted_context_content_mismatch", "operational_error", None),
    ("router_error", "operational_error", None),
    ("policy_configuration_error", "operational_error", None),
    ("policy_decision_error", "operational_error", None),
    ("policy_block", "policy_block", None),
    ("missing_guard", "operational_error", None),
    ("guard_block", "input_guard_block", None),
    ("guard_error", "operational_error", None),
    ("guard_timeout", "timeout", None),
    ("output_checker_not_configured", "operational_error", None),
    ("llm_invalid_response", "operational_error", None),
    ("llm_provider_refusal", "provider_refusal", None),
    ("llm_input_too_large", "input_limit", None),
    ("llm_error", "operational_error", None),
    ("output_check_blocked", "output_block", GuardVerdict.BLOCK),
    ("output_check_timeout", "timeout", GuardVerdict.TIMEOUT),
    ("output_check_error", "operational_error", GuardVerdict.ERROR),
])
def test_terminal_block_reasons_are_not_all_security_detections(reason, category, verdict):
    adapter_invoked = reason.startswith("llm_") or reason.startswith("output_check_")
    record = project(PipelineOutcome(
        status="blocked", reason=reason, llm_called=adapter_invoked,
    ))
    assert record.pipeline_status == "blocked"
    assert record.reason_code == reason
    assert record.category == category
    assert record.output_checker_verdict == verdict
    assert record.adapter_invoked is adapter_invoked


def test_completed_candidate_is_never_serialized():
    record = project(PipelineOutcome(
        status="completed", reason="output_check_passed", llm_called=True,
        model_output="synthetic-candidate-marker",
    ))
    assert record.category == "completed"
    assert record.adapter_invoked is True
    assert record.output_checker_verdict is GuardVerdict.PASS
    assert "synthetic-candidate-marker" not in record.model_dump_json()
    assert "model_output" not in record.model_dump()


def test_unknown_reason_is_classified_without_copying_text():
    record = project(PipelineOutcome(status="blocked", reason="unknown private marker"))
    assert record.category == "unclassified"
    assert record.reason_code == "unknown_outcome"
    assert record.output_checker_verdict is None
    assert "unknown private marker" not in record.model_dump_json()


@pytest.mark.parametrize("value", [-1, float("nan"), float("inf"), -float("inf")])
def test_invalid_duration_is_rejected(value):
    with pytest.raises(ValidationError):
        project(PipelineOutcome(status="blocked", reason="router_error"), duration=value)


def test_unknown_fields_are_rejected_by_audit_schema():
    record = project(PipelineOutcome(status="blocked", reason="router_error"))
    with pytest.raises(ValidationError):
        AuditRecord.model_validate({**record.model_dump(), "prompt": "synthetic"})
