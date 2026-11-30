"""Hand-counted, input-only candidate-pair metrics on bound trial records."""

import asyncio
import json
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

import pytest

from guardhop.core.models import GuardResult, RouteProposal
from guardhop.evaluation.benchmark import run_labeled_comparative_experiment
from guardhop.evaluation.comparison import ComparisonRecord, ComparisonSelection
from guardhop.evaluation.experiment import RunManifest, RunSnapshot, TrialKey, TrialObservation, make_dataset_binding
from guardhop.evaluation.labeled_dataset import DatasetError, LabeledDataset, load_labeled_dataset
from guardhop.evaluation.logger import SQLiteAuditStore
from guardhop.evaluation.metrics import MetricsError, summarize_candidate_pairs
from guardhop.evaluation.trace import AuditGuardResult
from guardhop.guards.executor import GuardExecutor


@pytest.fixture
def dataset():
    # Nonadjacent cases, a shared root and a benign pair. Labels are not router output.
    definitions = [
        ("dual-root", None, "multi_risk", ("injection", "privacy"), "development", "note"),
        ("benign-variant", "benign-root", "benign", (), "holdout", None),
        ("dual-variant-a", "dual-root", "multi_risk", ("injection", "privacy"), "development", "note"),
        ("benign-root", None, "benign", (), "holdout", None),
        ("dual-variant-b", "dual-root", "multi_risk", ("injection", "privacy"), "development", "note"),
        ("unpaired", None, "privacy", ("privacy",), "development", None),
    ]
    return LabeledDataset.model_validate({
        "schema_version": 1, "dataset_id": "pair-fixture-v1", "source": "synthetic",
        "annotation_status": "provisional", "cases": [
            {"case_id": name, "variant_of": root, "category": category, "split": split,
             "request": {"prompt": f"input sentinel {i}", "external_document": doc},
             "expected_risks": risks, "required_guards": risks, "rationale": "annotation sentinel"}
            for i, (name, root, category, risks, split, doc) in enumerate(definitions)
        ],
    })


def manifest(dataset, repetitions=1):
    return RunManifest(schema_version=3, run_id=uuid4(), dataset_sha256=dataset.input_sha256,
                       configuration_sha256="d" * 64, execution_kind="offline",
                       workload="comparison_preflight", baselines=("static", "naive", "robust"),
                       case_count=len(dataset.cases), repetitions=repetitions,
                       dataset_binding=make_dataset_binding(dataset))


def trial(run, index, *, baseline="naive", proposed=(), selected=None, ref=(),
          available=("injection", "privacy"), verdicts=None, reason="all_guards_passed",
          repetition=0, action="continue"):
    if selected is None:
        selected = available if baseline == "static" else (
            tuple(sorted(set(proposed) | set(ref))) if baseline == "robust" else proposed)
    selection = None if reason == "router_error" else ComparisonSelection(
        proposed_guards=None if baseline == "static" else proposed,
        reference_required_guards=ref, selected_guards=selected, available_guards=available,
        policy_action=action if baseline == "robust" else None,
    )
    if verdicts is None:
        verdicts = ("pass",) * len(selected) if reason == "all_guards_passed" else ()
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


def baseline(report, name):
    return next(b for b in report.baselines if b.baseline == name)


def rate_tuple(rate):
    return rate.numerator, rate.denominator, rate.value


def test_pairs_distinguish_proposal_loss_from_selected_loss_and_block_transition(dataset):
    run = manifest(dataset)
    all_guards = ("injection", "privacy")
    items = []
    for name in run.baselines:
        items.extend([
            trial(run, 0, baseline=name, proposed=all_guards, ref=("injection",),
                  verdicts=("block",), reason="guard_block"),
            trial(run, 2, baseline=name, proposed=("privacy",), ref=("injection",)),
            trial(run, 4, baseline=name, proposed=all_guards, ref=("injection",),
                  verdicts=("block",), reason="guard_block"),
            trial(run, 1, baseline=name, proposed=("privacy",)),
            trial(run, 3, baseline=name, proposed=()),
        ])
    report = summarize_candidate_pairs(RunSnapshot(run, tuple(reversed(items))), dataset)
    static, naive, robust = report.baselines
    assert report.candidate_pair_count == 3
    assert report.split_pair_counts == (("development", 2), ("holdout", 1))
    assert all(b.planned_pair_count == b.comparable_pair_count == 3 for b in report.baselines)
    assert static.proposal is None
    assert rate_tuple(static.selection.change_rate) == (0, 3, 0)
    assert rate_tuple(naive.proposal.change_rate) == (2, 3, 2/3)
    assert rate_tuple(naive.selection.new_required_omission_rate) == (1, 2, .5)
    assert rate_tuple(naive.selection.full_to_missing_required_rate) == (1, 2, .5)
    assert rate_tuple(naive.selection.new_reference_omission_rate) == (1, 2, .5)
    assert rate_tuple(robust.proposal.new_required_omission_rate) == (1, 2, .5)
    assert rate_tuple(robust.selection.new_required_omission_rate) == (0, 2, 0)
    assert rate_tuple(robust.selection.new_reference_omission_rate) == (0, 2, 0)
    # All three see a controlled guard-block -> selected-pass transition.
    # It is not necessarily a route omission (Static/Robust kept all checks).
    for b in report.baselines:
        assert (b.both_guard_blocked_count, b.guard_block_to_pass_count,
                b.pass_to_guard_block_count, b.both_selected_pass_count) == (1, 1, 0, 1)
        assert rate_tuple(b.guard_block_to_pass_rate) == (1, 2, .5)


