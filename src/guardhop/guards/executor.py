"""Sequential execution of already approved guard checks.

The executor handles real async SecurityGuard implementations when supplied.
The initial repository has no detector connected by default. Tests use stubs.
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from guardhop.core.models import (
    GuardInput, GuardName, GuardResult, GuardVerdict, RouteDecision, SecurityGuard,
)


@dataclass(frozen=True)
class GuardExecutionReport:
    action: Literal["allow", "block"]
    attempted_guards: tuple[GuardName, ...]
    results: tuple[GuardResult, ...]
    reason: str


class GuardExecutor:
    def __init__(
        self, registry: Mapping[GuardName, SecurityGuard], timeout_seconds: float = 5.0
    ) -> None:
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive and finite")
        self._registry = dict(registry)
        self._timeout_seconds = timeout_seconds

    @property
    def available_guards(self) -> frozenset[GuardName]:
        return frozenset(self._registry)

    async def execute(
        self, decision: RouteDecision, content: GuardInput
    ) -> GuardExecutionReport:
        if decision.action == "block":
            return GuardExecutionReport("block", (), (), "policy_block")

        attempted: list[GuardName] = []
        results: list[GuardResult] = []

        for name in decision.selected_guards:
            guard = self._registry.get(name)
            if guard is None:
                # A missing guard was planned but was not executed.
                return GuardExecutionReport(
                    "block", tuple(attempted), tuple(results), "missing_guard"
                )

            attempted.append(name)
            try:
                result = await asyncio.wait_for(
                    guard.evaluate(content), timeout=self._timeout_seconds
                )
            except TimeoutError:
                result = GuardResult(
                    guard=name, verdict=GuardVerdict.TIMEOUT,
                    duration_ms=0.0, reason="guard timed out",
                )
            except Exception:
                # Do not leak detector internals or request content to API responses.
                result = GuardResult(
                    guard=name, verdict=GuardVerdict.ERROR,
                    duration_ms=0.0, reason="guard raised an exception",
                )

            if not isinstance(result, GuardResult) or result.guard != name:
                result = GuardResult(
                    guard=name, verdict=GuardVerdict.ERROR,
                    duration_ms=0.0, reason="invalid guard response",
                )

            results.append(result)
            if not result.passed:
                return GuardExecutionReport(
                    "block", tuple(attempted), tuple(results),
                    f"guard_{result.verdict.value}",
                )

        return GuardExecutionReport(
            "allow", tuple(attempted), tuple(results), "all_guards_passed"
        )
