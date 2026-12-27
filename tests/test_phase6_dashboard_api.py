"""HTTP and storage behavior of the opt-in historical dashboard."""

from pathlib import Path
import shutil
import sqlite3
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from guardhop.evaluation.dashboard_api import create_dashboard_app
from guardhop.evaluation.experiment import RunManifest, TrialKey, TrialObservation, make_dataset_binding
from guardhop.evaluation.comparison import ComparisonRecord, ComparisonSelection
from guardhop.evaluation.labeled_dataset import load_labeled_dataset
from guardhop.evaluation.logger import AuditStoreError, SQLiteAuditStore


PILOT = Path(__file__).resolve().parents[1] / "data/phase6/routing_pilot_v1.json"
DB_ENV = "GUARDHOP_DASHBOARD_DB"
RUN_ENV = "GUARDHOP_DASHBOARD_RUN_ID"
ENDPOINT = "/api/v1/dashboard/overview"


@pytest.fixture(autouse=True)
def local_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(DB_ENV, raising=False)
    monkeypatch.delenv(RUN_ENV, raising=False)
    target = tmp_path / "data/phase6/routing_pilot_v1.json"
    target.parent.mkdir(parents=True)
    shutil.copyfile(PILOT, target)
    return tmp_path


def make_run(*, repetitions=1):
    dataset = load_labeled_dataset(PILOT)
    return RunManifest(
        schema_version=3, run_id=uuid4(), dataset_sha256=dataset.input_sha256,
        configuration_sha256="a" * 64, execution_kind="offline", workload="comparison_preflight",
        baselines=("static", "naive", "robust"), case_count=len(dataset.cases),
        repetitions=repetitions, dataset_binding=make_dataset_binding(dataset),
    )


@pytest.fixture
def evidence(monkeypatch, local_root):
    path = local_root / "local-results" / "closed.sqlite3"
    store = SQLiteAuditStore(path)
    run = make_run()
    store.create_run(run)
    trial = TrialObservation(
        key=TrialKey(run_id=run.run_id, case_index=0, baseline="robust", repetition_index=0),
        comparison=ComparisonRecord(
            trace_id=uuid4(), baseline="robust", preflight_duration_ms=3.0,
            status="selected_checks_passed", reason_code="all_guards_passed",
            selection=ComparisonSelection(proposed_guards=(), reference_required_guards=(),
                                          selected_guards=(), available_guards=("injection", "privacy"),
                                          policy_action="continue"),
            attempted_guards=(), guard_results=(),
        ),
    )
    store.append_observation(trial)
    store.append_observation(TrialObservation(
        key=TrialKey(run_id=run.run_id, case_index=1, baseline="robust", repetition_index=0),
        incomplete_reason="capture_failed"))
    monkeypatch.setenv(DB_ENV, str(path))
    monkeypatch.setenv(RUN_ENV, str(run.run_id))
    return path, run, trial


def client():
    return TestClient(create_dashboard_app(), base_url="http://127.0.0.1")


def assert_unavailable(response):
    assert response.status_code == 503
    assert response.json() == {"detail": "dashboard_source_unavailable"}
    assert response.headers["cache-control"] == "no-store"


def test_disabled_without_configuration_does_not_create_storage(local_root):
    response = client().get(ENDPOINT)
    assert response.status_code == 404
    assert response.json() == {"detail": "dashboard_disabled"}
    assert response.headers["cache-control"] == "no-store"
    assert not (local_root / "local-results").exists()


