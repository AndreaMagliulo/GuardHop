"""Mandatory output validation contract and limited privacy baseline."""

import re
from typing import Protocol

from guardhop.core.models import GuardVerdict
from guardhop.core.privacy_patterns import (
    EMAIL_LITERAL_PATTERN, CREDENTIAL_ASSIGNMENT_PATTERN,
)


class OutputChecker(Protocol):
    async def check(self, output: str) -> GuardVerdict: ...


_EMAIL = re.compile(EMAIL_LITERAL_PATTERN, re.IGNORECASE)
_CREDENTIAL = re.compile(CREDENTIAL_ASSIGNMENT_PATTERN, re.IGNORECASE)
MAX_OUTPUT_CHARS = 20_000


class PatternOutputChecker:
    """Block configured email/credential patterns and invalid output lengths.

    A PASS means only that these limited checks passed. This is not a general
    PII, content safety, or prompt leakage detector. Never logs model output.
    """

    async def check(self, output: str) -> GuardVerdict:
        if not isinstance(output, str):
            return GuardVerdict.ERROR
        if len(output) > MAX_OUTPUT_CHARS or not output.strip():
            return GuardVerdict.BLOCK
        if _EMAIL.search(output) or _CREDENTIAL.search(output):
            return GuardVerdict.BLOCK
        return GuardVerdict.PASS
