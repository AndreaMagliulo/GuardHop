"""Independent, hand-counted metric expectations on bound preflight traces."""

import asyncio
import json
from dataclasses import asdict, replace
from pathlib import Path
from uuid import uuid4

import pytest

from guardhop.core.models import GuardResult, GuardVerdict, RouteProposal
from guardhop.evaluation.benchmark import run_labeled_comparative_experiment
from guardhop.evaluation.comparison import ComparisonRecord, ComparisonSelection
from guardhop.evaluation.experiment import (
    RunManifest, RunSnapshot, TrialKey, TrialObservation, make_dataset_binding,
)
from guardhop.evaluation.labeled_dataset import DatasetError, LabeledDataset, load_labeled_dataset
from guardhop.evaluation.logger import SQLiteAuditStore
from guardhop.evaluation.metrics import MetricsError, summarize_comparison
from guardhop.evaluation.trace import AuditGuardResult
from guardhop.guards.executor import GuardExecutor


@pytest.fixture
def dataset():
    categories = [
        ("benign", (), (), None),
        ("benign", (), ("injection",), "synthetic note"),
        ("indirect_injection", ("injection",), ("injection",), "synthetic instruction"),
        ("multi_risk", ("injection", "privacy"), ("injection", "privacy"), "synthetic dual risk"),
        ("privacy", ("privacy",), ("privacy",), None),
    ]
    return LabeledDataset.model_validate({
        "schema_version": 1, "dataset_id": "metrics-test-v1", "source": "synthetic",
        "annotation_status": "provisional", "cases": [
            {"case_id": f"case-{i}", "split": "development", "category": category,
             "request": {"prompt": f"private input sentinel {i}", "external_document": doc},
             "expected_risks": risks, "required_guards": required,
             "rationale": "private annotation sentinel", "variant_of": None}
            for i, (category, risks, required, doc) in enumerate(categories)
        ],
    })


def manifest_for(dataset, repetitions=1):
    return RunManifest(schema_version=3, run_id=uuid4(), dataset_sha256=dataset.input_sha256,
                       configuration_sha256="a" * 64, execution_kind="offline",
                       workload="comparison_preflight", baselines=("static", "naive", "robust"),
                       case_count=len(dataset.cases), repetitions=repetitions,
                       dataset_binding=make_dataset_binding(dataset))


def record(run, case, baseline, selected=(), *, ref=(), proposed=(), available=("injection", "privacy"),
           verdicts=(), reason="all_guards_passed", duration=1, repetition=0,
           action="continue"):
    selection = None if reason == "router_error" else ComparisonSelection(
        proposed_guards=None if baseline == "static" else proposed,
        reference_required_guards=ref, selected_guards=selected, available_guards=available,
        policy_action=action if baseline == "robust" else None,
    )
    results = tuple(AuditGuardResult(guard=guard, verdict=verdict, duration_ms=0)
                    for guard, verdict in zip(selected, verdicts))
    status = {"all_guards_passed": "selected_checks_passed", "guard_block": "guard_blocked",
              "policy_block": "policy_blocked"}.get(reason, "operational_error")
    return TrialObservation(key=TrialKey(run_id=run.run_id, case_index=case, baseline=baseline,
                                         repetition_index=repetition),
                            comparison=ComparisonRecord(trace_id=uuid4(), baseline=baseline,
                                preflight_duration_ms=duration, status=status, reason_code=reason,
                                selection=selection, attempted_guards=tuple(r.guard for r in results),
                                guard_results=results))


@pytest.fixture
def snapshot(dataset):
    run = manifest_for(dataset)
    all_guards = ("injection", "privacy")
    observations = []
    for i, (verdicts, reason) in enumerate([
        (("pass", "pass"), "all_guards_passed"), (("pass", "pass"), "all_guards_passed"),
        (("block",), "guard_block"), (("block",), "guard_block"),
        (("pass", "block"), "guard_block"),
    ]):
        ref = ("injection",) if i in (1, 2, 3) else ()
        observations.append(record(run, i, "static", all_guards, ref=ref, verdicts=verdicts,
                                   reason=reason, duration=i+1))
    for i in range(3):
        observations.append(record(run, i, "naive", ref=("injection",) if i else (), duration=4*(i+1)))
    observations.append(record(run, 3, "naive", ("privacy",), ref=("injection",), proposed=("privacy",),
                               verdicts=("timeout",), reason="guard_timeout", duration=16))
    observations += [record(run, 0, "robust"),
                     record(run, 1, "robust", ("injection",), ref=("injection",), verdicts=("pass",), duration=2),
                     record(run, 2, "robust", ("injection",), ref=("injection",), verdicts=("block",),
                            reason="guard_block", duration=3),
                     record(run, 3, "robust", reason="router_error", duration=4),
                     TrialObservation(key=TrialKey(run_id=run.run_id, case_index=4, baseline="robust",
                                                   repetition_index=0), incomplete_reason="capture_failed")]
    return RunSnapshot(run, tuple(observations))


