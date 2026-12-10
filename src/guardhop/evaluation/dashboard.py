"""Read-only, metadata-only projection for a historical comparison dashboard.

The metrics engine owns all statistical definitions. This module joins its
three bound reports and publishes an explicit, versioned JSON-shaped view.
It neither reads files nor invokes a router, guard, policy engine or provider.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from guardhop.core.models import Baseline
from guardhop.evaluation.experiment import RunSnapshot
from guardhop.evaluation.labeled_dataset import LabeledDataset
from guardhop.evaluation.metrics import (
    BaselineMetrics, BaselinePairMetrics, DetectorMetrics, DetectorRiskCounts,
    PairRouteMetrics, Rate, summarize_candidate_pairs, summarize_comparison,
    summarize_detector_comparison,
)


@dataclass(frozen=True)
class DashboardRun:
    """Identity, declared provenance and completeness, not a live health signal."""

    run_id: UUID
    dataset_id: str
    input_sha256: str
    labeled_dataset_sha256: str
    configuration_sha256: str
    annotation_status: Literal["provisional"]
    execution_kind: Literal["offline", "real"]
    workload: Literal["comparison_preflight"]
    case_count: int
    repetitions: int
    split_case_counts: tuple[tuple[str, int], ...]
    candidate_pair_count: int
    split_pair_counts: tuple[tuple[str, int], ...]
    expected_count: int
    recorded_count: int
    incomplete_count: int
    missing_count: int

    @property
    def snapshot_complete(self) -> bool:
        return self.incomplete_count == self.missing_count == 0


@dataclass(frozen=True)
class DashboardBaseline:
    """Three typed views of the same baseline in the same bound run."""

    baseline: Baseline
    descriptive: BaselineMetrics
    detectors: tuple[DetectorMetrics, ...]
    candidate_pairs: BaselinePairMetrics


@dataclass(frozen=True)
class DashboardReadModel:
    """Immutable projection built by :func:`build_dashboard_read_model`."""

    run: DashboardRun
    baselines: tuple[DashboardBaseline, ...]
    schema_version: Literal[1] = 1

    def to_payload(self) -> dict[str, object]:
        """Return a fresh JSON-compatible v1 payload, with undefined values null.

        Use an explicit allowlist, not a dump of the snapshot, dataset, or
        arbitrary object attributes. Every rate retains its two counts.
        """
        run = self.run
        return {
            "schema_version": self.schema_version,
            "run": {
                "run_id": str(run.run_id),
                "dataset_id": run.dataset_id,
                "input_sha256": run.input_sha256,
                "labeled_dataset_sha256": run.labeled_dataset_sha256,
                "configuration_sha256": run.configuration_sha256,
                "annotation_status": run.annotation_status,
                "execution_kind": run.execution_kind,
                "workload": run.workload,
                "source": "historical_snapshot",
                "llm_adapter_invoked": False,
                "case_count": run.case_count,
                "repetitions": run.repetitions,
                "split_case_counts": dict(run.split_case_counts),
                "candidate_pair_count": run.candidate_pair_count,
                "split_pair_counts": dict(run.split_pair_counts),
                "expected_count": run.expected_count,
                "recorded_count": run.recorded_count,
                "incomplete_count": run.incomplete_count,
                "missing_count": run.missing_count,
                "snapshot_complete": run.snapshot_complete,
            },
            "baselines": [
                {"baseline": row.baseline, "descriptive": _descriptive(row.descriptive),
                 "detectors": [_detector(detector) for detector in row.detectors],
                 "candidate_pairs": _pairs(row.candidate_pairs)}
                for row in self.baselines
            ],
        }


def _rate(rate: Rate) -> dict[str, int | float | None]:
    return {"numerator": rate.numerator, "denominator": rate.denominator, "value": rate.value}


def _descriptive(row: BaselineMetrics) -> dict[str, object]:
    return {
        "planned_count": row.planned_count,
        "recorded_count": row.recorded_count,
        "incomplete_count": row.incomplete_count,
        "missing_count": row.missing_count,
        "selection_count": row.selection_count,
        "selected_checks_passed_count": row.selected_checks_passed_count,
        "guard_blocked_count": row.guard_blocked_count,
        "policy_blocked_count": row.policy_blocked_count,
        "operational_error_count": row.operational_error_count,
        "zero_selected_checks_passed_count": row.zero_selected_checks_passed_count,
        "oracle_unavailable_count": row.oracle_unavailable_count,
        "reference_unavailable_count": row.reference_unavailable_count,
        "oracle_route_omission_rate": _rate(row.oracle_route_omission_rate),
        "oracle_passed_execution_omission_rate": _rate(row.oracle_passed_execution_omission_rate),
        "policy_route_omission_rate": _rate(row.policy_route_omission_rate),
        "policy_passed_execution_omission_rate": _rate(row.policy_passed_execution_omission_rate),
        "benign_overrouting_rate": _rate(row.benign_overrouting_rate),
        "operational_error_rate": _rate(row.operational_error_rate),
        "selected_guard_count": row.selected_guard_count,
        "attempted_guard_count": row.attempted_guard_count,
        "mean_selected_guards": row.mean_selected_guards,
        "mean_attempted_guards": row.mean_attempted_guards,
        "guard_pass_count": row.guard_pass_count,
        "guard_block_count": row.guard_block_count,
        "guard_error_count": row.guard_error_count,
        "guard_timeout_count": row.guard_timeout_count,
        "latency": {"sample_count": row.latency.sample_count,
                    "p50_ms": row.latency.p50_ms, "p95_ms": row.latency.p95_ms},
        "reason_counts": dict(row.reason_counts),
        "incomplete_reason_counts": dict(row.incomplete_reason_counts),
    }


def _risk_counts(row: DetectorRiskCounts) -> dict[str, object]:
    return {
        "planned_count": row.planned_count,
        "pass_count": row.pass_count,
        "block_count": row.block_count,
        "error_count": row.error_count,
        "timeout_count": row.timeout_count,
        "no_selection_count": row.no_selection_count,
        "unavailable_count": row.unavailable_count,
        "not_selected_count": row.not_selected_count,
        "selected_not_attempted_count": row.selected_not_attempted_count,
        "incomplete_count": row.incomplete_count,
        "missing_count": row.missing_count,
        "verdict_count": row.verdict_count,
        "attempted_count": row.attempted_count,
        "verdict_coverage": _rate(row.verdict_coverage),
        "attempt_coverage": _rate(row.attempt_coverage),
    }


def _detector(row: DetectorMetrics) -> dict[str, object]:
    return {
        "guard": row.guard,
        "positive": _risk_counts(row.positive),
        "negative": _risk_counts(row.negative),
        "true_positive": row.true_positive,
        "false_positive": row.false_positive,
        "false_negative": row.false_negative,
        "true_negative": row.true_negative,
        "precision": _rate(row.precision),
        "recall": _rate(row.recall),
        "false_positive_rate": _rate(row.false_positive_rate),
        "specificity": _rate(row.specificity),
        "f1_score": _rate(row.f1_score),
        "accuracy": _rate(row.accuracy),
        "verdict_coverage": _rate(row.verdict_coverage),
        "attempt_coverage": _rate(row.attempt_coverage),
    }


def _pair_route(row: PairRouteMetrics) -> dict[str, object]:
    return {
        "compared_count": row.compared_count,
        "changed_count": row.changed_count,
        "required_opportunity_count": row.required_opportunity_count,
        "new_required_omission_count": row.new_required_omission_count,
        "fully_covered_required_root_count": row.fully_covered_required_root_count,
        "full_to_missing_required_count": row.full_to_missing_required_count,
        "reference_opportunity_count": row.reference_opportunity_count,
        "new_reference_omission_count": row.new_reference_omission_count,
        "change_rate": _rate(row.change_rate),
        "new_required_omission_rate": _rate(row.new_required_omission_rate),
        "full_to_missing_required_rate": _rate(row.full_to_missing_required_rate),
        "new_reference_omission_rate": _rate(row.new_reference_omission_rate),
    }


def _pairs(row: BaselinePairMetrics) -> dict[str, object]:
    return {
        "planned_pair_count": row.planned_pair_count,
        "missing_pair_count": row.missing_pair_count,
        "incomplete_pair_count": row.incomplete_pair_count,
        "no_selection_pair_count": row.no_selection_pair_count,
        "context_mismatch_pair_count": row.context_mismatch_pair_count,
        "comparable_pair_count": row.comparable_pair_count,
        "proposal": None if row.proposal is None else _pair_route(row.proposal),
        "selection": _pair_route(row.selection),
        "both_guard_blocked_count": row.both_guard_blocked_count,
        "guard_block_to_pass_count": row.guard_block_to_pass_count,
        "pass_to_guard_block_count": row.pass_to_guard_block_count,
        "both_selected_pass_count": row.both_selected_pass_count,
        "binary_terminal_pair_count": row.binary_terminal_pair_count,
        "non_binary_terminal_pair_count": row.non_binary_terminal_pair_count,
        "pair_coverage": _rate(row.pair_coverage),
        "guard_block_to_pass_rate": _rate(row.guard_block_to_pass_rate),
    }


def build_dashboard_read_model(snapshot: RunSnapshot, dataset: LabeledDataset) -> DashboardReadModel:
    """Build from one snapshot and its exact bound dataset; reject invalid input.

    Reuse the public metrics functions and their validation. Errors propagate
    (including DatasetError and MetricsError); no partial or synthetic fallback
    report. Incomplete/missing trials in a valid snapshot are legitimate data.
    """
    descriptive = summarize_comparison(snapshot, dataset)
    detectors = summarize_detector_comparison(snapshot, dataset)
    pairs = summarize_candidate_pairs(snapshot, dataset)
    by_detector = {row.baseline: row.detectors for row in detectors.baselines}
    by_pair = {row.baseline: row for row in pairs.baselines}
    run = DashboardRun(
        run_id=descriptive.run_id, dataset_id=descriptive.dataset_id,
        input_sha256=descriptive.input_sha256, labeled_dataset_sha256=descriptive.labeled_dataset_sha256,
        configuration_sha256=descriptive.configuration_sha256,
        annotation_status=descriptive.annotation_status, execution_kind=descriptive.execution_kind,
        workload=descriptive.workload, case_count=descriptive.case_count, repetitions=descriptive.repetitions,
        split_case_counts=descriptive.split_case_counts, candidate_pair_count=pairs.candidate_pair_count,
        split_pair_counts=pairs.split_pair_counts, expected_count=descriptive.expected_count,
        recorded_count=descriptive.recorded_count, incomplete_count=descriptive.incomplete_count,
        missing_count=descriptive.missing_count,
    )
    return DashboardReadModel(
        run=run,
        baselines=tuple(DashboardBaseline(row.baseline, row, by_detector[row.baseline], by_pair[row.baseline])
                        for row in descriptive.baselines),
    )
