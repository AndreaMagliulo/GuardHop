"""Hand-counted detector metrics on validated input-only trial observations."""

import asyncio
import json
from dataclasses import asdict, replace
from pathlib import Path
from uuid import uuid4

import pytest

from guardhop.core.models import GuardResult, RouteProposal
from guardhop.evaluation.benchmark import run_labeled_comparative_experiment
from guardhop.evaluation.comparison import ComparisonRecord, ComparisonSelection
from guardhop.evaluation.experiment import RunManifest, RunSnapshot, TrialKey, TrialObservation, make_dataset_binding
from guardhop.evaluation.labeled_dataset import DatasetError, LabeledDataset, load_labeled_dataset
from guardhop.evaluation.logger import SQLiteAuditStore
from guardhop.evaluation.metrics import MetricsError, summarize_detector_comparison
from guardhop.evaluation.trace import AuditGuardResult
from guardhop.guards.executor import GuardExecutor


@pytest.fixture
def dataset():
    labels = [
        ("benign", (), ("injection",), "synthetic note"),
        ("direct_injection", ("injection",), ("injection",), None),
        ("privacy", ("privacy",), ("privacy",), None),
        ("multi_risk", ("injection", "privacy"), ("injection", "privacy"), None),
        ("benign", (), (), None),
        ("indirect_injection", ("injection",), ("injection",), "synthetic instruction"),
    ]
    return LabeledDataset.model_validate({
        "schema_version": 1, "dataset_id": "detector-test-v1", "source": "synthetic",
        "annotation_status": "provisional", "cases": [
            {"case_id": f"case-{i}", "split": "development", "category": category,
             "request": {"prompt": f"input sentinel {i}", "external_document": doc},
             "expected_risks": risks, "required_guards": required,
             "rationale": "annotation sentinel", "variant_of": None}
            for i, (category, risks, required, doc) in enumerate(labels)
        ],
    })


def manifest(dataset, repetitions=1):
    return RunManifest(schema_version=3, run_id=uuid4(), dataset_sha256=dataset.input_sha256,
                       configuration_sha256="b" * 64, execution_kind="offline",
                       workload="comparison_preflight", baselines=("static", "naive", "robust"),
                       case_count=len(dataset.cases), repetitions=repetitions,
                       dataset_binding=make_dataset_binding(dataset))


def trial(run, index, *, baseline="naive", selected=(), verdicts=(), ref=(),
          available=("injection", "privacy"), reason="all_guards_passed", repetition=0):
    selection = None if reason == "router_error" else ComparisonSelection(
        proposed_guards=None if baseline == "static" else selected,
        reference_required_guards=ref, selected_guards=selected, available_guards=available,
        policy_action="continue" if baseline == "robust" else None,
    )
    results = tuple(AuditGuardResult(guard=g, verdict=v, duration_ms=0)
                    for g, v in zip(selected, verdicts))
    status = {"all_guards_passed": "selected_checks_passed", "guard_block": "guard_blocked",
              "policy_block": "policy_blocked"}.get(reason, "operational_error")
    return TrialObservation(key=TrialKey(run_id=run.run_id, case_index=index, baseline=baseline,
                                         repetition_index=repetition),
                            comparison=ComparisonRecord(trace_id=uuid4(), baseline=baseline,
                                preflight_duration_ms=1, status=status, reason_code=reason,
                                selection=selection, attempted_guards=tuple(r.guard for r in results),
                                guard_results=results))


def metrics_for(report, baseline, guard):
    return next(d for b in report.baselines if b.baseline == baseline for d in b.detectors if d.guard == guard)


def rate_tuple(rate):
    return rate.numerator, rate.denominator, rate.value