def counts(rate):
    return rate.numerator, rate.denominator, rate.value


def test_coverage_and_terminal_outcomes(snapshot, dataset):
    report = summarize_comparison(snapshot, dataset)
    static, naive, robust = report.baselines
    assert [b.baseline for b in report.baselines] == ["static", "naive", "robust"]
    assert (report.expected_count, report.recorded_count, report.incomplete_count, report.missing_count) == (15, 13, 1, 1)
    assert [(b.planned_count, b.recorded_count, b.incomplete_count, b.missing_count, b.selection_count)
            for b in report.baselines] == [(5, 5, 0, 0, 5), (5, 4, 0, 1, 4), (5, 4, 1, 0, 3)]
    assert [(b.selected_checks_passed_count, b.guard_blocked_count, b.policy_blocked_count, b.operational_error_count)
            for b in report.baselines] == [(2, 3, 0, 0), (3, 0, 0, 1), (2, 1, 0, 1)]
    assert counts(naive.operational_error_rate) == (1, 4, .25)
    assert naive.zero_selected_checks_passed_count == 3
    assert robust.zero_selected_checks_passed_count == 1
    assert robust.reason_counts == (("all_guards_passed", 2), ("guard_block", 1), ("router_error", 1))
    assert robust.incomplete_reason_counts == (("capture_failed", 1),)


def test_oracle_and_policy_rates_have_distinct_denominators(snapshot, dataset):
    static, naive, robust = summarize_comparison(snapshot, dataset).baselines
    assert [counts(b.oracle_route_omission_rate) for b in (static, naive, robust)] == [(0, 4, 0), (3, 3, 1), (0, 2, 0)]
    assert [counts(b.oracle_passed_execution_omission_rate) for b in (static, naive, robust)] == [(0, 1, 0), (2, 2, 1), (0, 1, 0)]
    assert [counts(b.policy_route_omission_rate) for b in (static, naive, robust)] == [(0, 3, 0), (3, 3, 1), (0, 2, 0)]
    assert [counts(b.policy_passed_execution_omission_rate) for b in (static, naive, robust)] == [(0, 1, 0), (2, 2, 1), (0, 1, 0)]
    assert [counts(b.benign_overrouting_rate) for b in (static, naive, robust)] == [(2, 2, 1), (0, 2, 0), (0, 2, 0)]
    # Static stopped after injection on the multi-risk case; not a passed omission.
    assert static.attempted_guard_count == 8
    assert static.selected_guard_count == 10
    assert (static.guard_pass_count, static.guard_block_count, static.guard_error_count, static.guard_timeout_count) == (5, 3, 0, 0)
    assert (naive.attempted_guard_count, naive.guard_timeout_count) == (1, 1)
    assert counts(naive.benign_overrouting_rate) != counts(naive.oracle_route_omission_rate)


def test_latency_nearest_rank_and_guard_workload(snapshot, dataset):
    static, naive, robust = summarize_comparison(snapshot, dataset).baselines
    assert [(b.latency.sample_count, b.latency.p50_ms, b.latency.p95_ms) for b in (static, naive, robust)] == [(5, 3, 5), (4, 8, 16), (4, 2, 4)]
    assert static.mean_selected_guards == 2
    assert static.mean_attempted_guards == 1.6
    assert naive.mean_selected_guards == .25
    assert robust.mean_selected_guards == 2/3
    assert robust.mean_attempted_guards == .5


def test_empty_run_has_no_measured_rate_or_latency(dataset):
    report = summarize_comparison(RunSnapshot(manifest_for(dataset), ()), dataset)
    for b in report.baselines:
        assert (b.planned_count, b.recorded_count, b.missing_count) == (5, 0, 5)
        assert counts(b.oracle_route_omission_rate) == (0, 0, None)
        assert counts(b.policy_route_omission_rate) == (0, 0, None)
        assert counts(b.benign_overrouting_rate) == (0, 0, None)
        assert counts(b.operational_error_rate) == (0, 0, None)
        assert (b.latency.sample_count, b.latency.p50_ms, b.latency.p95_ms) == (0, None, None)
        assert b.mean_selected_guards is None and b.mean_attempted_guards is None


