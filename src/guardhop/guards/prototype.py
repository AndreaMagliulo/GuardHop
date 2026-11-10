"""Explicit opt-in assembly for local Phase 4B internal harness tests.

Does not modify public /simulate or /v1/chat. Content guard is NOT installed:
proposals requiring it must fail closed via the existing policy/executor.
"""

from __future__ import annotations

from collections.abc import Callable

from guardhop.guards.executor import GuardExecutor
from guardhop.guards.privacy import PatternPrivacyGuard
from guardhop.guards.wolf import WolfInjectionGuard


def build_phase4b_executor(
    scorer: Callable[[str], float], *, threshold: float = 0.5,
    timeout_seconds: float = 5.0,
) -> GuardExecutor:
    return GuardExecutor(
        {
            "injection": WolfInjectionGuard(scorer, threshold=threshold),
            "privacy": PatternPrivacyGuard(),
        },
        timeout_seconds=timeout_seconds,
    )
