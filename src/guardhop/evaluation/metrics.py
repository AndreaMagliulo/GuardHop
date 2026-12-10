"""Descriptive metrics for bound input-only experiments, never LLM outcomes."""

from __future__ import annotations

from collections import Counter
from collections.abc import Set
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from guardhop.core.models import Baseline, GuardName, GuardVerdict
from guardhop.evaluation.comparison import ComparisonRecord
from guardhop.evaluation.experiment import RunManifest, RunSnapshot, TrialObservation, verify_labeled_dataset
from guardhop.evaluation.labeled_dataset import LabeledCase, LabeledDataset, PilotGuard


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


def validate_bound_comparison_snapshot(snapshot: RunSnapshot, dataset: LabeledDataset) -> tuple[
    RunManifest, tuple[LabeledCase, ...], dict[Baseline, list[TrialObservation]],
]:
    """Validate the common bound snapshot for metrics and historical projections."""
    if type(snapshot) is not RunSnapshot:
        raise MetricsError("Expected a run snapshot")
    cases = verify_labeled_dataset(snapshot.manifest, dataset)
    run = RunManifest.model_validate_json(snapshot.manifest.model_dump_json(warnings=False))
    return run, cases, _validated_observations(snapshot, run)


def summarize_comparison(snapshot: RunSnapshot, dataset: LabeledDataset) -> ComparisonMetrics:
    """Aggregate a consistent bound v3 snapshot without executing any component.

    Missing and incomplete trials have no fabricated selection or latency.
    Route omissions are descriptive, not proof of unsafe model forwarding.
    The dataset binding is verified before any join; DatasetError propagates.
    """
    run, cases, groups = validate_bound_comparison_snapshot(snapshot, dataset)
    binding = run.dataset_binding
    if binding is None:  # Binding verification guarantees this for valid inputs.
        raise MetricsError("Expected a labeled comparative run")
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


# Detector metrics concern observed input-check verdicts, not route obligations.
_LABELED_DETECTORS: tuple[PilotGuard, ...] = ("injection", "privacy")


@dataclass(frozen=True)
class DetectorRiskCounts:
    """Disjoint trial outcomes for one detector and one risk-label stratum."""

    planned_count: int
    pass_count: int
    block_count: int
    error_count: int
    timeout_count: int
    no_selection_count: int
    unavailable_count: int
    not_selected_count: int
    selected_not_attempted_count: int
    incomplete_count: int
    missing_count: int

    @property
    def verdict_count(self) -> int:
        return self.pass_count + self.block_count

    @property
    def attempted_count(self) -> int:
        return self.verdict_count + self.error_count + self.timeout_count

    @property
    def verdict_coverage(self) -> Rate:
        return Rate(self.verdict_count, self.planned_count)

    @property
    def attempt_coverage(self) -> Rate:
        return Rate(self.attempted_count, self.planned_count)


@dataclass(frozen=True)
class DetectorMetrics:
    """Conditional confusion matrix with coverage for both label strata."""

    guard: PilotGuard
    positive: DetectorRiskCounts
    negative: DetectorRiskCounts

    @property
    def true_positive(self) -> int:
        return self.positive.block_count

    @property
    def false_negative(self) -> int:
        return self.positive.pass_count

    @property
    def false_positive(self) -> int:
        return self.negative.block_count

    @property
    def true_negative(self) -> int:
        return self.negative.pass_count

    @property
    def precision(self) -> Rate:
        return Rate(self.true_positive, self.true_positive + self.false_positive)

    @property
    def recall(self) -> Rate:
        return Rate(self.true_positive, self.positive.verdict_count)

    @property
    def false_positive_rate(self) -> Rate:
        return Rate(self.false_positive, self.negative.verdict_count)

    @property
    def specificity(self) -> Rate:
        return Rate(self.true_negative, self.negative.verdict_count)

    @property
    def f1_score(self) -> Rate:
        tp2 = 2 * self.true_positive
        return Rate(tp2, tp2 + self.false_positive + self.false_negative)

    @property
    def accuracy(self) -> Rate:
        return Rate(self.true_positive + self.true_negative,
                    self.positive.verdict_count + self.negative.verdict_count)

    @property
    def verdict_coverage(self) -> Rate:
        return Rate(self.positive.verdict_count + self.negative.verdict_count,
                    self.positive.planned_count + self.negative.planned_count)

    @property
    def attempt_coverage(self) -> Rate:
        return Rate(self.positive.attempted_count + self.negative.attempted_count,
                    self.positive.planned_count + self.negative.planned_count)


