"""Advisory, deterministic routing based on untrusted-text heuristic signals.

This router is not a validated security classifier or a production guardrail.
The independent Safety Floor remains authoritative for mandatory checks.
"""

from __future__ import annotations

from guardhop.core.models import GuardInput, GuardName, RouteProposal
from guardhop.router.risk_profiler import RuleBasedRiskProfiler

ALL_GUARDS: tuple[GuardName, ...] = ("injection", "privacy", "content")


def propose_for_input(content: GuardInput) -> RouteProposal:
    """Build a multi-label proposal; no fabricated scores or confidence."""
    profile = RuleBasedRiskProfiler().profile(content)
    return RouteProposal(guards=list(profile.suggested_guards))


def propose_guards(prompt: str) -> set[GuardName]:
    """Preserve the historical prompt-only helper for existing callers."""
    return set(propose_for_input(GuardInput(prompt=prompt)).guards)


class HeuristicSecurityRouter:
    """Implement the SecurityRouter contract for the internal test harness."""

    async def propose(self, content: GuardInput) -> RouteProposal:
        return propose_for_input(content)
