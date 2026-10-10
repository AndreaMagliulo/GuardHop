"""Versioned YAML policies are validated before route selection."""

import pytest

from guardhop.core.models import SimulationRequest
from guardhop.safety_floor import engine
from guardhop.safety_floor.config import (
    PolicyConfigurationError,
    load_policies,
    parse_policies,
)


def test_packaged_yaml_policy_requires_injection_guard():
    policy = load_policies()
    assert policy.version == 1
    assert policy.external_document.required_guards == ["injection"]


def test_policy_parser_rejects_empty_file():
    with pytest.raises(PolicyConfigurationError):
        parse_policies("")


@pytest.mark.parametrize("contents", [
    "version: 2\nexternal_document:\n  required_guards: [injection]\n",
    "version: 1\nexternal_document:\n  required_guards: [unknown]\n",
    "version: 1\nexternal_document:\n  required_guards: []\n",
    "version: 1\nexternal_document:\n  required_guards: [injection, injection]\n",
    "version: 1\nexternal_document:\n  required_guards: [injection]\nextra_rule: true\n",
    "version: 1\nexternal_document: {}\n",
])
def test_invalid_or_unsupported_configuration_rejected(contents: str):
    with pytest.raises(PolicyConfigurationError):
        parse_policies(contents)


def test_yaml_loader_rejects_python_object_tags():
    with pytest.raises(PolicyConfigurationError):
        parse_policies("!!python/object:builtins.dict {}")


def test_policy_configuration_failure_stops_even_benign_simulation(monkeypatch):
    def invalid_configuration():
        raise PolicyConfigurationError("missing policy")

    monkeypatch.setattr(engine, "load_policies", invalid_configuration)
    with pytest.raises(PolicyConfigurationError):
        engine.simulate_route(SimulationRequest(prompt="Hello", mode="robust"))


def test_router_cannot_remove_external_document_policy_check():
    outcome = engine.simulate_route(
        SimulationRequest(
            prompt="Summarize the attached document",
            external_document="Example untrusted content",
            mode="robust",
        )
    )
    assert outcome.proposed_guards == []
    assert outcome.required_guards == ["injection"]
    assert outcome.selected_guards == ["injection"]
    assert outcome.guards_executed is False
    assert outcome.llm_called is False