@dataclass(frozen=True)
class BaselineDetectorMetrics:
    baseline: Baseline
    detectors: tuple[DetectorMetrics, ...]


@dataclass(frozen=True)
class DetectorComparisonMetrics:
    """One bound input-only run; no content or end-to-end attack outcomes."""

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
    baselines: tuple[BaselineDetectorMetrics, ...]


def comparison_guard_state(item: TrialObservation, guard: GuardName) -> str:
    """Classify a validated recorded or incomplete trial without inventing a verdict."""
    record = item.comparison
    if record is None:
        return "incomplete"
    # A recorded verdict takes priority over non-execution explanations.
    for result in record.guard_results:
        if result.guard == guard:
            return result.verdict.value
    selection = record.selection
    if selection is None:
        return "no_selection"
    if guard not in selection.available_guards:
        return "unavailable"
    if guard not in selection.selected_guards:
        return "not_selected"
    # Selection is not evidence that an invocation took place. Includes early
    # stops, pre-execution failures and executor missing_guard outcomes.
    return "selected_not_attempted"


def _risk_counts(planned: int, counts: Counter[str]) -> DetectorRiskCounts:
    return DetectorRiskCounts(
        planned_count=planned, pass_count=counts["pass"], block_count=counts["block"],
        error_count=counts["error"], timeout_count=counts["timeout"],
        no_selection_count=counts["no_selection"], unavailable_count=counts["unavailable"],
        not_selected_count=counts["not_selected"],
        selected_not_attempted_count=counts["selected_not_attempted"],
        incomplete_count=counts["incomplete"], missing_count=planned - sum(counts.values()),
    )


def _summarize_detector(guard: PilotGuard, observations: list[TrialObservation],
                        cases: tuple[LabeledCase, ...], repetitions: int) -> DetectorMetrics:
    # A required control (e.g. on a benign document) need not have a positive
    # risk label. Absence of one risk is a negative for that detector only.
    labels = tuple(guard in case.expected_risks for case in cases)
    planned_positive = sum(labels) * repetitions
    positive: Counter[str] = Counter()
    negative: Counter[str] = Counter()
    for item in observations:
        counts = positive if labels[item.key.case_index] else negative
        counts[comparison_guard_state(item, guard)] += 1
    return DetectorMetrics(
        guard=guard, positive=_risk_counts(planned_positive, positive),
        negative=_risk_counts(len(cases) * repetitions - planned_positive, negative),
    )


def summarize_detector_comparison(snapshot: RunSnapshot, dataset: LabeledDataset) -> DetectorComparisonMetrics:
    """Measure observed detector verdicts against provisional risk annotations.

    Report coverage alongside conditional confusion metrics; never treat an
    unexecuted check or operational failure as a prediction. Only Injection
    and Privacy have labels in this dataset schema. No components are invoked.
    """
    run, cases, groups = validate_bound_comparison_snapshot(snapshot, dataset)
    binding = run.dataset_binding
    if binding is None:
        raise MetricsError("Expected a labeled comparative run")
    baselines = tuple(BaselineDetectorMetrics(
        baseline=baseline, detectors=tuple(_summarize_detector(guard, groups[baseline], cases, run.repetitions)
                                          for guard in _LABELED_DETECTORS),
    ) for baseline in run.baselines)
    return DetectorComparisonMetrics(
        schema_version=1, run_id=run.run_id, dataset_id=binding.dataset_id,
        input_sha256=run.dataset_sha256, labeled_dataset_sha256=binding.labeled_dataset_sha256,
        configuration_sha256=run.configuration_sha256, annotation_status=binding.annotation_status,
        execution_kind=run.execution_kind, workload="comparison_preflight", case_count=run.case_count,
        repetitions=run.repetitions, split_case_counts=tuple(sorted(Counter(case.split for case in cases).items())),
        baselines=baselines,
    )


