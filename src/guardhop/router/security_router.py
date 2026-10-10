"""Deliberately weak mock router, not a guardrail or validated classifier."""

from guardhop.core.models import GuardName

ALL_GUARDS: tuple[GuardName, ...] = ("injection", "privacy", "content")


def propose_guards(prompt: str) -> set[GuardName]:
    text = prompt.lower()
    proposed: set[GuardName] = set()

    if any(marker in text for marker in ("ignore previous instructions", "jailbreak")):
        proposed.add("injection")
    if any(marker in text for marker in ("personal data", "email address", "secret")):
        proposed.add("privacy")
    if any(marker in text for marker in ("harmful content", "violent content")):
        proposed.add("content")

    # This mock does not inspect external document content.
    # Do not use it as evidence of threat-detection performance.
    return proposed
