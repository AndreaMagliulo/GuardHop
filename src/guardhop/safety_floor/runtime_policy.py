"""Trusted route-policy decision for the future gateway runtime.

The policy is server-side YAML. Source provenance is passed by the trusted
gateway integration; never accept it from user text or LLM output.
"""

from __future__ import annotations

from collections.abc import Collection

from guardhop.core.models import GuardName, RouteDecision, RouteProposal, TrustedContext
from guardhop.safety_floor.config import load_policies


class ConfiguredPolicyEngine:
    """Enforce mandatory checks without granting the router policy authority."""

    def __init__(self, available_guards: Collection[GuardName]) -> None:
        self.available_guards = frozenset(available_guards)

    async def decide(
        self, proposal: RouteProposal, context: TrustedContext
    ) -> RouteDecision:
        policy = load_policies()  # Invalid configuration must raise and block.
        required: set[GuardName] = (
            set(policy.external_document.required_guards)
            if context.has_external_document else set()
        )
        selected: set[GuardName] = set(proposal.guards) | required

        # Do not silently skip an unavailable guard. In particular, trying
        # "all available guards" is not a valid fallback when one is missing.
        can_continue = selected.issubset(self.available_guards)
        return RouteDecision(
            proposed_guards=sorted(set(proposal.guards)),
            required_guards=sorted(required),
            selected_guards=sorted(selected),
            action="continue" if can_continue else "block",
        )