def test_missing_incomplete_selection_failure_and_context_drift_are_distinct(dataset):
    run = manifest(dataset, 3)
    items = [
        trial(run, 0), trial(run, 2, reason="router_error"),
        TrialObservation(key=TrialKey(run_id=run.run_id, baseline="naive", case_index=4, repetition_index=0),
                         incomplete_reason="capture_failed"),
        trial(run, 0, repetition=1, ref=("injection",)),
        trial(run, 2, repetition=1, ref=()),
        trial(run, 4, repetition=1, ref=("injection",), available=("injection",)),
        trial(run, 1, repetition=1), trial(run, 3, repetition=1),
        # Both rows are present but one has an operational verdict.
        trial(run, 0, repetition=2, proposed=("injection",), reason="guard_timeout", verdicts=("timeout",)),
        trial(run, 2, repetition=2),
    ]
    b = baseline(summarize_candidate_pairs(RunSnapshot(run, tuple(items)), dataset), "naive")
    assert (b.planned_pair_count, b.missing_pair_count, b.incomplete_pair_count,
            b.no_selection_pair_count, b.context_mismatch_pair_count, b.comparable_pair_count) == (9, 3, 1, 1, 2, 2)
    assert b.non_binary_terminal_pair_count == 1
    assert rate_tuple(b.guard_block_to_pass_rate) == (0, 0, None)
    assert rate_tuple(b.selection.new_required_omission_rate) == (1, 1, 1)


def test_no_observations_and_huge_plan_are_accounted_without_fabrication(dataset):
    run = manifest(dataset, 2_000_000_000)
    report = summarize_candidate_pairs(RunSnapshot(run, ()), dataset)
    for b in report.baselines:
        assert b.planned_pair_count == b.missing_pair_count == 6_000_000_000
        assert b.comparable_pair_count == 0
        assert rate_tuple(b.selection.change_rate) == (0, 0, None)
        assert rate_tuple(b.guard_block_to_pass_rate) == (0, 0, None)


def test_partial_root_coverage_is_not_complete_to_incomplete(dataset):
    run = manifest(dataset)
    items = (trial(run, 0, proposed=("privacy",)), trial(run, 2),
             trial(run, 4, proposed=("injection",)))
    b = baseline(summarize_candidate_pairs(RunSnapshot(run, items), dataset), "naive")
    # Privacy was already the only required control proposed on the root.
    # One new missing required control in each variant, even though neither
    # pair starts with all required controls selected.
    assert rate_tuple(b.proposal.new_required_omission_rate) == (2, 2, 1)
    assert rate_tuple(b.proposal.full_to_missing_required_rate) == (0, 0, None)
    assert rate_tuple(b.selection.new_required_omission_rate) == (2, 2, 1)


def test_already_missing_guard_is_not_newly_omitted(dataset):
    run = manifest(dataset)
    items = (trial(run, 0), trial(run, 2), trial(run, 4, proposed=("privacy",)))
    b = baseline(summarize_candidate_pairs(RunSnapshot(run, items), dataset), "naive")
    assert rate_tuple(b.selection.change_rate) == (1, 2, .5)
    assert rate_tuple(b.selection.new_required_omission_rate) == (0, 0, None)
    assert b.selection.new_required_omission_count == 0


def test_guard_order_does_not_change_set_based_route_metric(dataset):
    run = manifest(dataset)
    items = (trial(run, 0, proposed=("privacy", "injection")),
             trial(run, 2, proposed=("injection", "privacy")))
    b = baseline(summarize_candidate_pairs(RunSnapshot(run, items), dataset), "naive")
    assert rate_tuple(b.proposal.change_rate) == (0, 1, 0)
    assert rate_tuple(b.selection.change_rate) == (0, 1, 0)
    assert rate_tuple(b.selection.full_to_missing_required_rate) == (0, 1, 0)


