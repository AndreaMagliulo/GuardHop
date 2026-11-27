"""Request orchestration.

The public /simulate route remains a planning demo. run_guarded_request is
an *internal* harness to verify policy/guard/LLM ordering with injected
components; no production guard or LLM provider is configured by default.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Literal

from guardhop.core.models import (
    GuardInput, GuardName, GuardResult, GuardVerdict, RouteDecision, RouteProposal,
    SecurityRouter, SimulationRequest, SimulationResult, TrustedContext,
)
from guardhop.guards.executor import GuardExecutor
from guardhop.llm.client import LLMClient, ProviderInputTooLarge, ProviderRefusal
from guardhop.output_check.checker import OutputChecker
from guardhop.safety_floor.config import PolicyConfigurationError
from guardhop.safety_floor.engine import simulate_route
from guardhop.safety_floor.runtime_policy import ConfiguredPolicyEngine


def run_simulation(request: SimulationRequest) -> SimulationResult:
    return simulate_route(request)


@dataclass(frozen=True)
class PipelineOutcome:
    status: Literal["blocked", "ready_for_model", "completed"]
    reason: str
    proposal: RouteProposal | None = None
    decision: RouteDecision | None = None
    attempted_guards: tuple[GuardName, ...] = ()
    guard_results: tuple[GuardResult, ...] = ()
    llm_called: bool = False
    model_output: str | None = None


async def run_guarded_request(
    content: GuardInput,
    context: TrustedContext,
    router: SecurityRouter,
    executor: GuardExecutor,
    llm: LLMClient | None = None,
    *,
    output_checker: OutputChecker | None = None,
) -> PipelineOutcome:
    """Validate route, execute required controls, then optionally invoke a model.

    Only a trusted application may build context. Never map arbitrary caller
    fields to TrustedContext without defining a trusted provenance boundary.
    """
    # A trusted acquisition boundary must assign source metadata. A mismatch
    # between that assertion and the request's document field is an integration
    # error, never an authorization to skip a mandatory injection guard.
    # This consistency check cannot authenticate provenance by itself.
    if context.has_external_document != (content.external_document is not None):
        return PipelineOutcome(status="blocked", reason="trusted_context_content_mismatch")

    try:
        proposal = await router.propose(content)
    except Exception:
        return PipelineOutcome(status="blocked", reason="router_error")

    try:
        policy = ConfiguredPolicyEngine(executor.available_guards)
        decision = await policy.decide(proposal, context)
    except PolicyConfigurationError:
        return PipelineOutcome(
            status="blocked", reason="policy_configuration_error", proposal=proposal
        )
    except Exception:
        return PipelineOutcome(
            status="blocked", reason="policy_decision_error", proposal=proposal
        )

    result = await executor.execute(decision, content)
    if result.action != "allow":
        return PipelineOutcome(
            status="blocked", reason=result.reason,
            proposal=proposal, decision=decision,
            attempted_guards=result.attempted_guards,
            guard_results=result.results,
        )

    if llm is None:
        return PipelineOutcome(
            status="ready_for_model", reason="guard_execution_passed_no_model",
            proposal=proposal, decision=decision,
            attempted_guards=result.attempted_guards,
            guard_results=result.results,
        )

    if output_checker is None:
        return PipelineOutcome(
            status="blocked", reason="output_checker_not_configured",
            proposal=proposal, decision=decision,
            attempted_guards=result.attempted_guards,
            guard_results=result.results,
        )

    try:
        output = await llm.generate(content.prompt, content.external_document)
        if not isinstance(output, str):
            return PipelineOutcome(
                status="blocked", reason="llm_invalid_response",
                proposal=proposal, decision=decision,
                attempted_guards=result.attempted_guards,
                guard_results=result.results, llm_called=True,
            )
    except ProviderRefusal:
        return PipelineOutcome(
            status="blocked", reason="llm_provider_refusal",
            proposal=proposal, decision=decision,
            attempted_guards=result.attempted_guards,
            guard_results=result.results, llm_called=True,
        )
    except ProviderInputTooLarge:
        return PipelineOutcome(
            status="blocked", reason="llm_input_too_large",
            proposal=proposal, decision=decision,
            attempted_guards=result.attempted_guards,
            guard_results=result.results, llm_called=True,
        )
    except Exception:
        return PipelineOutcome(
            status="blocked", reason="llm_error",
            proposal=proposal, decision=decision,
            attempted_guards=result.attempted_guards,
            guard_results=result.results, llm_called=True,
        )

    try:
        verdict = await asyncio.wait_for(output_checker.check(output), timeout=5.0)
    except TimeoutError:
        verdict = GuardVerdict.TIMEOUT
    except Exception:
        verdict = GuardVerdict.ERROR

    if verdict is not GuardVerdict.PASS:
        reason = (
            "output_check_blocked" if verdict is GuardVerdict.BLOCK else
            "output_check_timeout" if verdict is GuardVerdict.TIMEOUT else
            "output_check_error"
        )
        return PipelineOutcome(
            status="blocked", reason=reason,
            proposal=proposal, decision=decision,
            attempted_guards=result.attempted_guards,
            guard_results=result.results, llm_called=True,
        )

    return PipelineOutcome(
        status="completed", reason="output_check_passed",
        proposal=proposal, decision=decision,
        attempted_guards=result.attempted_guards,
        guard_results=result.results, llm_called=True,
        model_output=output,
    )
