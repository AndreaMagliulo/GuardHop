"""Conservative pattern-only privacy baseline, not an ML PII detector.

Blocks easily recognized email addresses and explicit API-key assignments.
This partial recognizer is intentionally opt-in and never logs source text.
"""

from __future__ import annotations

import re
from time import perf_counter

from guardhop.core.models import GuardInput, GuardResult, GuardVerdict

_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_API_KEY = re.compile(
    r"\b(?:api[_\s-]?key|access[_\s-]?token|secret[_\s-]?key)\b\s*[:=]\s*[\"']?[A-Z0-9_-]{8,}",
    re.IGNORECASE,
)


class PatternPrivacyGuard:
    """A deterministic second real guard with deliberately limited recall."""

    guard_name = "privacy"

    async def evaluate(self, content: GuardInput) -> GuardResult:
        started = perf_counter()
        for text in (content.prompt, content.external_document):
            if text is None:
                continue
            if _EMAIL.search(text) or _API_KEY.search(text):
                return GuardResult(
                    guard="privacy", verdict=GuardVerdict.BLOCK,
                    duration_ms=(perf_counter() - started) * 1000,
                    reason="configured_privacy_pattern_detected",
                )
        return GuardResult(
            guard="privacy", verdict=GuardVerdict.PASS,
            duration_ms=(perf_counter() - started) * 1000,
            reason="no_configured_privacy_pattern_detected",
        )
