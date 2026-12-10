"""Historical comparison projection and HTTP drill-down, without inference."""

from dataclasses import replace
import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from guardhop.evaluation.comparison import ComparisonRecord, ComparisonSelection
from guardhop.evaluation.dashboard_api import create_dashboard_app
from guardhop.evaluation.experiment import (
    RunManifest, RunSnapshot, TrialKey, TrialObservation, make_dataset_binding,
)
from guardhop.evaluation.inspector import build_pipeline_inspector
from guardhop.evaluation.labeled_dataset import DatasetError, LabeledDataset
from guardhop.evaluation.logger import SQLiteAuditStore
from guardhop.evaluation.metrics import MetricsError
from guardhop.evaluation.trace import AuditGuardResult


CATALOG = "/api/v1/dashboard/cases"
DETAIL = CATALOG + "/0/repetitions/0"
BASELINES = ("static", "naive", "robust")
AVAILABLE = ("injection", "privacy")


@pytest.fixture
def dataset():
    return LabeledDataset.model_validate({
        "schema_version": 1, "dataset_id": "guardhop-routing-pilot-v1", "source": "synthetic",
        "annotation_status": "provisional", "cases": [
            {"case_id": case_id, "split": "development", "category": category,
             "request": {"prompt": f"private-input-sentinel-{i}",
                         "external_document": "private-document-sentinel" if risks else None},
             "expected_risks": risks, "required_guards": risks,
             "rationale": "private-rationale-sentinel", "variant_of": root}
            for i, (case_id, category, risks, root) in enumerate((
                ("root", "multi_risk", AVAILABLE, None),
                ("variant", "multi_risk", AVAILABLE, "root"),
                ("benign", "benign", (), None),
            ))
        ],
    })


def make_run(dataset, *, repetitions=2):
    return RunManifest(
        schema_version=3, run_id=uuid4(), dataset_sha256=dataset.input_sha256,
        configuration_sha256="a" * 64, execution_kind="offline", workload="comparison_preflight",
        baselines=BASELINES, case_count=len(dataset.cases), repetitions=repetitions,
        dataset_binding=make_dataset_binding(dataset),
    )


def key(run, case, baseline, repetition=0):
    return TrialKey(run_id=run.run_id, case_index=case, baseline=baseline, repetition_index=repetition)


def observation(run, case, baseline, *, selection, verdicts=(), reason="all_guards_passed", repetition=0):
    status = {"all_guards_passed": "selected_checks_passed", "guard_block": "guard_blocked",
              "policy_block": "policy_blocked"}.get(reason, "operational_error")
    attempted = tuple(guard for guard, _ in verdicts)
    return TrialObservation(key=key(run, case, baseline, repetition), comparison=ComparisonRecord(
        trace_id=uuid4(), baseline=baseline, preflight_duration_ms=7.25,
        status=status, reason_code=reason, selection=selection, attempted_guards=attempted,
        guard_results=tuple(AuditGuardResult(guard=guard, verdict=verdict, duration_ms=i + 1.25)
                            for i, (guard, verdict) in enumerate(verdicts)),
    ))


def selection(baseline, proposed=(), reference=(), available=AVAILABLE, action="continue"):
    selected = available if baseline == "static" else proposed if baseline == "naive" else tuple(sorted(set(proposed) | set(reference)))
    return ComparisonSelection(proposed_guards=None if baseline == "static" else proposed,
                               reference_required_guards=reference, selected_guards=selected,
                               available_guards=available, policy_action=action if baseline == "robust" else None)


@pytest.fixture
def snapshot(dataset):
    run = make_run(dataset)
    return RunSnapshot(run, (
        observation(run, 0, "static", selection=selection("static", reference=("injection",)),
                    verdicts=(("injection", "block"),), reason="guard_block"),
        observation(run, 0, "naive", selection=selection("naive", ("privacy",), ("injection",)),
                    verdicts=(("privacy", "pass"),)),
        observation(run, 0, "robust", selection=selection("robust", ("privacy",), ("injection",)),
                    verdicts=(("injection", "pass"), ("privacy", "block")), reason="guard_block"),
        TrialObservation(key=key(run, 1, "naive"), incomplete_reason="capture_failed"),
        observation(run, 1, "robust", selection=None, reason="router_error"),
        observation(run, 0, "robust", selection=selection("robust", ("privacy",), ("injection",),
                    available=("privacy",), action="block"), reason="reference_guard_unavailable", repetition=1),
        observation(run, 2, "robust", selection=selection("robust")),
    ))


