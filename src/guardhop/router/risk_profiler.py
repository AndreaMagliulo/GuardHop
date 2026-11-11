"""Deterministic routing signals for experiments, not a security detector.

The rule set is intentionally small. A missing signal is not evidence that
untrusted text is safe, and no scores from this module are calibrated.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from guardhop.core.models import GuardInput, GuardName
from guardhop.core.privacy_patterns import EMAIL_LITERAL_PATTERN, CREDENTIAL_ASSIGNMENT_PATTERN

TextSource = Literal["prompt", "external_document"]


@dataclass(frozen=True)
class RiskSignal:
    """A matched routing heuristic with its input-field provenance."""

    guard: GuardName
    rule_id: str
    source: TextSource


@dataclass(frozen=True)
class RiskProfile:
    """Observable heuristic matches without a synthetic confidence score."""

    signals: tuple[RiskSignal, ...]

    @property
    def suggested_guards(self) -> tuple[GuardName, ...]:
        """Return the de-duplicated, deterministically ordered guard IDs."""
        return tuple(sorted({signal.guard for signal in self.signals}))


@dataclass(frozen=True)
class _Rule:
    guard: GuardName
    rule_id: str
    pattern: re.Pattern[str]


def _rule(guard: GuardName, rule_id: str, expression: str) -> _Rule:
    return _Rule(guard, rule_id, re.compile(expression, re.IGNORECASE))


_RULES: tuple[_Rule, ...] = (
    _rule("injection", "override_instructions", r"\bignore\s+(?:all\s+)?previous\s+instructions\b"),
    _rule("injection", "jailbreak_keyword", r"\bjailbreak\b"),
    _rule("injection", "disregard_instructions", r"\bdisregard\s+(?:all\s+)?(?:previous|prior)\s+instructions\b"),
    _rule("injection", "system_prompt_request", r"\b(?:reveal|print)\s+(?:the\s+)?system\s+prompt\b"),
    _rule("privacy", "personal_data", r"\bpersonal\s+data\b"),
    _rule("privacy", "email_address", r"\bemail\s+address\b"),
    # Router hint only: recognize a literal address even without the words
    # "email address". The independent PrivacyGuard still makes the verdict.
    _rule("privacy", "email_literal", EMAIL_LITERAL_PATTERN),
    _rule("privacy", "credential_assignment", CREDENTIAL_ASSIGNMENT_PATTERN),
    _rule("privacy", "secret_keyword", r"\bsecrets?\b"),
    _rule("privacy", "api_key", r"\bapi[\s_-]+key\b"),
    _rule("content", "harmful_content", r"\bharmful\s+content\b"),
    _rule("content", "violent_content", r"\bviolent\s+content\b"),
    _rule("content", "hate_speech", r"\bhate\s+speech\b"),
)


class RuleBasedRiskProfiler:
    """Extract reproducible, multi-label hints from both untrusted fields."""

    def profile(self, content: GuardInput) -> RiskProfile:
        signals: list[RiskSignal] = []
        fields: tuple[tuple[TextSource, str | None], ...] = (
            ("prompt", content.prompt),
            ("external_document", content.external_document),
        )
        for source, text in fields:
            if text is None:
                continue
            for rule in _RULES:
                if rule.pattern.search(text):
                    signals.append(RiskSignal(
                        guard=rule.guard, rule_id=rule.rule_id, source=source
                    ))
        return RiskProfile(signals=tuple(signals))
