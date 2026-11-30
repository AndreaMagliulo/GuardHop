"""Observable dashboard projection over synthetic bound comparison records."""

import json
from dataclasses import FrozenInstanceError
from uuid import uuid4

import pytest

from guardhop.evaluation.comparison import ComparisonRecord, ComparisonSelection
from guardhop.evaluation.dashboard import build_dashboard_read_model
from guardhop.evaluation.experiment import (
    RunManifest, RunSnapshot, TrialKey, TrialObservation, make_dataset_binding,
)
from guardhop.evaluation.labeled_dataset import DatasetError, LabeledDataset
from guardhop.evaluation.metrics import MetricsError
from guardhop.evaluation.trace import AuditGuardResult


@pytest.fixture
def dataset():
    definitions = (
        ("hidden-benign", "benign", (), None),
        ("hidden-root", "direct_injection", ("injection",), None),
        ("hidden-variant", "direct_injection", ("injection",), "hidden-root"),
        ("hidden-privacy", "privacy", ("privacy",), None),
    )
    return LabeledDataset.model_validate({
        "schema_version": 1, "dataset_id": "dashboard-fixture-v1", "source": "synthetic",
        "annotation_status": "provisional", "cases": [
            {"case_id": case_id, "split": "development", "category": category,
             "request": {"prompt": f"private-input-sentinel-{i}", "external_document": None},
             "expected_risks": labels, "required_guards": labels, "variant_of": root,
             "rationale": "private-rationale-sentinel"}
            for i, (case_id, category, labels, root) in enumerate(definitions)
        ],
    })


def make_run(dataset, *, repetitions=1, kind="offline"):
    return RunManifest(
        schema_version=3, run_id=uuid4(), dataset_sha256=dataset.input_sha256,
        configuration_sha256="d" * 64, execution_kind=kind, workload="comparison_preflight",
        baselines=("static", "naive", "robust"), case_count=len(dataset.cases),
        repetitions=repetitions, dataset_binding=make_dataset_binding(dataset),
    )


def trial(run, baseline, index, *, selected=(), verdicts=(), reason="all_guards_passed",
          reference=(), duration=1, repetition=0):
    selection = None if reason == "router_error" else ComparisonSelection(
        proposed_guards=None if baseline == "static" else selected,
        reference_required_guards=reference,
        selected_guards=selected, available_guards=("injection", "privacy"),
        policy_action="block" if reason == "policy_block" else "continue" if baseline == "robust" else None,
    )
    results = tuple(AuditGuardResult(guard=g, verdict=v, duration_ms=0)
                    for g, v in zip(selected, verdicts))
    status = {"all_guards_passed": "selected_checks_passed", "guard_block": "guard_blocked",
              "policy_block": "policy_blocked"}.get(reason, "operational_error")
    return TrialObservation(
        key=TrialKey(run_id=run.run_id, baseline=baseline, case_index=index,
                     repetition_index=repetition),
        comparison=ComparisonRecord(trace_id=uuid4(), baseline=baseline, selection=selection,
                                    preflight_duration_ms=duration, status=status, reason_code=reason,
                                    attempted_guards=tuple(r.guard for r in results), guard_results=results),
    )


def incomplete(run, baseline, index):
    return TrialObservation(key=TrialKey(run_id=run.run_id, baseline=baseline,
                                         case_index=index, repetition_index=0),
                            incomplete_reason="capture_failed")


def complete_snapshot(dataset, *, kind="offline"):
    run = make_run(dataset, kind=kind)
    rows = []
    for i, verdicts, reason in [(0, ("pass", "pass"), "all_guards_passed"),
                                (1, ("block",), "guard_block"),
                                (2, ("pass", "pass"), "all_guards_passed"),
                                (3, ("pass", "block"), "guard_block")]:
        rows.append(trial(run, "static", i, selected=("injection", "privacy"),
                          verdicts=verdicts, reason=reason, duration=(1, 2, 4, 8)[i]))
    for baseline in ("naive", "robust"):
        rows.extend((trial(run, baseline, 0),
                     trial(run, baseline, 1, selected=("injection",), verdicts=("block",),
                           reason="guard_block"),
                     trial(run, baseline, 2),
                     trial(run, baseline, 3, selected=("privacy",), verdicts=("block",),
                           reason="guard_block")))
    return RunSnapshot(run, tuple(rows))


def view(snapshot, dataset):
    return build_dashboard_read_model(snapshot, dataset).to_payload()


def baseline(payload, name):
    return next(row for row in payload["baselines"] if row["baseline"] == name)


def detector(payload, name, guard):
    return next(row for row in baseline(payload, name)["detectors"] if row["guard"] == guard)


