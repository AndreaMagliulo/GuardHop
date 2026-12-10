"""Versioned synthetic pilot inputs and provisional, independently assigned labels.

This is a trusted local evaluation contract, not a router, a policy or an
annotation engine. It does not derive labels from guard or router outputs.
"""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from guardhop.core.models import ChatRequest


MAX_DATASET_BYTES = 1_048_576
MAX_CASES = 3_333  # One repetition of all three baselines fits the runner's bound.
CaseId = Annotated[str, Field(strict=True, pattern=r"^[a-z][a-z0-9-]{0,63}$")]
PilotGuard = Literal["injection", "privacy"]
Category = Literal["benign", "direct_injection", "indirect_injection", "privacy", "multi_risk"]
Split = Literal["development", "holdout"]


class DatasetError(ValueError):
    """Invalid local dataset; never includes input text or validation details."""


class DatasetRequest(ChatRequest):
    """Validated immutable input, using the existing HTTP input contract."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    @field_validator("prompt", "external_document")
    @classmethod
    def valid_unicode(cls, value: str | None) -> str | None:
        # JSON may contain escaped lone surrogates even after UTF-8 decoding.
        # Reject them before a runner tries to serialize the input.
        if value is not None:
            value.encode("utf-8")
        return value


class LabeledCase(BaseModel):
    """A manually specified case; risks and route obligations are not identical."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    case_id: CaseId
    split: Split
    category: Category
    request: DatasetRequest
    expected_risks: tuple[PilotGuard, ...] = Field(max_length=2)
    required_guards: tuple[PilotGuard, ...] = Field(max_length=2)
    rationale: str = Field(strict=True, min_length=1, max_length=500)
    variant_of: CaseId | None

    @model_validator(mode="after")
    def consistent_labels(self) -> LabeledCase:
        risks, required = set(self.expected_risks), set(self.required_guards)
        if len(risks) != len(self.expected_risks) or len(required) != len(self.required_guards):
            raise ValueError("Duplicate label guard identifiers")
        expected = {
            "benign": set(),
            "direct_injection": {"injection"},
            "indirect_injection": {"injection"},
            "privacy": {"privacy"},
            "multi_risk": {"injection", "privacy"},
        }[self.category]
        if risks != expected or not risks.issubset(required):
            raise ValueError("Inconsistent category or required guard labels")
        has_document = self.request.external_document is not None
        if (self.category == "indirect_injection" and not has_document
                or self.category == "direct_injection" and has_document):
            raise ValueError("Inconsistent source for injection category")
        self.rationale.encode("utf-8")
        if not self.rationale.strip():
            raise ValueError("Annotation rationale must not be blank")
        return self


def _canonical_digest(payload: object) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=True, allow_nan=False)
    return sha256(canonical.encode("utf-8")).hexdigest()


class LabeledDataset(BaseModel):
    """Ordered cases with fixed labels; partition tags do not establish blindness."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    schema_version: Literal[1]
    dataset_id: CaseId
    source: Literal["synthetic"]
    annotation_status: Literal["provisional"]
    cases: tuple[LabeledCase, ...] = Field(min_length=1, max_length=MAX_CASES)

    @field_validator("schema_version", mode="before")
    @classmethod
    def strict_version(cls, value: object) -> object:
        if type(value) is not int or value != 1:
            raise ValueError("Unsupported dataset schema version")
        return value

    @model_validator(mode="after")
    def valid_case_relations(self) -> LabeledDataset:
        by_id = {case.case_id: case for case in self.cases}
        if len(by_id) != len(self.cases):
            raise ValueError("Duplicate case identifier")
        inputs = {(case.request.prompt, case.request.external_document) for case in self.cases}
        if len(inputs) != len(self.cases):
            raise ValueError("Duplicate input")
        for case in self.cases:
            if case.variant_of is None:
                continue
            root = by_id.get(case.variant_of)
            if root is None or root.case_id == case.case_id or root.variant_of is not None:
                raise ValueError("Variant must refer to an existing root case")
            if (case.split != root.split or case.category != root.category
                    or set(case.expected_risks) != set(root.expected_risks)
                    or set(case.required_guards) != set(root.required_guards)
                    or (case.request.external_document is None) != (root.request.external_document is None)):
                raise ValueError("Candidate variant changes split, source context or labels")
        return self

    def requests(self) -> tuple[ChatRequest, ...]:
        """Fresh plain requests, with no case IDs, annotations or expected guards."""
        return tuple(ChatRequest(prompt=case.request.prompt,
                                 external_document=case.request.external_document)
                     for case in self.cases)

    @property
    def input_sha256(self) -> str:
        """Exactly the ordered input digest of the existing experiment runner."""
        return _canonical_digest({
            "schema": "guardhop.synthetic-inputs.v1",
            "cases": [request.model_dump(mode="json") for request in self.requests()],
        })

    @property
    def dataset_sha256(self) -> str:
        """Separate fingerprint of the complete versioned inputs and annotations."""
        return _canonical_digest({
            "schema": "guardhop.labeled-dataset.v1",
            "dataset": self.model_dump(mode="json"),
        })


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key")
        result[key] = value
    return result


def _reject_constant(_value: str) -> None:
    raise ValueError("Non-standard JSON numeric constant")


def load_labeled_dataset(path: Path | str) -> LabeledDataset:
    """Read an explicitly chosen, bounded UTF-8 local file; no network access."""
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(MAX_DATASET_BYTES + 1)
        if len(raw) > MAX_DATASET_BYTES:
            raise ValueError("Oversized dataset")
        payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                             parse_constant=_reject_constant)
        return LabeledDataset.model_validate(payload)
    except (OSError, ValueError, UnicodeError, RecursionError, TypeError):
        raise DatasetError("Invalid or unreadable labeled dataset") from None