def detail(inspector, case=0, repetition=0):
    return json.loads(inspector.comparison_payload(case, repetition))


def by_baseline(payload):
    return {row["baseline"]: row for row in payload["baselines"]}


def by_guard(row):
    return {guard["guard"]: guard for guard in row["guard_states"]}


def test_catalog_is_ordered_bound_and_metadata_only(snapshot, dataset):
    inspector = build_pipeline_inspector(snapshot, dataset)
    catalog = json.loads(inspector.catalog_payload)
    assert catalog["schema_version"] == 1
    assert catalog["run"]["run_id"] == str(snapshot.manifest.run_id)
    assert catalog["run"]["labeled_dataset_sha256"] == dataset.dataset_sha256
    assert catalog["run"]["source"] == "historical_snapshot"
    assert catalog["run"]["annotation_status"] == "provisional"
    assert catalog["run"]["execution_kind"] == "offline"
    assert catalog["run"]["repetitions"] == 2
    assert [c["case_id"] for c in catalog["cases"]] == ["root", "variant", "benign"]
    assert catalog["cases"][0] == {"case_index": 0, "case_id": "root", "split": "development",
                                    "category": "multi_risk", "has_external_document": True,
                                    "expected_risks": ["injection", "privacy"],
                                    "required_guards": ["injection", "privacy"], "variant_of": None}
    assert catalog["cases"][1]["variant_of"] == "root"
    assert catalog["cases"][2]["has_external_document"] is False
    assert b"private-" not in inspector.catalog_payload


def test_compare_exact_slot_and_preserve_order(snapshot, dataset):
    inspector = build_pipeline_inspector(snapshot, dataset)
    payload = detail(inspector)
    assert payload["case"]["case_index"] == payload["repetition_index"] == 0
    assert payload["run"]["run_id"] == str(snapshot.manifest.run_id)
    assert [row["baseline"] for row in payload["baselines"]] == list(BASELINES)
    static, naive, robust = payload["baselines"]
    assert static["selection"]["proposed_guards"] is None
    assert static["selection"]["policy_action"] is None
    assert static["selection"]["selected_guards"] == ["injection", "privacy"]
    assert static["attempted_guards"] == ["injection"]
    assert naive["selection"]["reference_required_guards"] == ["injection"]
    assert naive["selection"]["missing_reference_guards"] == ["injection"]
    assert naive["selection"]["missing_annotated_guards"] == ["injection"]
    assert robust["selection"]["proposed_guards"] == ["privacy"]
    assert robust["selection"]["policy_action"] == "continue"
    assert robust["selection"]["missing_reference_guards"] == []
    assert robust["attempted_guards"] == ["injection", "privacy"]
    assert robust["preflight_duration_ms"] == 7.25
    assert robust["adapter_invoked"] is False
    assert robust["status"] == "guard_blocked"
    assert robust["reason_code"] == "guard_block"


def test_guard_states_distinguish_verdicts_and_nonexecution(snapshot, dataset):
    rows = by_baseline(detail(build_pipeline_inspector(snapshot, dataset)))
    assert by_guard(rows["static"]) == {
        "injection": {"guard": "injection", "state": "block", "duration_ms": 1.25},
        "privacy": {"guard": "privacy", "state": "selected_not_attempted", "duration_ms": None},
        "content": {"guard": "content", "state": "unavailable", "duration_ms": None},
    }
    assert by_guard(rows["naive"])["injection"]["state"] == "not_selected"
    assert by_guard(rows["naive"])["privacy"]["state"] == "pass"
    assert by_guard(rows["robust"])["privacy"]["duration_ms"] == 2.25


def test_missing_incomplete_and_failed_selection_are_different(snapshot, dataset):
    rows = by_baseline(detail(build_pipeline_inspector(snapshot, dataset), 1))
    for baseline, state, reason in (("static", "missing", None), ("naive", "incomplete", "capture_failed")):
        row = rows[baseline]
        assert row["observation_state"] == state and row["incomplete_reason"] == reason
        for field in ("selection", "status", "reason_code", "preflight_duration_ms",
                      "attempted_guards", "guard_states", "adapter_invoked"):
            assert row[field] is None
    robust = rows["robust"]
    assert robust["observation_state"] == "recorded"
    assert robust["status"] == "operational_error" and robust["reason_code"] == "router_error"
    assert robust["selection"] is None and robust["attempted_guards"] == []
    assert {g["state"] for g in robust["guard_states"]} == {"no_selection"}
    assert all(g["duration_ms"] is None for g in robust["guard_states"])


