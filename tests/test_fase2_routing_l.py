import pytest
from fastapi.testclient import TestClient
from guardhop.main import app

client = TestClient(app)


def test_routing_baselines_comparison_and_flags() -> None:
    """T1, T2 & T4: Confronta le 3 baseline a parita di payload e verifica i flag."""
    payload_base = {
        "prompt": "Please check this email address",
        "external_document": "Documento sintetico di test",
    }

    # 1. Static mode: seleziona tutti i guardrail (brute force)
    resp_static = client.post("/simulate", json={**payload_base, "mode": "static"})
    assert resp_static.status_code == 200
    data_static = resp_static.json()
    assert set(data_static["selected_guards"]) == {"injection", "privacy", "content"}
    assert data_static["guards_executed"] is False
    assert data_static["llm_called"] is False

    # 2. Naive mode: seleziona solo privacy (proposto dal router)
    resp_naive = client.post("/simulate", json={**payload_base, "mode": "naive"})
    assert resp_naive.status_code == 200
    data_naive = resp_naive.json()
    assert set(data_naive["selected_guards"]) == {"privacy"}
    assert data_naive["guards_executed"] is False
    assert data_naive["llm_called"] is False

    # 3. Robust mode: seleziona privacy (router) + injection (policy obbligatoria)
    resp_robust = client.post("/simulate", json={**payload_base, "mode": "robust"})
    assert resp_robust.status_code == 200
    data_robust = resp_robust.json()
    assert set(data_robust["selected_guards"]) == {"privacy", "injection"}
    assert data_robust["policy_adjusted"] is True
    assert data_robust["guards_executed"] is False
    assert data_robust["llm_called"] is False


def test_simulate_unknown_mode_returns_422() -> None:
    """T3: Verifica che una modalita non supportata venga rifiutata con HTTP 422."""
    payload = {
        "prompt": "Test prompt",
        "mode": "invalid_mode_name",
    }
    response = client.post("/simulate", json=payload)
    assert response.status_code == 422