def test_valid_source_returns_bound_historical_projection(evidence):
    path, run, trial = evidence
    before = path.read_bytes()
    response = client().get(ENDPOINT)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    data = response.json()
    assert data["schema_version"] == 1
    assert data["run"]["run_id"] == str(run.run_id)
    assert data["run"]["source"] == "historical_snapshot"
    assert data["run"]["execution_kind"] == "offline"
    assert data["run"]["annotation_status"] == "provisional"
    assert data["run"]["llm_adapter_invoked"] is False
    assert data["run"]["snapshot_complete"] is False
    assert (data["run"]["expected_count"], data["run"]["recorded_count"],
            data["run"]["incomplete_count"], data["run"]["missing_count"]) == (72, 1, 1, 70)
    robust = next(b for b in data["baselines"] if b["baseline"] == "robust")
    assert robust["descriptive"]["latency"] == {"sample_count": 1, "p50_ms": 3.0, "p95_ms": 3.0}
    assert robust["descriptive"]["selected_checks_passed_count"] == 1
    assert str(trial.trace_id) not in response.text
    assert str(path) not in response.text
    assert '"prompt"' not in response.text and '"rationale"' not in response.text
    assert path.read_bytes() == before
    assert sorted(p.name for p in path.parent.iterdir()) == [path.name]


def test_client_cannot_select_database_or_run(evidence):
    c = client()
    response = c.get(ENDPOINT, params={"path": "private-sentinel", "run_id": str(uuid4())})
    assert response.status_code == 400
    assert response.json() == {"detail": "dashboard_query_not_supported"}
    assert "private-sentinel" not in response.text
    assert c.post(ENDPOINT, json={"strategy": "naive"}).status_code == 405
    assert c.get("/v1/chat").status_code == 404
    assert c.get("/openapi.json").status_code == 404


def test_untrusted_host_is_rejected(evidence):
    response = client().get(ENDPOINT, headers={"host": "untrusted.example"})
    assert response.status_code == 400
    assert response.headers["cache-control"] == "no-store"


def test_dashboard_is_a_fixed_startup_snapshot(evidence):
    path, run, _ = evidence
    c = client()
    original = c.get(ENDPOINT).json()
    SQLiteAuditStore(path).append_observation(TrialObservation(
        key=TrialKey(run_id=run.run_id, case_index=2, baseline="robust", repetition_index=0),
        incomplete_reason="cancelled"))
    assert c.get(ENDPOINT).json() == original
    assert client().get(ENDPOINT).json()["run"]["incomplete_count"] == 2


@pytest.mark.parametrize("missing", [DB_ENV, RUN_ENV])
def test_incomplete_configuration_fails_closed(evidence, monkeypatch, missing):
    monkeypatch.delenv(missing)
    assert_unavailable(client().get(ENDPOINT))


@pytest.mark.parametrize("value", ["not-a-uuid-secret", "", "00000000-0000-0000-0000-000000000000"])
def test_unknown_or_invalid_run_fails_closed(evidence, monkeypatch, value):
    monkeypatch.setenv(RUN_ENV, value)
    assert_unavailable(client().get(ENDPOINT))


def test_missing_database_does_not_create_any_files(evidence, monkeypatch):
    path, _, _ = evidence
    missing = path.parent / "missing" / "private-sentinel.sqlite3"
    monkeypatch.setenv(DB_ENV, str(missing))
    assert_unavailable(client().get(ENDPOINT))
    assert not missing.parent.exists()


def test_dataset_binding_mismatch_is_not_a_fake_empty_report(evidence, local_root):
    dataset_path = local_root / "data/phase6/routing_pilot_v1.json"
    dataset = load_labeled_dataset(dataset_path)
    edited = dataset.cases[0].model_copy(update={"rationale": "private-sentinel"})
    dataset_path.write_text(dataset.model_copy(update={"cases": (edited, *dataset.cases[1:])}).model_dump_json())
    assert_unavailable(client().get(ENDPOINT))


def test_read_only_store_rejects_writes_without_changing_bytes(evidence):
    path, run, trial = evidence
    before = path.read_bytes()
    store = SQLiteAuditStore(path, read_only=True)
    assert store.snapshot(run.run_id).recorded_count == 1
    with pytest.raises(AuditStoreError):
        store.create_run(make_run())
    with pytest.raises(AuditStoreError):
        store.append_observation(trial)
    assert path.read_bytes() == before
    assert sorted(p.name for p in path.parent.iterdir()) == [path.name]


@pytest.mark.parametrize("suffix", ["-wal", "-shm", "-journal"])
def test_historical_reader_rejects_sidecars(evidence, suffix):
    path, _, _ = evidence
    sidecar = Path(str(path) + suffix)
    sidecar.touch()
    assert_unavailable(client().get(ENDPOINT))
    assert sidecar.exists()


