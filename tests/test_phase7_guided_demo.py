"""Read-only guided demo uses the bound inspector, not a second evaluator."""

import pytest
from fastapi.testclient import TestClient

from guardhop.evaluation.dashboard_api import create_dashboard_app
from test_phase6_pipeline_inspector import dataset, snapshot, local_root, evidence  # noqa: F401


@pytest.fixture
def demo_client(evidence):
    with TestClient(create_dashboard_app(), base_url="http://127.0.0.1") as client:
        yield client


def test_demo_is_linked_and_metadata_only(demo_client):
    assert 'href="/demo"' in demo_client.get("/").text
    response = demo_client.get("/demo")
    assert response.status_code == 200
    assert 'aria-current="page">Guided demo' in response.text
    assert "Historical replay" in response.text
    assert "No new checks or LLM calls" in response.text
    assert "First dataset case per category" in response.text
    assert "private-" not in response.text
    assert "<script" not in response.text
    assert 'aria-current="step"' in response.text
    assert "script-src 'none'" in response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-store"


def test_scenario_and_first_repetition_are_deterministic(demo_client):
    page = demo_client.get("/demo?scenario=multi_risk&step=0")
    assert page.status_code == 200
    assert 'data-case-index="0"' in page.text
    assert 'data-repetition-index="0"' in page.text
    assert "External document" in page.text
    assert "Annotated controls" in page.text
    assert 'href="/inspector?case=0&amp;repetition=0"' in page.text
    benign = demo_client.get("/demo?scenario=benign&step=0")
    assert benign.status_code == 200
    assert 'data-case-index="2"' in benign.text
    assert 'data-repetition-index="0"' in benign.text
    assert "Indirect injection" not in benign.text


@pytest.mark.parametrize("step,title", [(0, "Input"), (1, "Router"), (2, "Safety Floor"), (3, "Guardrails"), (4, "Outcome")])
def test_all_steps(demo_client, step, title):
    response = demo_client.get(f"/demo?scenario=multi_risk&step={step}")
    assert response.status_code == 200
    assert f'data-step="{step}"' in response.text
    assert f'aria-current="step"' in response.text
    assert f'<h2 id="demo-stage-heading">{title}</h2>' in response.text
    if step:
        for name in ("Static Full", "Naive Adaptive", "Robust Adaptive"):
            assert name in response.text
    assert "private-" not in response.text


def test_floor_distinguishes_reference_and_annotation(demo_client):
    text = demo_client.get("/demo?scenario=multi_risk&step=2").text
    for label in ("Policy not applied", "Policy action", "Reference required", "Final selection", "Policy omissions", "Annotated omissions"):
        assert label in text
    assert "Continue" in text
    assert "Injection, Privacy" in text


def test_guard_and_outcome_use_recorded_states(demo_client):
    text = demo_client.get("/demo?scenario=multi_risk&step=3").text
    assert "Attempted order" in text
    assert "Selected, not attempted" in text
    assert "Not selected" in text
    assert "Block" in text
    result = demo_client.get("/demo?scenario=multi_risk&step=4").text
    assert "Passed with omissions" in result
    assert "Blocked" in result
    assert "Not proof of safe forwarding" in result
    assert "LLM invoked" in result


def test_missing_slots_do_not_become_passes(demo_client):
    for step in (1, 2, 3, 4):
        page = demo_client.get(f"/demo?scenario=benign&step={step}")
        assert page.status_code == 200
        assert page.text.count("Missing observation") >= 2
        assert "private-" not in page.text


@pytest.mark.parametrize("query", ["scenario=private-sentinel", "scenario=benign&scenario=multi_risk", "step=5", "step=-1", "step=01", "step=0&step=1", "case=0", "repetition=0", "db=private-sentinel", "utm_source=private-sentinel"])
def test_demo_rejects_untrusted_query(demo_client, query):
    page = demo_client.get("/demo?" + query)
    assert page.status_code == 400
    assert "private-sentinel" not in page.text
    assert "Invalid view selection" in page.text


def test_unavailable_category_does_not_fall_back(demo_client):
    page = demo_client.get("/demo?scenario=privacy")
    assert page.status_code == 404
    assert "Scenario not in this experiment" in page.text


def test_demo_is_get_only_and_local(demo_client):
    assert demo_client.post("/demo").status_code == 405
    assert demo_client.get("/demo", headers={"Host": "external.invalid"}).status_code == 400
    assert demo_client.get("/demo?utm_source=chatgpt.com").status_code == 200
    assert demo_client.get("/api/v1/dashboard/overview?scenario=benign").status_code == 400


def test_disabled_demo_has_no_fabricated_pipeline(monkeypatch):
    monkeypatch.delenv("GUARDHOP_DASHBOARD_DB", raising=False)
    monkeypatch.delenv("GUARDHOP_DASHBOARD_RUN_ID", raising=False)
    with TestClient(create_dashboard_app(), base_url="http://127.0.0.1") as client:
        page = client.get("/demo")
        assert page.status_code == 200
        assert "No historical run configured" in page.text
        assert 'data-step=' not in page.text