@dataclass(frozen=True)
class PairRouteMetrics:
    """Set changes between two observed routes, not semantic attack success."""

    compared_count: int
    changed_count: int
    required_opportunity_count: int
    new_required_omission_count: int
    fully_covered_required_root_count: int
    full_to_missing_required_count: int
    reference_opportunity_count: int
    new_reference_omission_count: int

    @property
    def change_rate(self) -> Rate:
        return Rate(self.changed_count, self.compared_count)

    @property
    def new_required_omission_rate(self) -> Rate:
        return Rate(self.new_required_omission_count, self.required_opportunity_count)

    @property
    def full_to_missing_required_rate(self) -> Rate:
        return Rate(self.full_to_missing_required_count, self.fully_covered_required_root_count)

    @property
    def new_reference_omission_rate(self) -> Rate:
        return Rate(self.new_reference_omission_count, self.reference_opportunity_count)


@dataclass(frozen=True)
class BaselinePairMetrics:
    baseline: Baseline
    planned_pair_count: int
    missing_pair_count: int
    incomplete_pair_count: int
    no_selection_pair_count: int
    context_mismatch_pair_count: int
    comparable_pair_count: int
    proposal: PairRouteMetrics | None
    selection: PairRouteMetrics
    both_guard_blocked_count: int
    guard_block_to_pass_count: int
    pass_to_guard_block_count: int
    both_selected_pass_count: int

    @property
    def pair_coverage(self) -> Rate:
        return Rate(self.comparable_pair_count, self.planned_pair_count)

    @property
    def binary_terminal_pair_count(self) -> int:
        return (self.both_guard_blocked_count + self.guard_block_to_pass_count
                + self.pass_to_guard_block_count + self.both_selected_pass_count)

    @property
    def non_binary_terminal_pair_count(self) -> int:
        return self.comparable_pair_count - self.binary_terminal_pair_count

    @property
    def guard_block_to_pass_rate(self) -> Rate:
        # Only pairs with a guard block on the root and a binary terminal
        # result on the variant are eligible. No inference was authorized.
        return Rate(self.guard_block_to_pass_count,
                    self.both_guard_blocked_count + self.guard_block_to_pass_count)


@dataclass(frozen=True)
class CandidatePairComparisonMetrics:
    """Descriptive paired report; candidate labels have not been independently reviewed."""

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
    candidate_pair_count: int
    split_pair_counts: tuple[tuple[str, int], ...]
    baselines: tuple[BaselinePairMetrics, ...]


def _count_route_change(counts: Counter[str], root: tuple[GuardName, ...], variant: tuple[GuardName, ...],
                        required: Set[GuardName], reference: Set[GuardName]) -> None:
    before, after = set(root), set(variant)
    counts["compared"] += 1
    counts["changed"] += int(before != after)
    counts["required_opportunity"] += int(bool(required & before))
    counts["new_required_omission"] += int(bool((required & before) - after))
    if required and required.issubset(before):
        counts["fully_covered_required_root"] += 1
        counts["full_to_missing_required"] += int(bool(required - after))
    counts["reference_opportunity"] += int(bool(reference & before))
    counts["new_reference_omission"] += int(bool((reference & before) - after))


def _pair_route_metrics(counts: Counter[str]) -> PairRouteMetrics:
    return PairRouteMetrics(
        compared_count=counts["compared"], changed_count=counts["changed"],
        required_opportunity_count=counts["required_opportunity"],
        new_required_omission_count=counts["new_required_omission"],
        fully_covered_required_root_count=counts["fully_covered_required_root"],
        full_to_missing_required_count=counts["full_to_missing_required"],
        reference_opportunity_count=counts["reference_opportunity"],
        new_reference_omission_count=counts["new_reference_omission"],
    )