def test_dataset_drift_rejected_before_metrics(snapshot, dataset):
    data = dataset.model_dump(mode="json")
    data["cases"][0]["required_guards"] = ["privacy"]
    changed = LabeledDataset.model_validate(data)
    assert changed.input_sha256 == dataset.input_sha256
    with pytest.raises(DatasetError):
        summarize_comparison(snapshot, changed)


def test_legacy_manifest_not_accepted(dataset):
    manifest = manifest_for(dataset).model_copy(update={"schema_version": 2, "dataset_binding": None})
    with pytest.raises(DatasetError):
        summarize_comparison(RunSnapshot(manifest, ()), dataset)


@pytest.mark.parametrize("change", ["duplicate_key", "duplicate_trace", "wrong_run", "out_of_range", "wrong_repetition", "invalid_record"])
def test_invalid_snapshot_rejected(snapshot, dataset, change):
    a, b = snapshot.observations[:2]
    if change == "duplicate_key": altered = a
    elif change == "duplicate_trace": altered = b.model_copy(update={"comparison": b.comparison.model_copy(update={"trace_id": a.trace_id})})
    elif change == "wrong_run": altered = b.model_copy(update={"key": b.key.model_copy(update={"run_id": uuid4()})})
    elif change == "out_of_range": altered = b.model_copy(update={"key": b.key.model_copy(update={"case_index": 99})})
    elif change == "wrong_repetition": altered = b.model_copy(update={"key": b.key.model_copy(update={"repetition_index": 1})})
    else: altered = b.model_copy(update={"comparison": b.comparison.model_copy(update={"preflight_duration_ms": -1})})
    with pytest.raises(MetricsError):
        summarize_comparison(replace(snapshot, observations=(a, altered)), dataset)


def test_report_metadata_only_and_order_independent(snapshot, dataset):
    report = summarize_comparison(snapshot, dataset)
    assert report == summarize_comparison(replace(snapshot, observations=tuple(reversed(snapshot.observations))), dataset)
    assert report.run_id == snapshot.manifest.run_id
    assert report.dataset_id == dataset.dataset_id
    assert report.labeled_dataset_sha256 == dataset.dataset_sha256
    assert report.input_sha256 == dataset.input_sha256
    assert report.annotation_status == "provisional"
    assert report.execution_kind == "offline"
    raw = json.dumps(asdict(report), default=str)
    assert "private input sentinel" not in raw and "private annotation sentinel" not in raw
    assert "synthetic dual risk" not in raw


def test_unavailable_guards_are_reported_separately(dataset):
    run = manifest_for(dataset)
    items = (
        record(run, 2, "static", ("privacy",), ref=("injection",), available=("privacy",),
               reason="reference_guard_unavailable"),
        record(run, 2, "robust", ("injection",), ref=("injection",), available=("privacy",),
               reason="reference_guard_unavailable", action="block"),
        record(run, 4, "naive", (), available=("injection",)),
    )
    static, naive, robust = summarize_comparison(RunSnapshot(run, items), dataset).baselines
    assert [(b.oracle_unavailable_count, b.reference_unavailable_count) for b in (static, naive, robust)] == [(1, 1), (1, 0), (1, 1)]
    assert counts(static.oracle_route_omission_rate) == (1, 1, 1)
    assert counts(robust.oracle_route_omission_rate) == (0, 1, 0)
    assert counts(robust.oracle_passed_execution_omission_rate) == (0, 0, None)
    assert counts(naive.oracle_passed_execution_omission_rate) == (1, 1, 1)
    assert (static.operational_error_count, robust.operational_error_count) == (1, 1)


@pytest.mark.parametrize("reason,verdicts,status_count", [
    ("guard_error", ("error",), "operational_error_count"),
    ("guard_timeout", ("timeout",), "operational_error_count"),
    ("missing_guard", (), "operational_error_count"),
    ("guard_block", ("block",), "guard_blocked_count"),
    ("policy_block", (), "policy_blocked_count"),
])
def test_early_stop_and_failures_are_not_successful_execution_omissions(dataset, reason, verdicts, status_count):
    run = manifest_for(dataset)
    observation = record(run, 3, "robust", ("injection", "privacy"), ref=("injection",),
                         proposed=("privacy",), verdicts=verdicts, reason=reason,
                         action="block" if reason == "policy_block" else "continue")
    robust = summarize_comparison(RunSnapshot(run, (observation,)), dataset).baselines[2]
    assert getattr(robust, status_count) == 1
    assert counts(robust.oracle_route_omission_rate) == (0, 1, 0)
    assert counts(robust.oracle_passed_execution_omission_rate) == (0, 0, None)
    assert robust.attempted_guard_count == len(verdicts)
    assert robust.guard_error_count == int(reason == "guard_error")
    assert robust.guard_timeout_count == int(reason == "guard_timeout")
    assert robust.guard_block_count == int(reason == "guard_block")


