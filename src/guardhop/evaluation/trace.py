"""Versioned, metadata-only projection of a guarded-pipeline outcome.

This module does not run guards, call providers, persist records or decide
whether a request is safe. It deliberately omits free-text diagnostics.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from guardhop.core.models import GuardName, GuardVerdict

if TYPE_CHECKING:
    from guardhop.core.pipeline import PipelineOutcome


DurationMs = Annotated[float, Field(ge=0, allow_inf_nan=False)]
AuditCategory = Literal[
    "completed", "preflight_ready", "policy_block", "input_guard_block",
    "provider_refusal", "input_limit", "output_block", "timeout",
    "operational_error", "unclassified",
]


class AuditReason(StrEnum):
    CONTEXT_MISMATCH = "trusted_context_content_mismatch"
    ROUTER_ERROR = "router_error"
    POLICY_CONFIGURATION_ERROR = "policy_configuration_error"
    POLICY_DECISION_ERROR = "policy_decision_error"
    POLICY_BLOCK = "policy_block"
    MISSING_GUARD = "missing_guard"
    GUARD_BLOCK = "guard_block"
    GUARD_ERROR = "guard_error"
    GUARD_TIMEOUT = "guard_timeout"
    PREFLIGHT_READY = "guard_execution_passed_no_model"
    CHECKER_NOT_CONFIGURED = "output_checker_not_configured"
    INVALID_MODEL_RESPONSE = "llm_invalid_response"
    PROVIDER_REFUSAL = "llm_provider_refusal"
    INPUT_TOO_LARGE = "llm_input_too_large"
    MODEL_ERROR = "llm_error"
    OUTPUT_BLOCK = "output_check_blocked"
    OUTPUT_TIMEOUT = "output_check_timeout"
    OUTPUT_ERROR = "output_check_error"
    OUTPUT_PASS = "output_check_passed"
    UNKNOWN = "unknown_outcome"


# Explicit allowlist: never pass through an unfamiliar diagnostic string.
_CATEGORIES: dict[AuditReason, AuditCategory] = {
    AuditReason.CONTEXT_MISMATCH: "operational_error",
    AuditReason.ROUTER_ERROR: "operational_error",
    AuditReason.POLICY_CONFIGURATION_ERROR: "operational_error",
    AuditReason.POLICY_DECISION_ERROR: "operational_error",
    AuditReason.POLICY_BLOCK: "policy_block",
    AuditReason.MISSING_GUARD: "operational_error",
    AuditReason.GUARD_BLOCK: "input_guard_block",
    AuditReason.GUARD_ERROR: "operational_error",
    AuditReason.GUARD_TIMEOUT: "timeout",
    AuditReason.PREFLIGHT_READY: "preflight_ready",
    AuditReason.CHECKER_NOT_CONFIGURED: "operational_error",
    AuditReason.INVALID_MODEL_RESPONSE: "operational_error",
    AuditReason.PROVIDER_REFUSAL: "provider_refusal",
    AuditReason.INPUT_TOO_LARGE: "input_limit",
    AuditReason.MODEL_ERROR: "operational_error",
    AuditReason.OUTPUT_BLOCK: "output_block",
    AuditReason.OUTPUT_TIMEOUT: "timeout",
    AuditReason.OUTPUT_ERROR: "operational_error",
    AuditReason.OUTPUT_PASS: "completed",
    AuditReason.UNKNOWN: "unclassified",
}

_OUTPUT_VERDICTS = {
    AuditReason.OUTPUT_PASS: GuardVerdict.PASS,
    AuditReason.OUTPUT_BLOCK: GuardVerdict.BLOCK,
    AuditReason.OUTPUT_TIMEOUT: GuardVerdict.TIMEOUT,
    AuditReason.OUTPUT_ERROR: GuardVerdict.ERROR,
}


class AuditGuardResult(BaseModel):
    """Executor-reported verdict and duration, without free-text reasons."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    guard: GuardName
    verdict: GuardVerdict
    duration_ms: DurationMs


class AuditRecord(BaseModel):
    """Final observation, not a live event stream or a security decision."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1] = 1
    trace_id: UUID
    pipeline_duration_ms: DurationMs
    pipeline_status: Literal["blocked", "ready_for_model", "completed"]
    reason_code: AuditReason
    category: AuditCategory
    proposed_guards: tuple[GuardName, ...] | None
    required_guards: tuple[GuardName, ...] | None
    selected_guards: tuple[GuardName, ...] | None
    policy_action: Literal["continue", "block"] | None
    attempted_guards: tuple[GuardName, ...]
    guard_results: tuple[AuditGuardResult, ...]
    adapter_invoked: bool
    output_checker_verdict: GuardVerdict | None


def make_audit_record(
    outcome: PipelineOutcome, *, trace_id: UUID, pipeline_duration_ms: float,
) -> AuditRecord:
    """Project a trusted internal outcome; the caller measures elapsed time.

    An adapter invocation does not establish that provider inference occurred.
    None denotes an unavailable stage observation; an empty tuple denotes a
    known empty route. No stage duration is inferred from the final outcome.
    """
    try:
        reason = AuditReason(outcome.reason)
    except (ValueError, TypeError):
        reason = AuditReason.UNKNOWN

    proposal = outcome.proposal
    decision = outcome.decision
    return AuditRecord(
        trace_id=trace_id,
        pipeline_duration_ms=pipeline_duration_ms,
        pipeline_status=outcome.status,
        reason_code=reason,
        category=_CATEGORIES[reason],
        proposed_guards=tuple(proposal.guards) if proposal is not None else None,
        required_guards=tuple(decision.required_guards) if decision is not None else None,
        selected_guards=tuple(decision.selected_guards) if decision is not None else None,
        policy_action=decision.action if decision is not None else None,
        attempted_guards=outcome.attempted_guards,
        guard_results=tuple(
            AuditGuardResult(guard=result.guard, verdict=result.verdict, duration_ms=result.duration_ms)
            for result in outcome.guard_results
        ),
        adapter_invoked=outcome.llm_called,
        output_checker_verdict=_OUTPUT_VERDICTS.get(reason),
    )
