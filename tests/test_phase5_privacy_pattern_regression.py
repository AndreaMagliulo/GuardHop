"""Preserve the shared email predicate while avoiding repeated run scans."""

import itertools
import re
from time import process_time_ns

from guardhop.core.privacy_patterns import EMAIL_LITERAL_PATTERN


_EMAIL = re.compile(EMAIL_LITERAL_PATTERN, re.IGNORECASE)
_LEGACY = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)


def test_email_predicate_known_examples():
    for value in (
        "demo@example.invalid", "Contact A+B@example.invalid.",
        "...demo@example.invalid", "(demo@example.invalid)",
        "x-y@example.invalid", "before demo@example.invalid after",
    ):
        assert _EMAIL.search(value), repr(value)
    for value in ("", "software architecture", "demo@local", "@example.invalid",
                  "demo@example.1", "demo@example.x", "demo.example.invalid"):
        assert not _EMAIL.search(value), repr(value)


def test_email_predicate_matches_previous_boolean_contract():
    prefixes = ("", " ", "(", "\u00e9", "\u4e2d", "_", ".", "@")
    locals_ = ("", "a", ".", "..a", "a+a", "_-", "\u0130", "\u017f")
    domains = ("", "a", "example.invalid", "a..ab", "-x.ab", "\u212a.ab")
    suffixes = ("", " ", ".", "_", "\u00e9", "@a.ab")
    for prefix, local, domain, suffix in itertools.product(prefixes, locals_, domains, suffixes):
        text = f"{prefix}{local}@{domain}{suffix}"
        assert bool(_EMAIL.search(text)) == bool(_LEGACY.search(text)), repr(text)


def test_email_predicate_does_not_rescan_long_candidate_runs():
    # CPU time and repeated samples reduce scheduler noise. This is a relative
    # regression bound, not a latency SLA or a formal complexity proof.
    def duration(length):
        text = "a-" * (length // 2)
        measurements = []
        for _ in range(3):
            start = process_time_ns()
            assert not _EMAIL.search(text)
            measurements.append(process_time_ns() - start)
        return min(measurements)

    short = duration(4_000)
    long = duration(16_000)
    assert long <= max(10 * short, 20_000_000), (short, long)