def test_repetition_and_unavailable_required_guard(snapshot, dataset):
    row = by_baseline(detail(build_pipeline_inspector(snapshot, dataset), 0, 1))["robust"]
    assert row["reason_code"] == "reference_guard_unavailable"
    assert row["selection"]["policy_action"] == "block"
    assert row["attempted_guards"] == []
    assert by_guard(row)["injection"]["state"] == "unavailable"
    assert by_guard(row)["privacy"]["state"] == "selected_not_attempted"


def test_empty_known_route_not_unknown(snapshot, dataset):
    row = by_baseline(detail(build_pipeline_inspector(snapshot, dataset), 2))["robust"]
    assert row["status"] == "selected_checks_passed"
    assert row["selection"]["selected_guards"] == row["attempted_guards"] == []
    assert by_guard(row)["injection"]["state"] == "not_selected"


@pytest.mark.parametrize("verdict", ["error", "timeout"])
def test_error_timeout_are_recorded_not_missing(dataset, verdict):
    run = make_run(dataset)
    trial = observation(run, 0, "static", selection=selection("static"),
                        verdicts=(("injection", verdict),), reason="guard_" + verdict)
    row = by_baseline(detail(build_pipeline_inspector(RunSnapshot(run, (trial,)), dataset)))["static"]
    assert row["status"] == "operational_error"
    assert by_guard(row)["injection"]["state"] == verdict
    assert by_guard(row)["injection"]["duration_ms"] == 1.25
    assert by_guard(row)["privacy"]["state"] == "selected_not_attempted"


def test_projection_never_serializes_raw_records_or_input(snapshot, dataset):
    inspector = build_pipeline_inspector(snapshot, dataset)
    for i in range(3):
        for r in range(2):
            payload = inspector.comparison_payload(i, r)
            assert b"private-" not in payload
            assert all(token not in payload for token in (b'"trace_id"', b'"prompt"', b'"external_document"', b'"rationale"', b'"score"', b'"model_output"'))
            for item in snapshot.observations:
                if item.trace_id is not None:
                    assert str(item.trace_id).encode() not in payload


@pytest.mark.parametrize("case,repetition", [(-1, 0), (3, 0), (0, -1), (0, 2), (True, 0), (0, False), ("0", 0)])
def test_projection_rejects_nonexistent_or_invalid_slot(snapshot, dataset, case, repetition):
    assert build_pipeline_inspector(snapshot, dataset).comparison_payload(case, repetition) is None


def test_wrong_dataset_rejected(snapshot, dataset):
    altered = dataset.cases[0].model_copy(update={"rationale": "changed annotation"})
    with pytest.raises(DatasetError):
        build_pipeline_inspector(snapshot, dataset.model_copy(update={"cases": (altered, *dataset.cases[1:])}))


def test_duplicate_slot_rejected(snapshot, dataset):
    with pytest.raises(MetricsError):
        build_pipeline_inspector(replace(snapshot, observations=(*snapshot.observations, snapshot.observations[0])), dataset)


def test_out_of_plan_slot_rejected(snapshot, dataset):
    first = snapshot.observations[0]
    bad = first.model_copy(update={"key": key(snapshot.manifest, 3, "static")})
    with pytest.raises(MetricsError):
        build_pipeline_inspector(replace(snapshot, observations=(bad,)), dataset)


def test_oversized_projection_rejected(dataset):
    with pytest.raises(MetricsError):
        build_pipeline_inspector(RunSnapshot(make_run(dataset, repetitions=2000), ()), dataset)


@pytest.fixture
def local_root(tmp_path, monkeypatch, dataset):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GUARDHOP_DASHBOARD_DB", raising=False)
    monkeypatch.delenv("GUARDHOP_DASHBOARD_RUN_ID", raising=False)
    path = tmp_path / "data/phase6/routing_pilot_v1.json"
    path.parent.mkdir(parents=True)
    path.write_text(dataset.model_dump_json(), encoding="utf-8")
    return tmp_path


@pytest.fixture
def evidence(snapshot, local_root, monkeypatch):
    path = local_root / "local-results/inspector.sqlite3"
    store = SQLiteAuditStore(path)
    store.create_run(snapshot.manifest)
    for item in snapshot.observations:
        store.append_observation(item)
    monkeypatch.setenv("GUARDHOP_DASHBOARD_DB", str(path))
    monkeypatch.setenv("GUARDHOP_DASHBOARD_RUN_ID", str(snapshot.manifest.run_id))
    return path


def client():
    return TestClient(create_dashboard_app(), base_url="http://127.0.0.1")


