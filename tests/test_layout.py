"""Regression tests for the layout migration and the policy boundary."""

import json
from importlib.resources import files

from fastapi.testclient import TestClient

from guardhop.api import app as legacy_app
from guardhop.core.models import SimulationRequest
from guardhop.main import app
from guardhop.models import SimulationRequest as LegacySimulationRequest
from guardhop.router import propose_guards
from guardhop.safety_floor.route_validator import enforce_required_guards


def test_main_entrypoint_matches_existing_api():
    assert app is legacy_app


def test_core_schema_compatible_with_existing_import():
    assert SimulationRequest is LegacySimulationRequest


def test_router_package_import_is_compatible():
    assert "privacy" in propose_guards("check this email address")


def test_server_side_policy_file_requires_injection_for_external_documents():
    policy = json.loads(files("guardhop.safety_floor").joinpath("rules.json").read_text())
    assert "injection" in policy["external_document"]["required_guards"]


def test_robust_validator_preserves_required_guards():
    assert enforce_required_guards({"privacy"}, {"injection"}) == {
        "privacy", "injection"
    }


def test_refactor_preserves_api_simulation_behavior():
    response = TestClient(app).post(
        "/simulate",
        json={
            "prompt": "Summarize this document.",
            "external_document": "A synthetic external document.",
            "mode": "robust",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["selected_guards"] == ["injection"]
    assert body["llm_called"] is False
    assert body["guards_executed"] is False
