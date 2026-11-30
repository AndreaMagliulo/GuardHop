"""Descriptive metrics for bound input-only experiments, never LLM outcomes."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from guardhop.core.models import Baseline, GuardVerdict
from guardhop.evaluation.comparison import ComparisonRecord
from guardhop.evaluation.experiment import RunManifest, RunSnapshot, TrialObservation, verify_labeled_dataset
from guardhop.evaluation.labeled_dataset import LabeledCase, LabeledDataset


class MetricsError(ValueError):
    """Invalid local observation set; do not expose raw validation details."""


@dataclass(frozen=True)
class Rate:
    numerator: int
    denominator: int

    @property
    def value(self) -> float | None:
        return self.numerator / self.denominator if self.denominator else None


@dataclass(frozen=True)
class LatencySummary:
    sample_count: int
    p50_ms: float | None
    p95_ms: float | None


@dataclass(frozen=True)
class BaselineMetrics:
    baseline: Baseline
    planned_count: int
    recorded_count: int
    incomplete_count: int
    missing_count: int
    selection_count: int
    selected_checks_passed_count: int
    guard_blocked_count: int
    policy_blocked_count: int
    operational_error_count: int
    zero_selected_checks_passed_count: int
    oracle_unavailable_count: int
    reference_unavailable_count: int
    oracle_route_omission_rate: Rate
    oracle_passed_execution_omission_rate: Rate
    policy_route_omission_rate: Rate
    policy_passed_execution_omission_rate: Rate
    benign_overrouting_rate: Rate
    selected_guard_count: int
    attempted_guard_count: int
    guard_pass_count: int
    guard_block_count: int
    guard_error_count: int
    guard_timeout_count: int
    latency: LatencySummary
    reason_counts: tuple[tuple[str, int], ...]
    incomplete_reason_counts: tuple[tuple[str, int], ...]

    @property
    def operational_error_rate(self) -> Rate:
        return Rate(self.operational_error_count, self.recorded_count)

    @property
    def mean_selected_guards(self) -> float | None:
        return self.selected_guard_count / self.selection_count if self.selection_count else None

    @property
    def mean_attempted_guards(self) -> float | None:
        return self.attempted_guard_count / self.recorded_count if self.recorded_count else None


@dataclass(frozen=True)
class ComparisonMetrics:
    """Metadata-only descriptive report over a single verified run snapshot."""

    schema_version: Literal[1]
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
    expected_count: int
    recorded_count: int
    incomplete_count: int
    missing_count: int
    baselines: tuple[BaselineMetrics, ...]


def _latency(records: list[ComparisonRecord]) -> LatencySummary:
    # Nearest rank on observed terminal durations, including errors and blocks.
    values = sorted(record.preflight_duration_ms for record in records)
    n = len(values)
    if not n:
        return LatencySummary(0, None, None)
    return LatencySummary(n, values[(50 * n + 99) // 100 - 1],
                          values[(95 * n + 99) // 100 - 1])


def _validated_observations(snapshot: RunSnapshot, run: RunManifest) -> dict[Baseline, list[TrialObservation]]:
    """Validate even hand-built snapshots; no silent double-counting or bad joins."""
    groups: dict[Baseline, list[TrialObservation]] = {baseline: [] for baseline in run.baselines}
    keys: set[tuple[int, Baseline, int]] = set()
    traces: set[UUID] = set()
    try:
        if type(snapshot.observations) is not tuple:
            raise ValueError("Invalid snapshot observations")
        for original in snapshot.observations:
            if type(original) is not TrialObservation:
                raise ValueError("Invalid observation type")
            item = TrialObservation.model_validate_json(original.model_dump_json(warnings=False))
            key = item.key
            slot = (key.case_index, key.baseline, key.repetition_index)
            if (key.run_id != run.run_id or key.baseline not in groups
                    or key.case_index >= run.case_count or key.repetition_index >= run.repetitions
                    or item.audit is not None or slot in keys):
                raise ValueError("Invalid or duplicate trial slot")
            keys.add(slot)
            if item.trace_id is not None:
                if item.trace_id in traces:
                    raise ValueError("Duplicate trace identifier")
                traces.add(item.trace_id)
            groups[key.baseline].append(item)
    except Exception:
        raise MetricsError("Invalid comparative observations") from None
    return groups


def _summarize_baseline(baseline: Baseline, planned: int, observations: list[TrialObservation],
                        cases: tuple[LabeledCase, ...]) -> BaselineMetrics:
    records: list[ComparisonRecord] = []
    statuses: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    incomplete: Counter[str] = Counter()
    verdicts: Counter[GuardVerdict] = Counter()
    # Each entry counts eligible trials and trials with at least one omission/extra.
    denominators: Counter[str] = Counter()
    numerators: Counter[str] = Counter()
    selection_count = selected_count = attempted_count = zero_passed = 0
    oracle_unavailable = reference_unavailable = 0

    def measure(name: str, eligible: bool, condition: bool) -> None:
        if eligible:
            denominators[name] += 1
            numerators[name] += int(condition)

    for item in observations:
        record = item.comparison
        if record is None:
            if item.incomplete_reason is None:
                raise MetricsError("Missing incomplete reason")
            incomplete[item.incomplete_reason] += 1
            continue
        records.append(record)
        statuses[record.status] += 1
        reasons[record.reason_code] += 1
        attempted_count += len(record.attempted_guards)
        verdicts.update(result.verdict for result in record.guard_results)
        selection = record.selection
        if selection is None:
            continue
        case = cases[item.key.case_index]
        required = set(case.required_guards)
        reference = set(selection.reference_required_guards)
        selected = set(selection.selected_guards)
        available = set(selection.available_guards)
        selection_count += 1
        selected_count += len(selected)
        oracle_unavailable += int(bool(required - available))
        reference_unavailable += int(bool(reference - available))
        measure("oracle_route", bool(required), bool(required - selected))
        measure("policy_route", bool(reference), bool(reference - selected))
        measure("benign_extra", case.category == "benign", bool(selected - required))
        if record.status == "selected_checks_passed":
            # Earlier block/timeout/error is not a successful incomplete execution.
            passed = {result.guard for result in record.guard_results if result.verdict is GuardVerdict.PASS}
            zero_passed += int(not selected)
            measure("oracle_passed", bool(required), bool(required - passed))
            measure("policy_passed", bool(reference), bool(reference - passed))

    def rate(name: str) -> Rate:
        return Rate(numerators[name], denominators[name])

    return BaselineMetrics(
        baseline=baseline, planned_count=planned, recorded_count=len(records),
        incomplete_count=sum(incomplete.values()), missing_count=planned - len(observations),
        selection_count=selection_count, selected_checks_passed_count=statuses["selected_checks_passed"],
        guard_blocked_count=statuses["guard_blocked"], policy_blocked_count=statuses["policy_blocked"],
        operational_error_count=statuses["operational_error"], zero_selected_checks_passed_count=zero_passed,
        oracle_unavailable_count=oracle_unavailable, reference_unavailable_count=reference_unavailable,
        oracle_route_omission_rate=rate("oracle_route"), oracle_passed_execution_omission_rate=rate("oracle_passed"),
        policy_route_omission_rate=rate("policy_route"), policy_passed_execution_omission_rate=rate("policy_passed"),
        benign_overrouting_rate=rate("benign_extra"), selected_guard_count=selected_count,
        attempted_guard_count=attempted_count, guard_pass_count=verdicts[GuardVerdict.PASS],
        guard_block_count=verdicts[GuardVerdict.BLOCK], guard_error_count=verdicts[GuardVerdict.ERROR],
        guard_timeout_count=verdicts[GuardVerdict.TIMEOUT], latency=_latency(records),
        reason_counts=tuple(sorted(reasons.items())), incomplete_reason_counts=tuple(sorted(incomplete.items())),
    )


def summarize_comparison(snapshot: RunSnapshot, dataset: LabeledDataset) -> ComparisonMetrics:
    """Aggregate a consistent bound v3 snapshot without executing any component.

    Missing and incomplete trials have no fabricated selection or latency.
    Route omissions are descriptive, not proof of unsafe model forwarding.
    The dataset binding is verified before any join; DatasetError propagates.
    """
    if type(snapshot) is not RunSnapshot:
        raise MetricsError("Expected a run snapshot")
    cases = verify_labeled_dataset(snapshot.manifest, dataset)
    run = RunManifest.model_validate_json(snapshot.manifest.model_dump_json(warnings=False))
    binding = run.dataset_binding
    if binding is None:  # Binding verification above guarantees this for valid inputs.
        raise MetricsError("Expected a labeled comparative run")
    groups = _validated_observations(snapshot, run)
    planned = run.case_count * run.repetitions
    baselines = tuple(_summarize_baseline(baseline, planned, groups[baseline], cases) for baseline in run.baselines)
    return ComparisonMetrics(
        schema_version=1, run_id=run.run_id, dataset_id=binding.dataset_id,
        input_sha256=run.dataset_sha256, labeled_dataset_sha256=binding.labeled_dataset_sha256,
        configuration_sha256=run.configuration_sha256, annotation_status=binding.annotation_status,
        execution_kind=run.execution_kind, workload="comparison_preflight", case_count=run.case_count,
        repetitions=run.repetitions, split_case_counts=tuple(sorted(Counter(case.split for case in cases).items())),
        expected_count=run.expected_count, recorded_count=sum(b.recorded_count for b in baselines),
        incomplete_count=sum(b.incomplete_count for b in baselines), missing_count=sum(b.missing_count for b in baselines),
        baselines=baselines,
    )
