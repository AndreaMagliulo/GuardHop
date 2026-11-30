"""Metadata-only identities for a declared local experiment and its trials."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from guardhop.core.models import Baseline
from guardhop.evaluation.comparison import COMPARISON_BASELINES, ComparisonRecord
from guardhop.evaluation.trace import AuditRecord
from guardhop.evaluation.labeled_dataset import CaseId, DatasetError, LabeledCase, LabeledDataset, MAX_CASES


# Strict, bounded integers fit SQLite and do not coerce strings or booleans.
Count = Annotated[int, Field(strict=True, ge=1, le=2_147_483_647)]
Index = Annotated[int, Field(strict=True, ge=0, le=2_147_483_647)]
Sha256 = Annotated[str, Field(strict=True, pattern=r"^[0-9a-f]{64}$")]
IncompleteReason = Literal["execution_exception", "cancelled", "capture_failed"]


class DatasetBinding(BaseModel):
    """Versioned metadata reference to a complete, ordered labeled dataset."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    dataset_id: CaseId
    labeled_dataset_sha256: Sha256
    case_ids: tuple[CaseId, ...] = Field(min_length=1, max_length=MAX_CASES)
    annotation_status: Literal["provisional"]

    @model_validator(mode="after")
    def unique_case_ids(self) -> DatasetBinding:
        if len(set(self.case_ids)) != len(self.case_ids):
            raise ValueError("Duplicate bound case identifiers")
        return self


def validated_labeled_dataset(dataset: LabeledDataset) -> LabeledDataset:
    """Revalidate a snapshot, including nested fields and case relationships."""
    try:
        if type(dataset) is not LabeledDataset:
            raise ValueError("Expected a labeled dataset")
        return LabeledDataset.model_validate_json(dataset.model_dump_json(warnings=False))
    except Exception:
        raise DatasetError("Invalid labeled dataset") from None


def make_dataset_binding(dataset: LabeledDataset) -> DatasetBinding:
    """Project metadata from a validated dataset, not from caller-provided hashes."""
    return DatasetBinding(
        dataset_id=dataset.dataset_id, labeled_dataset_sha256=dataset.dataset_sha256,
        case_ids=tuple(case.case_id for case in dataset.cases),
        annotation_status=dataset.annotation_status,
    )


class RunManifest(BaseModel):
    """Declared experiment plan; fingerprints are not execution attestation."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1, 2, 3] = 1
    run_id: UUID
    dataset_sha256: Sha256
    configuration_sha256: Sha256
    execution_kind: Literal["offline", "real"]
    workload: Literal["preflight", "generation", "comparison_preflight"]
    baselines: tuple[Baseline, ...] = Field(min_length=1, max_length=3)
    case_count: Count
    repetitions: Count
    dataset_binding: DatasetBinding | None = None

    @field_validator("schema_version", mode="before")
    @classmethod
    def strict_version(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("Manifest version must be an integer")
        return value

    @model_validator(mode="after")
    def unique_baselines(self) -> RunManifest:
        if len(set(self.baselines)) != len(self.baselines):
            raise ValueError("baseline identifiers must be unique")
        if self.workload == "comparison_preflight":
            if self.schema_version not in (2, 3) or self.baselines != COMPARISON_BASELINES:
                raise ValueError("Comparison requires manifest v2 or v3 and all three baselines")
        elif self.schema_version != 1:
            raise ValueError("Protected workload requires manifest v1")
        if self.schema_version == 3:
            if self.dataset_binding is None or len(self.dataset_binding.case_ids) != self.case_count:
                raise ValueError("Manifest v3 requires a complete ordered dataset binding")
        elif self.dataset_binding is not None:
            raise ValueError("Only manifest v3 supports a labeled dataset binding")
        return self

    @property
    def expected_count(self) -> int:
        return self.case_count * len(self.baselines) * self.repetitions


def verify_labeled_dataset(manifest: RunManifest, dataset: LabeledDataset) -> tuple[LabeledCase, ...]:
    """Verify the complete dataset against a bound manifest before joining by index.

    The returned cases are validated immutable copies. The binding is a
    consistency check in trusted local storage, not a signature or review.
    Legacy input-only fingerprints cannot establish the annotation version.
    """
    try:
        if type(manifest) is not RunManifest:
            raise ValueError("Expected a run manifest")
        run = RunManifest.model_validate_json(manifest.model_dump_json(warnings=False))
    except Exception:
        raise DatasetError("Invalid experiment manifest") from None
    if run.dataset_binding is None:
        raise DatasetError("Experiment has no labeled dataset binding")
    snapshot = validated_labeled_dataset(dataset)
    if (run.dataset_sha256 != snapshot.input_sha256
            or run.case_count != len(snapshot.cases)
            or run.dataset_binding != make_dataset_binding(snapshot)):
        raise DatasetError("Dataset does not match bound experiment")
    return snapshot.cases


class TrialKey(BaseModel):
    """A zero-based case and repetition within one baseline and run."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    run_id: UUID
    case_index: Index
    baseline: Baseline
    repetition_index: Index


class TrialObservation(BaseModel):
    """Exactly one protected audit, comparison record or incomplete marker."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    key: TrialKey
    audit: AuditRecord | None = None
    incomplete_reason: IncompleteReason | None = None
    comparison: ComparisonRecord | None = None

    @model_validator(mode="after")
    def exactly_one_outcome(self) -> TrialObservation:
        if sum(item is not None for item in (self.audit, self.comparison, self.incomplete_reason)) != 1:
            raise ValueError("provide exactly one audit, comparison or incomplete reason")
        if self.comparison is not None and self.comparison.baseline != self.key.baseline:
            raise ValueError("Comparison baseline must match the trial key")
        return self

    @property
    def trace_id(self) -> UUID | None:
        if self.audit is not None:
            return self.audit.trace_id
        if self.comparison is not None:
            return self.comparison.trace_id
        return None


@dataclass(frozen=True)
class RunSnapshot:
    """One read transaction: missing slots are not fabricated observations."""

    manifest: RunManifest
    observations: tuple[TrialObservation, ...]

    @property
    def expected_count(self) -> int:
        return self.manifest.expected_count

    @property
    def recorded_count(self) -> int:
        return sum(item.trace_id is not None for item in self.observations)

    @property
    def incomplete_count(self) -> int:
        return len(self.observations) - self.recorded_count

    @property
    def missing_count(self) -> int:
        return self.expected_count - len(self.observations)