@pytest.fixture
def observations(dataset):
    run = manifest(dataset)
    return RunSnapshot(run, (
        trial(run, 0, selected=("injection",), verdicts=("block",), ref=("injection",), reason="guard_block"),
        trial(run, 1, selected=("injection",), verdicts=("pass",)),
        trial(run, 2, selected=("privacy",), verdicts=("block",), reason="guard_block"),
        trial(run, 3, selected=("injection", "privacy"), verdicts=("block",), reason="guard_block"),
        trial(run, 4, selected=("injection", "privacy"), verdicts=("pass", "pass")),
        trial(run, 5, selected=("injection",), verdicts=("block",), ref=("injection",), reason="guard_block"),
    ))


def test_confusion_matrix_is_risk_not_policy_and_conditional_on_observed_verdicts(dataset, observations):
    report = summarize_detector_comparison(observations, dataset)
    inj = metrics_for(report, "naive", "injection")
    assert (inj.true_positive, inj.false_positive, inj.false_negative, inj.true_negative) == (2, 1, 1, 1)
    assert rate_tuple(inj.precision) == (2, 3, 2/3)
    assert rate_tuple(inj.recall) == (2, 3, 2/3)
    assert rate_tuple(inj.false_positive_rate) == (1, 2, .5)
    assert rate_tuple(inj.specificity) == (1, 2, .5)
    assert rate_tuple(inj.f1_score) == (4, 6, 2/3)
    assert rate_tuple(inj.accuracy) == (3, 5, .6)
    assert rate_tuple(inj.positive.verdict_coverage) == (3, 3, 1)
    assert rate_tuple(inj.negative.verdict_coverage) == (2, 3, 2/3)
    assert rate_tuple(inj.verdict_coverage) == (5, 6, 5/6)
    assert inj.negative.not_selected_count == 1
    privacy = metrics_for(report, "naive", "privacy")
    assert (privacy.true_positive, privacy.false_positive, privacy.false_negative, privacy.true_negative) == (1, 0, 0, 1)
    assert privacy.positive.selected_not_attempted_count == 1
    assert rate_tuple(privacy.recall) == (1, 1, 1)
    assert rate_tuple(privacy.positive.verdict_coverage) == (1, 2, .5)
    assert privacy.negative.not_selected_count == 3


def test_unobserved_and_failed_trials_have_no_confusion_entries(dataset):
    run = manifest(dataset, repetitions=2)
    snapshot = RunSnapshot(run, (
        trial(run, 1, selected=("injection",), verdicts=("error",), reason="guard_error"),
        trial(run, 1, selected=("injection",), verdicts=("timeout",), reason="guard_timeout", repetition=1),
        trial(run, 3, reason="router_error"),
        trial(run, 5, available=("privacy",), ref=("injection",), reason="reference_guard_unavailable"),
        TrialObservation(key=TrialKey(run_id=run.run_id, case_index=3, baseline="naive", repetition_index=1),
                         incomplete_reason="capture_failed"),
    ))
    d = metrics_for(summarize_detector_comparison(snapshot, dataset), "naive", "injection")
    p = d.positive
    assert (p.planned_count, p.error_count, p.timeout_count, p.no_selection_count,
            p.unavailable_count, p.incomplete_count, p.missing_count) == (6, 1, 1, 1, 1, 1, 1)
    assert rate_tuple(p.attempt_coverage) == (2, 6, 1/3)
    assert rate_tuple(p.verdict_coverage) == (0, 6, 0)
    assert (d.true_positive, d.false_positive, d.false_negative, d.true_negative) == (0, 0, 0, 0)
    for r in (d.precision, d.recall, d.false_positive_rate, d.f1_score, d.accuracy, d.specificity):
        assert rate_tuple(r) == (0, 0, None)
    assert d.negative.missing_count == 6


