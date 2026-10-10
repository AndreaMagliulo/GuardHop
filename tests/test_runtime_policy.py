"""Tests for policy authority and conservative route decisions."""

import asyncio

import pytest

from guardhop.core.models import RouteProposal, TrustedContext
from guardhop.safety_floor.config import PolicyConfigurationError
from guardhop.safety_floor.runtime_policy import ConfiguredPolicyEngine


def run(coro):
    return asyncio.run(coro)


def test_external_document_requires_injection_even_when_router_omits_it():
    engine = ConfiguredPolicyEngine({"injection", "privacy"})
    decision = run(engine.decide(
        RouteProposal(guards=["privacy"]), TrustedContext(has_external_document=True)
    ))
    assert decision.proposed_guards == ["privacy"]
    assert decision.required_guards == ["injection"]
    assert decision.selected_guards == ["injection", "privacy"]
    assert decision.action == "continue"


def test_missing_required_injection_guard_blocks_instead_of_full_fallback():
    engine = ConfiguredPolicyEngine({"privacy", "content"})
    decision = run(engine.decide(
        RouteProposal(guards=["privacy"]), TrustedContext(has_external_document=True)
    ))
    assert "injection" in decision.required_guards
    assert decision.action == "block"


def test_missing_proposed_guard_is_not_silently_dropped():
    engine = ConfiguredPolicyEngine({"injection"})
    decision = run(engine.decide(
        RouteProposal(guards=["privacy"]), TrustedContext(has_external_document=False)
    ))
    assert decision.selected_guards == ["privacy"]
    assert decision.action == "block"


def test_no_untrusted_document_does_not_imply_extra_mandatory_checks():
    engine = ConfiguredPolicyEngine(set())
    decision = run(engine.decide(
        RouteProposal(), TrustedContext(has_external_document=False)
    ))
    assert decision.required_guards == []
    assert decision.action == "continue"


def test_broken_policy_causes_exception_not_allow(monkeypatch):
    from guardhop.safety_floor import runtime_policy

    def bad_loader():
        raise PolicyConfigurationError("bad policy")

    monkeypatch.setattr(runtime_policy, "load_policies", bad_loader)
    engine = ConfiguredPolicyEngine({"injection"})
    with pytest.raises(PolicyConfigurationError):
        run(engine.decide(RouteProposal(), TrustedContext()))
