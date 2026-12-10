"""Coordinate the router, policy, guards and optional LLM.

The simulator only plans routes. The guarded pipeline uses explicitly supplied
components; the default gateway does not load a model.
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
    # Block if the server context and the request disagree about document presence.
    # This check cannot prove where the document came from.
    if context.has_external_document != (content.external_document is not None):
        return PipelineOutcome(status="blocked", reason="trusted_context_content_mismatch")

    try:
        proposal = await router.propose(content)
    except Exception:
        return PipelineOutcome(status="blocked", reason="router_error")

    # The router suggests checks; the policy makes the final decision.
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

    # Preflight ends here, without calling a model.
    if llm is None:
        return PipelineOutcome(
            status="ready_for_model", reason="guard_execution_passed_no_model",
            proposal=proposal, decision=decision,
            attempted_guards=result.attempted_guards,
            guard_results=result.results,
        )

    # Do not generate text if the required output checker is missing.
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

    # Release the model response only if the output check passes.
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