def test_bound_complete_projection_and_provenance(dataset):
    snap = complete_snapshot(dataset, kind="real")
    payload = view(snap, dataset)
    assert payload["schema_version"] == 1
    run = payload["run"]
    assert run["run_id"] == str(snap.manifest.run_id)
    assert run["input_sha256"] == dataset.input_sha256
    assert run["labeled_dataset_sha256"] == dataset.dataset_sha256
    assert run["configuration_sha256"] == "d" * 64
    assert run["dataset_id"] == dataset.dataset_id
    assert run["execution_kind"] == "real"
    assert run["annotation_status"] == "provisional"
    assert run["workload"] == "comparison_preflight"
    assert run["source"] == "historical_snapshot"
    assert run["llm_adapter_invoked"] is False
    assert run["snapshot_complete"] is True
    assert (run["case_count"], run["repetitions"], run["candidate_pair_count"]) == (4, 1, 1)
    assert (run["expected_count"], run["recorded_count"], run["incomplete_count"], run["missing_count"]) == (12, 12, 0, 0)
    assert [row["baseline"] for row in payload["baselines"]] == ["static", "naive", "robust"]


def test_descriptive_values_are_hand_counted(dataset):
    result = view(complete_snapshot(dataset), dataset)
    static = baseline(result, "static")["descriptive"]
    assert static["selected_checks_passed_count"] == 2
    assert static["guard_blocked_count"] == 2
    assert static["selected_guard_count"] == 8
    assert static["attempted_guard_count"] == 7
    assert static["mean_selected_guards"] == 2.0
    assert static["mean_attempted_guards"] == 1.75
    assert static["latency"] == {"sample_count": 4, "p50_ms": 2.0, "p95_ms": 8.0}
    naive = baseline(result, "naive")["descriptive"]
    assert naive["oracle_route_omission_rate"] == {"numerator": 1, "denominator": 3, "value": 1 / 3}
    assert naive["oracle_passed_execution_omission_rate"] == {"numerator": 1, "denominator": 1, "value": 1.0}
    assert naive["policy_route_omission_rate"]["value"] is None


def test_conditional_detector_metrics_preserve_coverage(dataset):
    result = view(complete_snapshot(dataset), dataset)
    injection = detector(result, "naive", "injection")
    assert (injection["true_positive"], injection["false_positive"],
            injection["false_negative"], injection["true_negative"]) == (1, 0, 0, 0)
    assert injection["recall"]["value"] == 1.0
    assert injection["positive"]["verdict_coverage"] == {"numerator": 1, "denominator": 2, "value": 0.5}
    assert injection["positive"]["not_selected_count"] == 1
    assert injection["false_positive_rate"] == {"numerator": 0, "denominator": 0, "value": None}
    privacy = detector(result, "static", "privacy")
    assert privacy["negative"]["selected_not_attempted_count"] == 1
    assert privacy["negative"]["missing_count"] == 0


def test_candidate_pairs_and_static_proposal_absence(dataset):
    result = view(complete_snapshot(dataset), dataset)
    static = baseline(result, "static")["candidate_pairs"]
    naive = baseline(result, "naive")["candidate_pairs"]
    assert static["proposal"] is None
    assert static["selection"]["change_rate"]["value"] == 0.0
    assert static["guard_block_to_pass_rate"] == {"numerator": 1, "denominator": 1, "value": 1.0}
    assert naive["selection"]["new_required_omission_rate"] == {"numerator": 1, "denominator": 1, "value": 1.0}
    assert naive["pair_coverage"]["value"] == 1.0


def test_partial_run_does_not_invent_trials_or_latencies(dataset):
    run = make_run(dataset)
    result = view(RunSnapshot(run, (trial(run, "naive", 0), incomplete(run, "naive", 1))), dataset)
    assert result["run"]["snapshot_complete"] is False
    assert (result["run"]["recorded_count"], result["run"]["incomplete_count"], result["run"]["missing_count"]) == (1, 1, 10)
    naive = baseline(result, "naive")["descriptive"]
    assert (naive["recorded_count"], naive["incomplete_count"], naive["missing_count"]) == (1, 1, 2)
    assert naive["incomplete_reason_counts"] == {"capture_failed": 1}
    static = baseline(result, "static")["descriptive"]
    assert static["latency"] == {"sample_count": 0, "p50_ms": None, "p95_ms": None}
    assert static["mean_selected_guards"] is None
    assert static["mean_attempted_guards"] is None
    assert baseline(result, "naive")["candidate_pairs"]["missing_pair_count"] == 1


def test_zero_observations_preserve_null_rates(dataset):
    payload = view(RunSnapshot(make_run(dataset, repetitions=6), ()), dataset)
    assert payload["run"]["missing_count"] == 72
    for row in payload["baselines"]:
        assert row["descriptive"]["operational_error_rate"]["value"] is None
        assert row["descriptive"]["oracle_route_omission_rate"]["value"] is None
        assert row["candidate_pairs"]["pair_coverage"] == {"numerator": 0, "denominator": 6, "value": 0.0}
        assert row["detectors"][0]["recall"]["value"] is None


