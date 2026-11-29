"""Metadata-only identities for a declared local experiment and its trials."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from guardhop.core.models import Baseline
from guardhop.evaluation.comparison import COMPARISON_BASELINES, ComparisonRecord
from guardhop.evaluation.trace import AuditRecord


# Strict, bounded integers fit SQLite and do not coerce strings or booleans.
Count = Annotated[int, Field(strict=True, ge=1, le=2_147_483_647)]
Index = Annotated[int, Field(strict=True, ge=0, le=2_147_483_647)]
Sha256 = Annotated[str, Field(strict=True, pattern=r"^[0-9a-f]{64}$")]
IncompleteReason = Literal["execution_exception", "cancelled", "capture_failed"]


class RunManifest(BaseModel):
    """Declared experiment plan; fingerprints are not execution attestation."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1, 2] = 1
    run_id: UUID
    dataset_sha256: Sha256
    configuration_sha256: Sha256
    execution_kind: Literal["offline", "real"]
    workload: Literal["preflight", "generation", "comparison_preflight"]
    baselines: tuple[Baseline, ...] = Field(min_length=1, max_length=3)
    case_count: Count
    repetitions: Count

    @model_validator(mode="after")
    def unique_baselines(self) -> RunManifest:
        if len(set(self.baselines)) != len(self.baselines):
            raise ValueError("baseline identifiers must be unique")
        if self.workload == "comparison_preflight":
            if self.schema_version != 2 or self.baselines != COMPARISON_BASELINES:
                raise ValueError("Comparison requires manifest v2 and all three baselines")
        elif self.schema_version != 1:
            raise ValueError("Protected workload requires manifest v1")
        return self

    @property
    def expected_count(self) -> int:
        return self.case_count * len(self.baselines) * self.repetitions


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
