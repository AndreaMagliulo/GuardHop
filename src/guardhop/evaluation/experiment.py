"""Metadata-only identities for a declared local experiment and its trials."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from guardhop.core.models import Baseline
from guardhop.evaluation.trace import AuditRecord


# Strict, bounded integers fit SQLite and do not coerce strings or booleans.
Count = Annotated[int, Field(strict=True, ge=1, le=2_147_483_647)]
Index = Annotated[int, Field(strict=True, ge=0, le=2_147_483_647)]
Sha256 = Annotated[str, Field(strict=True, pattern=r"^[0-9a-f]{64}$")]
IncompleteReason = Literal["execution_exception", "cancelled", "capture_failed"]


class RunManifest(BaseModel):
    """Declared experiment plan; fingerprints are not execution attestation."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1] = 1
    run_id: UUID
    dataset_sha256: Sha256
    configuration_sha256: Sha256
    execution_kind: Literal["offline", "real"]
    workload: Literal["preflight", "generation"]
    baselines: tuple[Baseline, ...] = Field(min_length=1, max_length=3)
    case_count: Count
    repetitions: Count

    @model_validator(mode="after")
    def unique_baselines(self) -> RunManifest:
        if len(set(self.baselines)) != len(self.baselines):
            raise ValueError("baseline identifiers must be unique")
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
    """Exactly one captured audit or an explicit incomplete observation."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    key: TrialKey
    audit: AuditRecord | None = None
    incomplete_reason: IncompleteReason | None = None

    @model_validator(mode="after")
    def exactly_one_outcome(self) -> TrialObservation:
        if (self.audit is None) == (self.incomplete_reason is None):
            raise ValueError("provide exactly one audit or incomplete reason")
        return self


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
        return sum(item.audit is not None for item in self.observations)

    @property
    def incomplete_count(self) -> int:
        return len(self.observations) - self.recorded_count

    @property
    def missing_count(self) -> int:
        return self.expected_count - len(self.observations)
