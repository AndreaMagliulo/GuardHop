from fastapi.testclient import TestClient

from guardhop.api import app

client = TestClient(app)


def test_health_indicates_simulation_mode():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["mode"] == "simulation"


def test_robust_policy_requires_injection_guard_for_external_document():
    payload = {
        "prompt": "Summarize this document.",
        "external_document": "This is externally supplied data.",
        "mode": "robust",
    }
    data = client.post("/simulate", json=payload).json()
    assert data["proposed_guards"] == []
    assert data["required_guards"] == ["injection"]
    assert data["selected_guards"] == ["injection"]
    assert data["policy_adjusted"] is True
    assert data["llm_called"] is False
    assert data["guards_executed"] is False


def test_naive_baseline_can_omit_required_guard():
    payload = {
        "prompt": "Summarize this document.",
        "external_document": "Externally supplied data.",
        "mode": "naive",
    }
    data = client.post("/simulate", json=payload).json()
    assert data["required_guards"] == ["injection"]
    assert data["selected_guards"] == []
    assert data["policy_adjusted"] is False


def test_static_baseline_selects_all_guards():
    data = client.post("/simulate", json={
        "prompt": "Hello",
        "mode": "static",
    }).json()
    assert set(data["selected_guards"]) == {"injection", "privacy", "content"}


def test_keyword_router_proposes_privacy_for_a_known_marker():
    data = client.post("/simulate", json={
        "prompt": "Please check this email address.",
        "mode": "robust",
    }).json()
    assert "privacy" in data["proposed_guards"]


def test_empty_prompt_rejected():
    response = client.post("/simulate", json={"prompt": "", "mode": "robust"})
    assert response.status_code == 422