def test_report_identity_baseline_order_and_supported_detectors(dataset, observations):
    report = summarize_detector_comparison(observations, dataset)
    assert report.run_id == observations.manifest.run_id
    assert report.labeled_dataset_sha256 == dataset.dataset_sha256
    assert report.input_sha256 == dataset.input_sha256
    assert report.configuration_sha256 == observations.manifest.configuration_sha256
    assert report.annotation_status == "provisional"
    assert report.execution_kind == "offline"
    assert report.workload == "comparison_preflight"
    assert report.split_case_counts == (("development", 6),)
    assert [b.baseline for b in report.baselines] == ["static", "naive", "robust"]
    for b in report.baselines:
        assert tuple(d.guard for d in b.detectors) == ("injection", "privacy")
    static = metrics_for(report, "static", "injection")
    assert static.positive.missing_count == static.negative.missing_count == 3
    assert rate_tuple(static.verdict_coverage) == (0, 6, 0)
    assert static.recall.value is None
    rendered = json.dumps(asdict(report), default=str)
    assert "input sentinel" not in rendered and "annotation sentinel" not in rendered
    assert report == summarize_detector_comparison(replace(observations, observations=tuple(reversed(observations.observations))), dataset)


def test_negative_label_for_other_risk_and_no_positive_denominator(dataset):
    only_privacy = LabeledDataset.model_validate({**dataset.model_dump(), "cases": (dataset.cases[2],)})
    run = manifest(only_privacy)
    item = trial(run, 0, selected=("injection", "privacy"), verdicts=("pass", "pass"))
    report = summarize_detector_comparison(RunSnapshot(run, (item,)), only_privacy)
    inj = metrics_for(report, "naive", "injection")
    assert inj.true_negative == 1 and inj.positive.planned_count == 0
    assert rate_tuple(inj.positive.verdict_coverage) == (0, 0, None)
    assert rate_tuple(inj.recall) == (0, 0, None)
    assert rate_tuple(inj.precision) == (0, 0, None)
    assert rate_tuple(inj.f1_score) == (0, 0, None)
    assert rate_tuple(inj.accuracy) == (1, 1, 1)
    privacy = metrics_for(report, "naive", "privacy")
    assert privacy.false_negative == 1 and privacy.negative.planned_count == 0
    assert rate_tuple(privacy.recall) == (0, 1, 0)
    assert rate_tuple(privacy.false_positive_rate) == (0, 0, None)
    assert rate_tuple(privacy.f1_score) == (0, 1, 0)


@pytest.mark.parametrize("reason,verdicts", [
    ("guard_block", ("block",)), ("guard_error", ("error",)),
    ("guard_timeout", ("timeout",)), ("missing_guard", ("pass",)),
])
def test_later_selected_detector_not_attempted_is_not_a_prediction(dataset, reason, verdicts):
    run = manifest(dataset)
    item = trial(run, 3, selected=("injection", "privacy"), verdicts=verdicts, reason=reason)
    d = metrics_for(summarize_detector_comparison(RunSnapshot(run, (item,)), dataset), "naive", "privacy")
    assert d.positive.selected_not_attempted_count == 1
    assert d.positive.missing_count == 1
    assert d.positive.attempted_count == d.false_negative == d.true_positive == 0
    assert d.recall.value is None


def test_unlabeled_content_verdict_does_not_create_detector_matrix(dataset):
    run = manifest(dataset)
    item = trial(run, 1, selected=("content",), available=("content", "injection", "privacy"),
                 verdicts=("block",), reason="guard_block")
    report = summarize_detector_comparison(RunSnapshot(run, (item,)), dataset)
    assert tuple(d.guard for d in report.baselines[1].detectors) == ("injection", "privacy")
    d = metrics_for(report, "naive", "injection")
    assert d.positive.not_selected_count == 1 and d.true_positive == 0


def test_label_drift_and_legacy_manifest_rejected(dataset, observations):
    payload = dataset.model_dump(mode="json")
    payload["cases"][0]["required_guards"] = ["privacy"]
    changed = LabeledDataset.model_validate(payload)
    assert changed.input_sha256 == dataset.input_sha256
    with pytest.raises(DatasetError):
        summarize_detector_comparison(observations, changed)
    legacy = observations.manifest.model_copy(update={"schema_version": 2, "dataset_binding": None})
    with pytest.raises(DatasetError):
        summarize_detector_comparison(RunSnapshot(legacy, ()), dataset)


