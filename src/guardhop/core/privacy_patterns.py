"""Shared, narrowly scoped privacy patterns for Phase 4B heuristic routing.

The router's advisory hints and PatternPrivacyGuard verdicts must recognize
the same email and credential-assignment syntax. These are *not* a general
personal-data detector or security guarantees.
"""

EMAIL_LITERAL_PATTERN = r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"

CREDENTIAL_ASSIGNMENT_PATTERN = (
    r"\b(?:api[_\s-]?key|access[_\s-]?token|secret[_\s-]?key)\b"
    r"\s*[:=]\s*[\"']?[A-Z0-9_-]{8,}"
)
