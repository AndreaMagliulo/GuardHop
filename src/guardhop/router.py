"""Deliberately weak demo router, not a security detector.

The heuristic is intentionally limited so that the project can test
under-routing and the independent policy-validation boundary.
"""

from guardhop.models import GuardName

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

    # A deliberately naive baseline. Does not inspect external documents.
    # Replace with a measured classifier before meaningful adversarial tests.
    return proposed