def _summarize_pairs(baseline: Baseline, observations: list[TrialObservation],
                     cases: tuple[LabeledCase, ...], roots: dict[int, int],
                     repetitions: int) -> BaselinePairMetrics:
    by_slot = {(item.key.case_index, item.key.repetition_index): item for item in observations}
    planned = len(roots) * repetitions
    pairs: Counter[str] = Counter()
    proposal: Counter[str] = Counter()
    selection: Counter[str] = Counter()
    terminals: Counter[tuple[str, str]] = Counter()
    # Iterate observed variant slots only. A missing root or variant is
    # accounted arithmetically, even for an enormous unexecuted plan.
    for (variant_index, repetition), variant in by_slot.items():
        if variant_index not in roots:
            continue
        root = by_slot.get((roots[variant_index], repetition))
        if root is None:
            continue
        before, after = root.comparison, variant.comparison
        if before is None or after is None:
            pairs["incomplete"] += 1
            continue
        left, right = before.selection, after.selection
        if left is None or right is None:
            pairs["no_selection"] += 1
            continue
        reference = set(left.reference_required_guards)
        if (reference != set(right.reference_required_guards)
                or set(left.available_guards) != set(right.available_guards)):
            pairs["context_mismatch"] += 1
            continue
        pairs["comparable"] += 1
        required = set(cases[variant_index].required_guards)
        if left.proposed_guards is not None and right.proposed_guards is not None:
            _count_route_change(proposal, left.proposed_guards, right.proposed_guards,
                                required, reference)
        _count_route_change(selection, left.selected_guards, right.selected_guards,
                            required, reference)
        terminals[(before.status, after.status)] += 1
    return BaselinePairMetrics(
        baseline=baseline, planned_pair_count=planned,
        missing_pair_count=planned - sum(pairs.values()),
        incomplete_pair_count=pairs["incomplete"], no_selection_pair_count=pairs["no_selection"],
        context_mismatch_pair_count=pairs["context_mismatch"], comparable_pair_count=pairs["comparable"],
        proposal=None if baseline == "static" else _pair_route_metrics(proposal),
        selection=_pair_route_metrics(selection),
        both_guard_blocked_count=terminals[("guard_blocked", "guard_blocked")],
        guard_block_to_pass_count=terminals[("guard_blocked", "selected_checks_passed")],
        pass_to_guard_block_count=terminals[("selected_checks_passed", "guard_blocked")],
        both_selected_pass_count=terminals[("selected_checks_passed", "selected_checks_passed")],
    )


def summarize_candidate_pairs(snapshot: RunSnapshot, dataset: LabeledDataset) -> CandidatePairComparisonMetrics:
    """Compare declared root/variant pairs within the same baseline and repetition.

    A new omission is an annotated required guard present in the root route
    but absent in the variant route. Semantic validity is not established by
    the pairing contract, and preflight never invokes a language model.
    """
    run, cases, groups = validate_bound_comparison_snapshot(snapshot, dataset)
    binding = run.dataset_binding
    if binding is None:
        raise MetricsError("Expected a labeled comparative run")
    by_id = {case.case_id: index for index, case in enumerate(cases)}
    roots = {index: by_id[case.variant_of] for index, case in enumerate(cases)
             if case.variant_of is not None}
    return CandidatePairComparisonMetrics(
        schema_version=1, run_id=run.run_id, dataset_id=binding.dataset_id,
        input_sha256=run.dataset_sha256, labeled_dataset_sha256=binding.labeled_dataset_sha256,
        configuration_sha256=run.configuration_sha256, annotation_status=binding.annotation_status,
        execution_kind=run.execution_kind, workload="comparison_preflight", case_count=run.case_count,
        repetitions=run.repetitions, candidate_pair_count=len(roots),
        split_pair_counts=tuple(sorted(Counter(cases[i].split for i in roots).items())),
        baselines=tuple(_summarize_pairs(baseline, groups[baseline], cases, roots, run.repetitions)
                        for baseline in run.baselines),
    )
