"""Versioned terminal observations of input-only laboratory comparisons.

These records describe selected checks; they never authorize generation.
"""

from __future__ import annotations

from time import perf_counter_ns
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, model_validator

from guardhop.core.models import Baseline, ChatRequest, GuardName, GuardVerdict, SecurityRouter
from guardhop.evaluation.strategies import PreflightReason, PreflightStatus, run_baseline_preflight
from guardhop.evaluation.trace import AuditGuardResult, DurationMs
from guardhop.guards.executor import GuardExecutor


COMPARISON_BASELINES: tuple[Baseline, ...] = ("static", "naive", "robust")


class ComparisonSelection(BaseModel):
    """Immutable, metadata-only view of a baseline selection."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    proposed_guards: tuple[GuardName, ...] | None
    reference_required_guards: tuple[GuardName, ...]
    selected_guards: tuple[GuardName, ...]
    available_guards: tuple[GuardName, ...]
    policy_action: Literal["continue", "block"] | None

    @model_validator(mode="after")
    def unique_guards(self) -> ComparisonSelection:
        for names in (self.proposed_guards, self.reference_required_guards,
                      self.selected_guards, self.available_guards):
            if names is not None and len(names) != len(set(names)):
                raise ValueError("Duplicate guard identifiers")
        return self

    @property
    def missing_reference_guards(self) -> tuple[GuardName, ...]:
        return tuple(sorted(set(self.reference_required_guards) - set(self.selected_guards)))

    @property
    def unavailable_reference_guards(self) -> tuple[GuardName, ...]:
        return tuple(sorted(set(self.reference_required_guards) - set(self.available_guards)))

    @property
    def unavailable_selected_guards(self) -> tuple[GuardName, ...]:
        return tuple(sorted(set(self.selected_guards) - set(self.available_guards)))


_SELECTION_FAILURES = {"router_error", "policy_configuration_error", "policy_decision_error"}
_PRE_EXECUTION_FAILURES = {"reference_guard_unavailable", "selected_guard_unavailable", "policy_block"}
_VERDICT_BY_REASON = {"guard_block": GuardVerdict.BLOCK, "guard_error": GuardVerdict.ERROR,
                      "guard_timeout": GuardVerdict.TIMEOUT}


class ComparisonRecord(BaseModel):
    """One measured preflight; a PASS applies only to the selected checks."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1] = 1
    trace_id: UUID
    baseline: Baseline
    preflight_duration_ms: DurationMs
    status: PreflightStatus
    reason_code: PreflightReason
    selection: ComparisonSelection | None
    attempted_guards: tuple[GuardName, ...]
    guard_results: tuple[AuditGuardResult, ...]
    adapter_invoked: Literal[False] = False

    @model_validator(mode="after")
    def consistent_observation(self) -> ComparisonRecord:
        reason = self.reason_code
        expected_status = {"all_guards_passed": "selected_checks_passed", "guard_block": "guard_blocked",
                           "policy_block": "policy_blocked"}.get(reason, "operational_error")
        if self.status != expected_status:
            raise ValueError("Inconsistent preflight status")
        selection = self.selection
        if selection is None:
            if reason not in _SELECTION_FAILURES or self.attempted_guards or self.guard_results:
                raise ValueError("Missing selection for execution observation")
            if self.baseline == "static" and reason == "router_error":
                raise ValueError("Static does not call the router")
            return self
        if reason in _SELECTION_FAILURES:
            raise ValueError("Unexpected selection after selection failure")
        proposed = selection.proposed_guards
        selected = selection.selected_guards
        if self.baseline == "static":
            consistent = (proposed is None and selection.policy_action is None
                          and selected == selection.available_guards)
        elif self.baseline == "naive":
            consistent = (proposed is not None and selection.policy_action is None and selected == proposed)
        else:
            consistent = (proposed is not None and selection.policy_action is not None
                          and set(selected) == set(proposed) | set(selection.reference_required_guards))
        if not consistent or (selection.policy_action == "continue" and selection.unavailable_selected_guards):
            raise ValueError("Inconsistent strategy selection")
        pre_execution_reason = (
            "reference_guard_unavailable" if selection.unavailable_reference_guards else
            "selected_guard_unavailable" if selection.unavailable_selected_guards else
            "policy_block" if selection.policy_action == "block" else None
        )
        if pre_execution_reason is not None:
            if reason != pre_execution_reason or self.attempted_guards or self.guard_results:
                raise ValueError("Inconsistent pre-execution observation")
            return self
        if reason in _PRE_EXECUTION_FAILURES:
            raise ValueError("Unexpected pre-execution reason")
        attempted = self.attempted_guards
        verdicts = tuple(result.verdict for result in self.guard_results)
        if (attempted != selected[:len(attempted)]
                or tuple(result.guard for result in self.guard_results) != attempted):
            raise ValueError("Guard results must match attempted route prefix")
        if reason == "all_guards_passed":
            valid = attempted == selected and all(v is GuardVerdict.PASS for v in verdicts)
        elif reason in _VERDICT_BY_REASON:
            valid = (bool(verdicts) and verdicts[-1] is _VERDICT_BY_REASON[reason]
                     and all(v is GuardVerdict.PASS for v in verdicts[:-1]))
        else:  # missing_guard: the next selected guard was not attempted.
            valid = len(attempted) < len(selected) and all(v is GuardVerdict.PASS for v in verdicts)
        if not valid:
            raise ValueError("Inconsistent terminal guard verdicts")
        return self


async def capture_baseline_preflight(
    baseline: Baseline, request: ChatRequest, router: SecurityRouter, executor: GuardExecutor,
) -> ComparisonRecord:
    """Measure the existing input-only harness once and project its metadata.

    The measured scope includes validation, reference-policy collection,
    routing where applicable, the guard loop and its metadata projection;
    it excludes record validation, database I/O and experiment setup.
    """
    trace_id = uuid4()
    started_ns = perf_counter_ns()
    result = await run_baseline_preflight(baseline, request, router, executor)
    elapsed_ms = (perf_counter_ns() - started_ns) / 1_000_000
    selection = result.selection
    return ComparisonRecord(
        trace_id=trace_id, baseline=result.baseline, preflight_duration_ms=elapsed_ms,
        status=result.status, reason_code=result.reason_code,
        selection=None if selection is None else ComparisonSelection(
            proposed_guards=selection.proposed_guards,
            reference_required_guards=selection.reference_required_guards,
            selected_guards=selection.selected_guards, available_guards=selection.available_guards,
            policy_action=selection.policy_action,
        ), attempted_guards=result.attempted_guards, guard_results=result.guard_results,
        adapter_invoked=result.adapter_invoked,
    )