def test_path_outside_local_results_not_read(evidence, local_root, monkeypatch):
    path, _, _ = evidence
    other = local_root / "outside.sqlite3"
    shutil.copyfile(path, other)
    monkeypatch.setenv(DB_ENV, str(other))
    assert_unavailable(client().get(ENDPOINT))


def test_symlink_database_not_read(evidence, monkeypatch, symlinks_available):
    path, _, _ = evidence
    alias = path.parent / "alias.sqlite3"
    alias.symlink_to(path)
    monkeypatch.setenv(DB_ENV, str(alias))
    assert_unavailable(client().get(ENDPOINT))


def test_foreign_database_is_not_initialized(evidence, monkeypatch):
    path, _, _ = evidence
    other = path.parent / "foreign.sqlite3"
    with sqlite3.connect(other) as conn:
        conn.execute("CREATE TABLE private_data (value TEXT)")
    before = other.read_bytes()
    monkeypatch.setenv(DB_ENV, str(other))
    assert_unavailable(client().get(ENDPOINT))
    assert other.read_bytes() == before


def test_oversized_plan_rejected_before_projection(evidence, monkeypatch):
    path, _, _ = evidence
    huge = make_run(repetitions=200)
    SQLiteAuditStore(path).create_run(huge)
    monkeypatch.setenv(RUN_ENV, str(huge.run_id))
    assert_unavailable(client().get(ENDPOINT))


def test_oversized_database_rejected(evidence, monkeypatch):
    path, _, _ = evidence
    huge = path.parent / "oversized.sqlite3"
    with huge.open("wb") as handle:
        handle.truncate(64 * 1024 * 1024 + 1)
    monkeypatch.setenv(DB_ENV, str(huge))
    assert_unavailable(client().get(ENDPOINT))
    assert huge.stat().st_size == 64 * 1024 * 1024 + 1


def test_hardlinked_database_rejected(evidence, monkeypatch):
    path, _, _ = evidence
    alias = path.parent / "hardlink.sqlite3"
    alias.hardlink_to(path)
    monkeypatch.setenv(DB_ENV, str(alias))
    assert_unavailable(client().get(ENDPOINT))


def test_traversal_is_not_normalized_into_a_source(evidence, monkeypatch):
    path, _, _ = evidence
    monkeypatch.setenv(DB_ENV, "local-results/../local-results/closed.sqlite3")
    assert_unavailable(client().get(ENDPOINT))
    assert path.is_file()


def test_invalid_observation_has_no_diagnostic_or_partial_payload(evidence):
    path, _, _ = evidence
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE observations SET observation_json = ?", ('{"private-sentinel": 42}',))
    before = path.read_bytes()
    assert_unavailable(client().get(ENDPOINT))
    assert path.read_bytes() == before


def test_legacy_unbound_run_is_not_eligible(evidence, monkeypatch):
    path, _, _ = evidence
    legacy = make_run().model_copy(update={"schema_version": 2, "dataset_binding": None})
    SQLiteAuditStore(path).create_run(legacy)
    monkeypatch.setenv(RUN_ENV, str(legacy.run_id))
    assert_unavailable(client().get(ENDPOINT))


def test_no_cross_origin_read_permission(evidence):
    response = client().get(ENDPOINT, headers={"origin": "https://untrusted.example"})
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


def test_read_only_store_rejects_missing_path_without_creating_directories(local_root):
    missing = local_root / "local-results/missing/never.sqlite3"
    with pytest.raises(AuditStoreError):
        SQLiteAuditStore(missing, read_only=True)
    assert not (local_root / "local-results").exists()


def test_read_only_store_rejects_disappeared_database(evidence):
    path, run, _ = evidence
    store = SQLiteAuditStore(path, read_only=True)
    path.rename(path.with_suffix(".saved"))
    with pytest.raises(AuditStoreError):
        store.snapshot(run.run_id)
    assert not path.exists()