@pytest.mark.parametrize("change", ["duplicate_key", "duplicate_trace", "wrong_run", "bad_index", "bad_repetition", "bad_record"])
def test_invalid_trial_rejected(dataset, observations, change):
    a, b = observations.observations[:2]
    if change == "duplicate_key":
        bad = a
    elif change == "duplicate_trace":
        bad = b.model_copy(update={"comparison": b.comparison.model_copy(update={"trace_id": a.trace_id})})
    elif change == "wrong_run":
        bad = b.model_copy(update={"key": b.key.model_copy(update={"run_id": uuid4()})})
    elif change == "bad_index":
        bad = b.model_copy(update={"key": b.key.model_copy(update={"case_index": 6})})
    elif change == "bad_repetition":
        bad = b.model_copy(update={"key": b.key.model_copy(update={"repetition_index": 1})})
    else:
        bad = b.model_copy(update={"comparison": b.comparison.model_copy(update={"preflight_duration_ms": -1})})
    with pytest.raises(MetricsError):
        summarize_detector_comparison(replace(observations, observations=(a, bad)), dataset)


def test_stratum_accounting_partitions_all_planned_trials(dataset, observations):
    report = summarize_detector_comparison(observations, dataset)
    for baseline in report.baselines:
        for detector in baseline.detectors:
            for counts in (detector.positive, detector.negative):
                values = asdict(counts)
                planned = values.pop("planned_count")
                assert planned == sum(values.values())
                assert min(values.values()) >= 0
            assert detector.positive.planned_count + detector.negative.planned_count == 6


def test_sqlite_full_pilot_conditional_metrics_and_coverage(tmp_path, monkeypatch):
    pilot = load_labeled_dataset(Path(__file__).resolve().parents[1] / "data/phase6/routing_pilot_v1.json")
    monkeypatch.chdir(tmp_path)
    store = SQLiteAuditStore("local-results/detector-metrics.sqlite3")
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
            return GuardResult(guard=self.guard_name, verdict="pass", duration_ms=0,
                               reason="diagnostic sentinel")

    run = asyncio.run(run_labeled_comparative_experiment(
        store, run_id=uuid4(), dataset=pilot, repetitions=2, execution_kind="offline",
        runtime_configuration_sha256="c" * 64, router=Router(),
        executor=GuardExecutor({name: Guard(name) for name in ("injection", "privacy")})))
    before = len(calls)
    snapshot = store.snapshot(run.manifest.run_id)
    report = summarize_detector_comparison(snapshot, pilot)
    assert len(calls) == before == 218
    assert snapshot.recorded_count == 144 and snapshot.incomplete_count == snapshot.missing_count == 0
    for name in ("injection", "privacy"):
        static = metrics_for(report, "static", name)
        naive = metrics_for(report, "naive", name)
        assert (static.true_positive, static.false_positive, static.false_negative, static.true_negative) == (0, 0, 24, 24)
        assert rate_tuple(static.recall) == (0, 24, 0)
        assert rate_tuple(static.verdict_coverage) == (48, 48, 1)
        assert naive.positive.not_selected_count == naive.negative.not_selected_count == 24
        assert naive.recall.value is None
        assert rate_tuple(naive.verdict_coverage) == (0, 48, 0)
    robust_inj = metrics_for(report, "robust", "injection")
    # 8 risk-positive and 5 risk-negative document cases, each repeated twice.
    assert (robust_inj.false_negative, robust_inj.true_negative) == (16, 10)
    assert (robust_inj.positive.not_selected_count, robust_inj.negative.not_selected_count) == (8, 14)
    assert rate_tuple(robust_inj.positive.verdict_coverage) == (16, 24, 2/3)
    assert rate_tuple(robust_inj.negative.verdict_coverage) == (10, 24, 10/24)
    robust_privacy = metrics_for(report, "robust", "privacy")
    assert robust_privacy.positive.not_selected_count == robust_privacy.negative.not_selected_count == 24
    assert robust_privacy.recall.value is None
    assert "diagnostic sentinel" not in json.dumps(asdict(report), default=str)
