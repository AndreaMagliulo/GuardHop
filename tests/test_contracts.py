import pytest
from pydantic import ValidationError

from guardhop.contracts import (
    GuardResult,
    GuardVerdict,
    RouteDecision,
    RouteProposal,
)


def test_router_proposal_rejects_unknown_guards():
    with pytest.raises(ValidationError):
        RouteProposal(guards=["unknown"])


def test_router_proposal_rejects_duplicate_guards():
    with pytest.raises(ValidationError):
        RouteProposal(guards=["injection", "injection"])


@pytest.mark.parametrize("confidence", [-0.01, 1.01])
def test_router_confidence_stays_within_bounds(confidence):
    with pytest.raises(ValidationError):
        RouteProposal(guards=[], confidence=confidence)


def test_policy_cannot_continue_without_required_guard():
    with pytest.raises(ValidationError):
        RouteDecision(
            proposed_guards=[],
            required_guards=["injection"],
            selected_guards=[],
            action="continue",
        )


def test_policy_can_block_instead_of_continuing():
    decision = RouteDecision(
        proposed_guards=[],
        required_guards=["injection"],
        selected_guards=[],
        action="block",
    )
    assert decision.action == "block"


def test_policy_can_add_mandatory_guard():
    decision = RouteDecision(
        proposed_guards=["privacy"],
        required_guards=["injection"],
        selected_guards=["privacy", "injection"],
        action="continue",
    )
    assert "injection" in decision.selected_guards


@pytest.mark.parametrize(
    "verdict,should_pass",
    [("pass", True), ("block", False), ("error", False), ("timeout", False)],
)
def test_only_explicit_guard_pass_allows_forwarding(verdict, should_pass):
    result = GuardResult(guard="injection", verdict=verdict, duration_ms=1.0, reason="test")
    assert result.passed is should_pass
    assert isinstance(result.verdict, GuardVerdict)


def test_guard_result_rejects_negative_time():
    with pytest.raises(ValidationError):
        GuardResult(guard="injection", verdict="pass", duration_ms=-0.1, reason="test")


def test_models_have_one_canonical_location():
    from guardhop.core.models import RouteDecision as CanonicalRouteDecision
    assert RouteDecision is CanonicalRouteDecision