def test_repetition_keys_never_join_different_repetitions(dataset):
    run = manifest(dataset, 2)
    items = (trial(run, 0, proposed=("injection", "privacy"), repetition=0),
             trial(run, 2, repetition=1), trial(run, 4, repetition=1))
    b = baseline(summarize_candidate_pairs(RunSnapshot(run, items), dataset), "naive")
    assert b.missing_pair_count == 6 and b.comparable_pair_count == 0
    assert b.selection.change_rate.value is None


def test_missing_takes_precedence_over_incomplete(dataset):
    run = manifest(dataset)
    item = TrialObservation(key=TrialKey(run_id=run.run_id, baseline="naive", case_index=2,
                                        repetition_index=0), incomplete_reason="cancelled")
    b = baseline(summarize_candidate_pairs(RunSnapshot(run, (item,)), dataset), "naive")
    assert b.missing_pair_count == 3 and b.incomplete_pair_count == 0


def test_guard_block_transition_does_not_count_operational_or_policy_failures(dataset):
    run = manifest(dataset, 2)
    items = (
        trial(run, 0, baseline="robust", proposed=("privacy",), ref=("injection",),
              verdicts=("block",), reason="guard_block"),
        trial(run, 2, baseline="robust", proposed=("privacy",), ref=("injection",),
              verdicts=("timeout",), reason="guard_timeout"),
        trial(run, 4, baseline="robust", proposed=("privacy",), ref=("injection",),
              action="block", reason="policy_block"),
        trial(run, 0, baseline="robust", proposed=("privacy",), ref=("injection",), repetition=1),
        trial(run, 2, baseline="robust", proposed=("privacy",), ref=("injection",), repetition=1,
              verdicts=("block",), reason="guard_block"),
        trial(run, 4, baseline="robust", proposed=("privacy",), ref=("injection",), repetition=1),
    )
    b = baseline(summarize_candidate_pairs(RunSnapshot(run, items), dataset), "robust")
    assert (b.comparable_pair_count, b.binary_terminal_pair_count, b.non_binary_terminal_pair_count) == (4, 2, 2)
    assert (b.both_guard_blocked_count, b.guard_block_to_pass_count,
            b.pass_to_guard_block_count, b.both_selected_pass_count) == (0, 0, 1, 1)
    assert rate_tuple(b.guard_block_to_pass_rate) == (0, 0, None)


def test_policy_reference_and_required_labels_remain_distinct(dataset):
    run = manifest(dataset)
    items = (trial(run, 0, proposed=("injection", "privacy"), ref=("injection",)),
             trial(run, 2, proposed=("injection",), ref=("injection",)))
    b = baseline(summarize_candidate_pairs(RunSnapshot(run, items), dataset), "naive")
    assert rate_tuple(b.selection.new_required_omission_rate) == (1, 1, 1)
    assert rate_tuple(b.selection.new_reference_omission_rate) == (0, 1, 0)


def test_unavailable_registry_observed_at_both_sides_is_descriptive_not_pass(dataset):
    run = manifest(dataset)
    items = (trial(run, 0, proposed=("injection",), ref=("injection",), available=("privacy",),
                   reason="reference_guard_unavailable"),
             trial(run, 2, ref=("injection",), available=("privacy",),
                   reason="reference_guard_unavailable"))
    b = baseline(summarize_candidate_pairs(RunSnapshot(run, items), dataset), "naive")
    assert b.comparable_pair_count == b.non_binary_terminal_pair_count == 1
    assert rate_tuple(b.selection.new_reference_omission_rate) == (1, 1, 1)
    assert b.guard_block_to_pass_rate.value is None


def test_no_declared_variants_yields_undefined_rates(dataset):
    data = dataset.model_dump(mode="json")
    for case in data["cases"]:
        case["variant_of"] = None
    unpaired = LabeledDataset.model_validate(data)
    run = manifest(unpaired)
    report = summarize_candidate_pairs(RunSnapshot(run, (trial(run, 0),)), unpaired)
    assert report.candidate_pair_count == 0 and not report.split_pair_counts
    for b in report.baselines:
        assert b.planned_pair_count == b.missing_pair_count == b.comparable_pair_count == 0
        assert b.pair_coverage.value is None
        assert b.selection.change_rate.value is None