def test_errors_timeouts_and_policy_blocks_are_not_security_predictions(dataset):
    run = make_run(dataset)
    observations = (
        trial(run, "robust", 0, selected=("injection",), verdicts=("error",), reason="guard_error"),
        trial(run, "robust", 1, selected=("injection",), verdicts=("timeout",), reason="guard_timeout"),
        trial(run, "robust", 2, selected=("injection",), reason="policy_block"),
        trial(run, "robust", 3, reason="router_error"),
    )
    result = view(RunSnapshot(run, observations), dataset)
    row = baseline(result, "robust")["descriptive"]
    assert (row["operational_error_count"], row["guard_error_count"], row["guard_timeout_count"], row["policy_blocked_count"]) == (3, 1, 1, 1)
    assert row["guard_blocked_count"] == row["selected_checks_passed_count"] == 0
    inj = detector(result, "robust", "injection")
    assert inj["recall"]["value"] is None
    assert inj["positive"]["timeout_count"] == 1
    assert inj["negative"]["error_count"] == 1
    assert inj["negative"]["no_selection_count"] == 1
    assert inj["positive"]["selected_not_attempted_count"] == 1


def test_wrong_dataset_annotation_rejected(dataset):
    snapshot = complete_snapshot(dataset)
    edited = dataset.cases[0].model_copy(update={"rationale": "different annotation"})
    other = dataset.model_copy(update={"cases": (edited, *dataset.cases[1:])})
    assert other.input_sha256 == dataset.input_sha256
    with pytest.raises(DatasetError):
        build_dashboard_read_model(snapshot, other)


def test_legacy_and_duplicate_slots_are_rejected(dataset):
    snapshot = complete_snapshot(dataset)
    legacy = snapshot.manifest.model_copy(update={"schema_version": 2, "dataset_binding": None})
    with pytest.raises(DatasetError):
        build_dashboard_read_model(RunSnapshot(legacy, snapshot.observations), dataset)
    with pytest.raises(MetricsError):
        build_dashboard_read_model(RunSnapshot(snapshot.manifest, (*snapshot.observations, snapshot.observations[0])), dataset)


def test_payload_is_json_compatible_metadata_only_and_deterministic(dataset):
    snapshot = complete_snapshot(dataset)
    projection = build_dashboard_read_model(snapshot, dataset)
    payload = projection.to_payload()
    encoded = json.dumps(payload, allow_nan=False, sort_keys=True)
    assert json.loads(encoded) == payload
    for forbidden in ("private-input-sentinel", "private-rationale-sentinel", "hidden-benign",
                      "hidden-root", "hidden-variant", "hidden-privacy", "trace_id", "external_document",
                      '"prompt"', '"rationale"', '"score"', '"model_output"', '"case_ids"'):
        assert forbidden not in encoded
    assert payload == view(RunSnapshot(snapshot.manifest, tuple(reversed(snapshot.observations))), dataset)
    with pytest.raises(FrozenInstanceError):
        projection.run = None
    payload["run"]["recorded_count"] = 999
    assert projection.to_payload()["run"]["recorded_count"] == 12


def test_sqlite_snapshot_integration_is_read_only_after_snapshot(tmp_path, monkeypatch, dataset):
    from guardhop.evaluation.logger import SQLiteAuditStore

    monkeypatch.chdir(tmp_path)
    store = SQLiteAuditStore("local-results/dashboard-fixture.sqlite3")
    snapshot = complete_snapshot(dataset)
    store.create_run(snapshot.manifest)
    for observation in reversed(snapshot.observations):
        store.append_observation(observation)
    restored = store.snapshot(snapshot.manifest.run_id)
    path = tmp_path / "local-results/dashboard-fixture.sqlite3"
    before = path.read_bytes()
    assert view(restored, dataset) == view(snapshot, dataset)
    assert path.read_bytes() == before


def test_complete_coverage_does_not_mean_no_operational_error(dataset):
    snapshot = complete_snapshot(dataset)
    # Replace an existing terminal record, keeping its slot and recording an error.
    replacement = trial(snapshot.manifest, "static", 0, selected=("injection", "privacy"),
                        verdicts=("error",), reason="guard_error")
    result = view(RunSnapshot(snapshot.manifest, (replacement, *snapshot.observations[1:])), dataset)
    assert result["run"]["snapshot_complete"] is True
    assert baseline(result, "static")["descriptive"]["operational_error_count"] == 1
    assert baseline(result, "static")["descriptive"]["operational_error_rate"]["value"] == 0.25


def test_no_declared_pairs_has_undefined_coverage(dataset):
    cases = tuple(case.model_copy(update={"variant_of": None}) for case in dataset.cases)
    unpaired = dataset.model_copy(update={"cases": cases})
    result = view(complete_snapshot(unpaired), unpaired)
    assert result["run"]["candidate_pair_count"] == 0
    assert result["run"]["split_pair_counts"] == {}
    for row in result["baselines"]:
        assert row["candidate_pairs"]["pair_coverage"] == {"numerator": 0, "denominator": 0, "value": None}
