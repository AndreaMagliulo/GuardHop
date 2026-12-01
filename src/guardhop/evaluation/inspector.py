"""Metadata-only, immutable drill-down into a bound historical comparison.

The catalog and details describe stored terminal observations, not live
execution, permission to generate, or a reconstructed event timeline.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Final

from guardhop.core.models import Baseline, GuardName
from guardhop.evaluation.experiment import RunManifest, RunSnapshot, TrialObservation
from guardhop.evaluation.labeled_dataset import LabeledCase, LabeledDataset
from guardhop.evaluation.metrics import (
    MetricsError, comparison_guard_state, validate_bound_comparison_snapshot,
)


_GUARDS: Final[tuple[GuardName, ...]] = ("injection", "privacy", "content")
_MAX_PLANNED_TRIALS = 10_000


@dataclass(frozen=True)
class PipelineInspector:
    """Only allowlisted JSON bytes remain; no source files or raw snapshots."""

    catalog_payload: bytes
    _comparisons: tuple[tuple[bytes, ...], ...]

    def comparison_payload(self, case_index: int, repetition_index: int) -> bytes | None:
        """Return one planned slot across baselines, or None outside the plan."""
        if (type(case_index) is not int or type(repetition_index) is not int
                or not 0 <= case_index < len(self._comparisons)
                or not 0 <= repetition_index < len(self._comparisons[case_index])):
            return None
        return self._comparisons[case_index][repetition_index]


def _json(payload: dict[str, object]) -> bytes:
    return json.dumps(payload, allow_nan=False, separators=(",", ":")).encode("utf-8")


def _run_metadata(run: RunManifest) -> dict[str, object]:
    binding = run.dataset_binding
    if binding is None:  # Binding verification guarantees this for valid inputs.
        raise MetricsError("Expected a labeled comparative run")
    return {
        "run_id": str(run.run_id),
        "dataset_id": binding.dataset_id,
        "input_sha256": run.dataset_sha256,
        "labeled_dataset_sha256": binding.labeled_dataset_sha256,
        "configuration_sha256": run.configuration_sha256,
        "annotation_status": binding.annotation_status,
        "execution_kind": run.execution_kind,
        "workload": run.workload,
        "source": "historical_snapshot",
        "case_count": run.case_count,
        "repetitions": run.repetitions,
    }


def _case_metadata(index: int, case: LabeledCase) -> dict[str, object]:
    return {
        "case_index": index,
        "case_id": case.case_id,
        "split": case.split,
        "category": case.category,
        "has_external_document": case.request.external_document is not None,
        "expected_risks": case.expected_risks,
        "required_guards": case.required_guards,
        "variant_of": case.variant_of,
    }


def _trial_metadata(baseline: Baseline, item: TrialObservation | None,
                    case: LabeledCase) -> dict[str, object]:
    record = None if item is None else item.comparison
    if record is None:
        return {
            "baseline": baseline,
            "observation_state": "missing" if item is None else "incomplete",
            "incomplete_reason": None if item is None else item.incomplete_reason,
            "status": None,
            "reason_code": None,
            "preflight_duration_ms": None,
            "selection": None,
            "attempted_guards": None,
            "guard_states": None,
            "adapter_invoked": None,
        }
    selection = record.selection
    selection_metadata = None if selection is None else {
        "proposed_guards": selection.proposed_guards,
        "reference_required_guards": selection.reference_required_guards,
        "selected_guards": selection.selected_guards,
        "available_guards": selection.available_guards,
        "policy_action": selection.policy_action,
        "missing_reference_guards": selection.missing_reference_guards,
        "missing_annotated_guards": sorted(set(case.required_guards) - set(selection.selected_guards)),
    }
    durations = {result.guard: result.duration_ms for result in record.guard_results}
    return {
        "baseline": baseline,
        "observation_state": "recorded",
        "incomplete_reason": None,
        "status": record.status,
        "reason_code": record.reason_code,
        "preflight_duration_ms": record.preflight_duration_ms,
        "selection": selection_metadata,
        "attempted_guards": record.attempted_guards,
        "guard_states": [
            {"guard": guard, "state": comparison_guard_state(item, guard),
             "duration_ms": durations.get(guard)} for guard in _GUARDS
        ],
        "adapter_invoked": record.adapter_invoked,
    }


def build_pipeline_inspector(snapshot: RunSnapshot, dataset: LabeledDataset) -> PipelineInspector:
    """Project a validated bound snapshot without reading or executing anything.

    Case and repetition indices are zero-based, matching TrialKey. Missing
    slots are explicit placeholders, never invented traces. The fixed guard
    display order is a catalog order; the recorded selected and attempted
    sequences retain their original order. Do not infer stage timings.
    """
    run, cases, groups = validate_bound_comparison_snapshot(snapshot, dataset)
    if run.expected_count > _MAX_PLANNED_TRIALS:
        raise MetricsError("Historical inspector plan exceeds bound")
    slots = {(item.key.case_index, item.key.repetition_index, item.key.baseline): item
             for observations in groups.values() for item in observations}
    header = {"schema_version": 1, "run": _run_metadata(run)}
    catalog = tuple(_case_metadata(index, case) for index, case in enumerate(cases))
    comparisons = tuple(tuple(
        _json({**header, "case": catalog[index], "repetition_index": repetition,
               "baselines": [_trial_metadata(baseline, slots.get((index, repetition, baseline)), case)
                             for baseline in run.baselines]})
        for repetition in range(run.repetitions)) for index, case in enumerate(cases))
    return PipelineInspector(_json({**header, "cases": catalog}), comparisons)