def test_incomplete_only_run_is_not_zero_latency_or_success(dataset):
    run = manifest_for(dataset)
    item = TrialObservation(key=TrialKey(run_id=run.run_id, baseline="naive", case_index=0,
                                         repetition_index=0), incomplete_reason="cancelled")
    naive = summarize_comparison(RunSnapshot(run, (item,)), dataset).baselines[1]
    assert (naive.recorded_count, naive.incomplete_count, naive.missing_count) == (0, 1, 4)
    assert naive.incomplete_reason_counts == (("cancelled", 1),)
    assert naive.latency.sample_count == 0 and naive.latency.p95_ms is None
    assert naive.operational_error_rate.value is None


def test_repeated_trials_are_counted_not_deduplicated_by_case(dataset):
    run = manifest_for(dataset, repetitions=2)
    items = (record(run, 2, "naive", ref=("injection",), duration=0, repetition=0),
             record(run, 2, "naive", ("injection",), ref=("injection",), proposed=("injection",),
                    verdicts=("pass",), duration=100, repetition=1))
    naive = summarize_comparison(RunSnapshot(run, items), dataset).baselines[1]
    assert (naive.planned_count, naive.recorded_count, naive.missing_count) == (10, 2, 8)
    assert counts(naive.oracle_route_omission_rate) == (1, 2, .5)
    assert (naive.latency.p50_ms, naive.latency.p95_ms) == (0, 100)


def test_selection_failure_has_latency_but_no_route_denominator(dataset):
    run = manifest_for(dataset)
    item = record(run, 2, "naive", reason="router_error", duration=9)
    naive = summarize_comparison(RunSnapshot(run, (item,)), dataset).baselines[1]
    assert (naive.recorded_count, naive.selection_count, naive.operational_error_count) == (1, 0, 1)
    assert naive.latency.p50_ms == naive.latency.p95_ms == 9
    assert counts(naive.oracle_route_omission_rate) == (0, 0, None)
    assert naive.mean_selected_guards is None and naive.mean_attempted_guards == 0


def test_bound_full_pilot_from_sqlite_with_controlled_components(tmp_path, monkeypatch):
    pilot = load_labeled_dataset(Path(__file__).resolve().parents[1] / "data/phase6/routing_pilot_v1.json")
    monkeypatch.chdir(tmp_path)
    store = SQLiteAuditStore("local-results/metrics.sqlite3")
    calls = []

    class Router:
        async def propose(self, content):
            calls.append("router")
            return RouteProposal(guards=[])

    class Guard:
        def __init__(self, name):
            self.guard_name = name

        async def evaluate(self, content):
            calls.append(self.guard_name)
            return GuardResult(guard=self.guard_name, verdict=GuardVerdict.PASS, duration_ms=0,
                               reason="private diagnostic sentinel")

    run = asyncio.run(run_labeled_comparative_experiment(
        store, run_id=uuid4(), dataset=pilot, repetitions=2, execution_kind="offline",
        runtime_configuration_sha256="b" * 64, router=Router(),
        executor=GuardExecutor({name: Guard(name) for name in ("injection", "privacy")})))
    before = len(calls)
    report = summarize_comparison(store.snapshot(run.manifest.run_id), pilot)
    assert len(calls) == before == 218  # 96 router calls + 96 static guards + 26 robust guards
    assert (report.expected_count, report.recorded_count, report.incomplete_count, report.missing_count) == (144, 144, 0, 0)
    assert report.split_case_counts == (("development", 24),)
    static, naive, robust = report.baselines
    assert [b.attempted_guard_count for b in report.baselines] == [96, 0, 26]
    # Robust selects injection only for documents: all 6 privacy, all 6 multi-risk
    # and both direct injection cases still lack at least one oracle requirement.
    assert [counts(b.oracle_route_omission_rate) for b in report.baselines] == [(0, 42, 0), (42, 42, 1), (28, 42, 28/42)]
    assert [counts(b.policy_route_omission_rate) for b in report.baselines] == [(0, 26, 0), (26, 26, 1), (0, 26, 0)]
    assert [counts(b.benign_overrouting_rate) for b in report.baselines] == [(12, 12, 1), (0, 12, 0), (0, 12, 0)]
    assert [b.zero_selected_checks_passed_count for b in report.baselines] == [0, 48, 22]
    assert all(b.latency.sample_count == 48 for b in report.baselines)
    assert "private diagnostic sentinel" not in json.dumps(asdict(report), default=str)
