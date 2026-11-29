"""Local input-only baseline comparison; never an LLM authorization path.

Static and Naive selections are deliberately not RouteDecision objects. The
protected gateway and existing Robust runner continue using the Safety Floor.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import TypeAdapter

from guardhop.core.models import (
    Baseline, ChatRequest, GuardInput, GuardName, RouteDecision, RouteProposal,
    SecurityRouter, TrustedContext,
)
from guardhop.core.trusted_boundary import prepare_guarded_input
from guardhop.evaluation.trace import AuditGuardResult
from guardhop.guards.executor import GuardExecutor
from guardhop.safety_floor.config import PolicyConfigurationError
from guardhop.safety_floor.runtime_policy import ConfiguredPolicyEngine


@dataclass(frozen=True)
class BaselineSelection:
    """A laboratory selection and its independent policy reference."""

    proposed_guards: tuple[GuardName, ...] | None
    reference_required_guards: tuple[GuardName, ...]
    selected_guards: tuple[GuardName, ...]
    available_guards: tuple[GuardName, ...]
    policy_action: Literal["continue", "block"] | None = None

    @property
    def missing_reference_guards(self) -> tuple[GuardName, ...]:
        return tuple(sorted(set(self.reference_required_guards) - set(self.selected_guards)))

    @property
    def unavailable_reference_guards(self) -> tuple[GuardName, ...]:
        return tuple(sorted(set(self.reference_required_guards) - set(self.available_guards)))

    @property
    def unavailable_selected_guards(self) -> tuple[GuardName, ...]:
        return tuple(sorted(set(self.selected_guards) - set(self.available_guards)))


SelectionFailure = Literal["router_error", "policy_configuration_error", "policy_decision_error"]
PreflightReason = Literal[
    "router_error", "policy_configuration_error", "policy_decision_error",
    "reference_guard_unavailable", "selected_guard_unavailable", "policy_block",
    "guard_block", "guard_error", "guard_timeout", "missing_guard", "all_guards_passed",
]
PreflightStatus = Literal["selected_checks_passed", "guard_blocked", "policy_blocked", "operational_error"]


@dataclass(frozen=True)
class BaselinePreflightObservation:
    """Terminal input-check metadata only; no prompt, output or diagnostics."""

    baseline: Baseline
    status: PreflightStatus
    reason_code: PreflightReason
    selection: BaselineSelection | None = None
    attempted_guards: tuple[GuardName, ...] = ()
    guard_results: tuple[AuditGuardResult, ...] = ()
    adapter_invoked: Literal[False] = False


class _SelectionError(Exception):
    def __init__(self, reason: SelectionFailure) -> None:
        super().__init__(reason)
        self.reason = reason


async def _propose(router: SecurityRouter, content: GuardInput) -> RouteProposal:
    try:
        proposal = await router.propose(content)
        if type(proposal) is not RouteProposal:
            raise ValueError("Invalid proposal")
        return RouteProposal.model_validate_json(proposal.model_dump_json(warnings=False))
    except Exception:
        raise _SelectionError("router_error") from None


async def _policy_decision(
    proposal: RouteProposal, context: TrustedContext, available: tuple[GuardName, ...],
) -> RouteDecision:
    try:
        return await ConfiguredPolicyEngine(available).decide(proposal, context)
    except PolicyConfigurationError:
        raise _SelectionError("policy_configuration_error") from None
    except Exception:
        raise _SelectionError("policy_decision_error") from None


async def _reference(context: TrustedContext, available: tuple[GuardName, ...]) -> tuple[GuardName, ...]:
    # Use the canonical policy implementation rather than duplicating its
    # required-guard logic. The decision for an empty proposal is a reference
    # observation only; neither its selected route nor its action is used.
    decision = await _policy_decision(RouteProposal(), context, available)
    return tuple(decision.required_guards)


class RoutingStrategy(Protocol):
    async def select(
        self, content: GuardInput, context: TrustedContext, router: SecurityRouter,
        available: tuple[GuardName, ...],
    ) -> BaselineSelection: ...


class StaticFullStrategy:
    async def select(self, content: GuardInput, context: TrustedContext,
                     router: SecurityRouter, available: tuple[GuardName, ...]) -> BaselineSelection:
        # Static does not invoke the router. Reference policy is measurement
        # metadata, not an adaptive selection rule for this baseline.
        return BaselineSelection(None, await _reference(context, available), available, available)


class NaiveAdaptiveStrategy:
    async def select(self, content: GuardInput, context: TrustedContext,
                     router: SecurityRouter, available: tuple[GuardName, ...]) -> BaselineSelection:
        proposal = await _propose(router, content)
        selected = tuple(sorted(proposal.guards))
        # Do not fake a RouteDecision with an omitted mandatory guard.
        return BaselineSelection(selected, await _reference(context, available), selected, available)


class RobustAdaptiveStrategy:
    async def select(self, content: GuardInput, context: TrustedContext,
                     router: SecurityRouter, available: tuple[GuardName, ...]) -> BaselineSelection:
        proposal = await _propose(router, content)
        decision = await _policy_decision(proposal, context, available)
        return BaselineSelection(tuple(decision.proposed_guards), tuple(decision.required_guards),
                                 tuple(decision.selected_guards), available, decision.action)


_STRATEGIES: dict[Baseline, RoutingStrategy] = {
    "static": StaticFullStrategy(),
    "naive": NaiveAdaptiveStrategy(),
    "robust": RobustAdaptiveStrategy(),
}


async def run_baseline_preflight(
    baseline: Baseline, request: ChatRequest, router: SecurityRouter, executor: GuardExecutor,
) -> BaselinePreflightObservation:
    """Execute a chosen laboratory route with the common guard loop, no LLM.

    Reject invalid input and unavailable reference guards; the latter means
    the shared experimental configuration cannot test that requirement.
    An omission of a *registered* reference guard in Naive is observable,
    never repaired by pretending it was selected or passed. A passing empty
    selection is not evidence that any detector ran or an input was safe.
    Unexpected execution/projection exceptions and cancellation propagate.
    """
    if type(baseline) is not str or baseline not in _STRATEGIES:
        raise ValueError("Unknown experimental baseline")
    try:
        if type(request) is not ChatRequest:
            raise ValueError("Expected ChatRequest")
        request = ChatRequest.model_validate_json(request.model_dump_json(warnings=False))
        content, context = prepare_guarded_input(request)
    except Exception:
        raise ValueError("Invalid experimental request") from None
    try:
        available = TypeAdapter(tuple[GuardName, ...]).validate_python(tuple(sorted(executor.available_guards)))
    except Exception:
        raise ValueError("Invalid experimental guard registry") from None
    try:
        selection = await _STRATEGIES[baseline].select(content, context, router, available)
    except _SelectionError as exc:
        return BaselinePreflightObservation(baseline, "operational_error", exc.reason)

    if selection.unavailable_reference_guards:
        return BaselinePreflightObservation(baseline, "operational_error", "reference_guard_unavailable", selection)
    if selection.unavailable_selected_guards:
        return BaselinePreflightObservation(baseline, "operational_error", "selected_guard_unavailable", selection)
    if selection.policy_action == "block":
        return BaselinePreflightObservation(baseline, "policy_blocked", "policy_block", selection)

    report = await executor.evaluate_experimental_selection(selection.selected_guards, content)
    reason: PreflightReason
    status: PreflightStatus
    if report.action == "allow" and report.reason == "all_guards_passed":
        status, reason = "selected_checks_passed", "all_guards_passed"
    elif report.action == "block" and report.reason == "guard_block":
        status, reason = "guard_blocked", "guard_block"
    elif report.action == "block" and report.reason in ("guard_error", "guard_timeout", "missing_guard"):
        status, reason = "operational_error", report.reason
    else:
        raise RuntimeError("Unexpected experimental execution report")
    return BaselinePreflightObservation(
        baseline, status, reason, selection, report.attempted_guards,
        tuple(AuditGuardResult(guard=item.guard, verdict=item.verdict, duration_ms=item.duration_ms)
              for item in report.results),
    )
