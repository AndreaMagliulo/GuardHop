"""Conservative pattern-only privacy baseline, not an ML PII detector.

Blocks easily recognized email addresses and explicit API-key assignments.
This partial recognizer is intentionally opt-in and never logs source text.
"""

from __future__ import annotations

import re
from time import perf_counter

from guardhop.core.models import GuardInput, GuardResult, GuardVerdict
from guardhop.core.privacy_patterns import EMAIL_LITERAL_PATTERN, CREDENTIAL_ASSIGNMENT_PATTERN

_EMAIL = re.compile(EMAIL_LITERAL_PATTERN, re.IGNORECASE)
_API_KEY = re.compile(CREDENTIAL_ASSIGNMENT_PATTERN, re.IGNORECASE)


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