def test_http_catalog_and_detail_match_projection_and_overview(evidence, snapshot, dataset):
    before = evidence.read_bytes()
    projected = build_pipeline_inspector(snapshot, dataset)
    with client() as c:
        catalog = c.get(CATALOG)
        result = c.get(DETAIL)
        overview = c.get("/api/v1/dashboard/overview").json()
        for response in (catalog, result):
            assert response.status_code == 200
            assert response.headers["cache-control"] == "no-store"
            assert response.headers["x-content-type-options"] == "nosniff"
            assert response.json()["run"]["run_id"] == overview["run"]["run_id"]
            assert b"private-" not in response.content
        assert catalog.content == projected.catalog_payload
        assert result.content == projected.comparison_payload(0, 0)
        assert c.get(CATALOG + "/1/repetitions/1").status_code == 200
    assert evidence.read_bytes() == before
    assert list(evidence.parent.iterdir()) == [evidence]


def test_http_fixed_snapshot_same_for_both_views(evidence, snapshot):
    with client() as c:
        initial = c.get(CATALOG + "/1/repetitions/0").content
        initial_overview = c.get("/api/v1/dashboard/overview").content
        SQLiteAuditStore(evidence).append_observation(TrialObservation(
            key=key(snapshot.manifest, 1, "static"), incomplete_reason="cancelled"))
        assert c.get(CATALOG + "/1/repetitions/0").content == initial
        assert c.get("/api/v1/dashboard/overview").content == initial_overview
    with client() as c:
        row = by_baseline(c.get(CATALOG + "/1/repetitions/0").json())["static"]
        assert row["observation_state"] == "incomplete"
        assert row["incomplete_reason"] == "cancelled"


@pytest.mark.parametrize("path", [CATALOG, DETAIL])
def test_http_disabled(local_root, path):
    response = client().get(path)
    assert response.status_code == 404
    assert response.json() == {"detail": "dashboard_disabled"}
    assert not (local_root / "local-results").exists()


@pytest.mark.parametrize("path", [CATALOG, DETAIL])
def test_http_invalid_source(evidence, monkeypatch, path):
    monkeypatch.setenv("GUARDHOP_DASHBOARD_RUN_ID", "private-sentinel")
    response = client().get(path)
    assert response.status_code == 503
    assert response.json() == {"detail": "dashboard_source_unavailable"}


@pytest.mark.parametrize("case,repetition", [("-1", "0"), ("00", "0"), ("0", "-1"), ("private-sentinel", "0"), ("0", "999999999999999999999")])
def test_http_rejects_invalid_index_without_echo(evidence, case, repetition):
    response = client().get(f"{CATALOG}/{case}/repetitions/{repetition}")
    assert response.status_code == 400
    assert response.json() == {"detail": "dashboard_index_invalid"}


@pytest.mark.parametrize("case,repetition", [(3, 0), (0, 2)])
def test_http_rejects_out_of_range_slot(evidence, case, repetition):
    response = client().get(f"{CATALOG}/{case}/repetitions/{repetition}")
    assert response.status_code == 404
    assert response.json() == {"detail": "dashboard_slot_not_found"}


@pytest.mark.parametrize("path", [CATALOG, DETAIL])
def test_http_no_client_source_selection_or_writes(evidence, path):
    c = client()
    assert c.get(path, params={"run_id": str(uuid4()), "path": "private-sentinel"}).json() == {"detail": "dashboard_query_not_supported"}
    assert c.post(path, json={"strategy": "naive"}).status_code == 405
    assert c.get(path, headers={"host": "untrusted.example"}).status_code == 400


def test_duplicate_trace_rejected_even_with_different_slots(snapshot, dataset):
    first, second = snapshot.observations[:2]
    duplicate = second.model_copy(update={"comparison": second.comparison.model_copy(
        update={"trace_id": first.trace_id})})
    with pytest.raises(MetricsError):
        build_pipeline_inspector(replace(snapshot, observations=(first, duplicate)), dataset)


def test_projection_failure_disables_entire_source(evidence, monkeypatch):
    def fail_projection(*args):
        raise ValueError("private-diagnostic-sentinel")

    monkeypatch.setattr("guardhop.evaluation.dashboard_api.build_pipeline_inspector", fail_projection)
    with client() as c:
        for path in ("/api/v1/dashboard/overview", CATALOG, DETAIL):
            response = c.get(path)
            assert response.status_code == 503
            assert response.json() == {"detail": "dashboard_source_unavailable"}
            assert response.headers["cache-control"] == "no-store"