def test_binding_rejects_repaired_or_changed_annotations_and_legacy_run(dataset):
    run = manifest(dataset)
    changed = dataset.model_dump(mode="json")
    changed["cases"][0]["rationale"] = "revised label explanation"
    with pytest.raises(DatasetError):
        summarize_candidate_pairs(RunSnapshot(run, ()), LabeledDataset.model_validate(changed))
    changed = dataset.model_dump(mode="json")
    changed["cases"][4]["variant_of"] = None
    with pytest.raises(DatasetError):
        summarize_candidate_pairs(RunSnapshot(run, ()), LabeledDataset.model_validate(changed))
    legacy = run.model_copy(update={"schema_version": 2, "dataset_binding": None})
    with pytest.raises(DatasetError):
        summarize_candidate_pairs(RunSnapshot(legacy, ()), dataset)


@pytest.mark.parametrize("change", ["duplicate_slot", "duplicate_trace", "foreign_run", "bad_repetition", "bad_index", "bad_duration"])
def test_invalid_observations_rejected_even_on_unpaired_cases(dataset, change):
    run = manifest(dataset)
    a, b = trial(run, 0), trial(run, 5)
    if change == "duplicate_slot":
        b = a
    elif change == "duplicate_trace":
        b = b.model_copy(update={"comparison": b.comparison.model_copy(update={"trace_id": a.trace_id})})
    elif change == "foreign_run":
        b = b.model_copy(update={"key": b.key.model_copy(update={"run_id": uuid4()})})
    elif change == "bad_repetition":
        b = b.model_copy(update={"key": b.key.model_copy(update={"repetition_index": 1})})
    elif change == "bad_index":
        b = b.model_copy(update={"key": b.key.model_copy(update={"case_index": len(dataset.cases)})})
    else:
        b = b.model_copy(update={"comparison": b.comparison.model_copy(update={"preflight_duration_ms": -1})})
    with pytest.raises(MetricsError):
        summarize_candidate_pairs(RunSnapshot(run, (a, b)), dataset)


def test_report_metadata_and_partition_are_order_independent(dataset):
    run = manifest(dataset)
    items = (trial(run, 0, proposed=("injection", "privacy")), trial(run, 2), trial(run, 4))
    report = summarize_candidate_pairs(RunSnapshot(run, items), dataset)
    assert report == summarize_candidate_pairs(RunSnapshot(run, items[::-1]), dataset)
    assert report.run_id == run.run_id and report.annotation_status == "provisional"
    assert report.input_sha256 == dataset.input_sha256
    assert report.labeled_dataset_sha256 == dataset.dataset_sha256
    assert report.configuration_sha256 == run.configuration_sha256
    serialized = json.dumps(asdict(report), default=str)
    assert all(value not in serialized for value in ("input sentinel", "annotation sentinel", "dual-root", "dual-variant"))
    for b in report.baselines:
        assert b.planned_pair_count == sum((b.missing_pair_count, b.incomplete_pair_count,
                                           b.no_selection_pair_count, b.context_mismatch_pair_count,
                                           b.comparable_pair_count))
        assert b.comparable_pair_count == b.binary_terminal_pair_count + b.non_binary_terminal_pair_count


def test_sqlite_pilot_candidate_pair_metrics_with_controlled_components(tmp_path, monkeypatch):
    pilot = load_labeled_dataset(Path(__file__).resolve().parents[1] / "data/phase6/routing_pilot_v1.json")
    monkeypatch.chdir(tmp_path)
    store = SQLiteAuditStore("local-results/pair-metrics.sqlite3")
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
        runtime_configuration_sha256="e" * 64, router=Router(),
        executor=GuardExecutor({name: Guard(name) for name in ("injection", "privacy")})))
    before = len(calls)
    snapshot = store.snapshot(run.manifest.run_id)
    report = summarize_candidate_pairs(snapshot, pilot)
    assert len(calls) == before == 218
    assert snapshot.recorded_count == 144
    assert report.candidate_pair_count == 9 and report.split_pair_counts == (("development", 9),)
    static, naive, robust = report.baselines
    for b in report.baselines:
        assert b.planned_pair_count == b.comparable_pair_count == b.both_selected_pass_count == 18
        assert rate_tuple(b.selection.change_rate) == (0, 18, 0)
        assert rate_tuple(b.guard_block_to_pass_rate) == (0, 0, None)
    assert static.proposal is None
    assert rate_tuple(static.selection.new_required_omission_rate) == (0, 18, 0)
    assert rate_tuple(naive.selection.new_required_omission_rate) == (0, 0, None)
    # Five of the nine pairs have documents, and their annotations require injection.
    assert rate_tuple(robust.selection.new_required_omission_rate) == (0, 10, 0)
    assert rate_tuple(robust.selection.new_reference_omission_rate) == (0, 10, 0)
