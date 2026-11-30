"""Sequential local runners for protected Robust and input-only comparison.

No experimental baseline is a public gateway option. Only use synthetic or
appropriately sanitized cases and trusted local components.
"""

from __future__ import annotations

import asyncio
import json
from hashlib import sha256
from typing import Literal
from uuid import UUID

from pydantic import TypeAdapter

from guardhop.core.models import ChatRequest, GuardName, SecurityRouter
from guardhop.core.trusted_boundary import prepare_guarded_input
from guardhop.evaluation.capture import capture_guarded_request
from guardhop.evaluation.comparison import COMPARISON_BASELINES, capture_baseline_preflight
from guardhop.evaluation.experiment import (
    RunManifest, RunSnapshot, Sha256, TrialKey, TrialObservation,
    make_dataset_binding, validated_labeled_dataset,
)
from guardhop.evaluation.logger import AuditStoreError, SQLiteAuditStore
from guardhop.evaluation.labeled_dataset import DatasetError, LabeledDataset
from guardhop.guards.executor import GuardExecutor
from guardhop.llm.client import LLMClient
from guardhop.output_check.checker import OutputChecker


MAX_TRIALS = 10_000


class ExperimentRunError(ValueError):
    """An invalid internal run plan; never includes request or credential text."""


def _digest(payload: object) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=True, allow_nan=False)
    return sha256(canonical.encode("utf-8")).hexdigest()


def _prepare_plan(
    run_id: UUID, cases: list[ChatRequest] | tuple[ChatRequest, ...], repetitions: int,
    execution_kind: Literal["offline", "real"], runtime_configuration_sha256: str,
    executor: GuardExecutor, workload: Literal["preflight", "generation", "comparison_preflight"],
) -> tuple[RunManifest, tuple[ChatRequest, ...]]:
    comparison = workload == "comparison_preflight"
    baselines = COMPARISON_BASELINES if comparison else ("robust",)
    # Bound the small local workload before copying inputs or running components.
    if (not isinstance(run_id, UUID) or type(repetitions) is not int
            or not 1 <= repetitions <= MAX_TRIALS
            or not isinstance(cases, (list, tuple))
            or not 1 <= len(cases) <= MAX_TRIALS // (repetitions * len(baselines))):
        raise ExperimentRunError("Invalid or oversized experiment plan")
    try:
        runtime_digest = TypeAdapter(Sha256).validate_python(runtime_configuration_sha256)
        available_guards = TypeAdapter(tuple[GuardName, ...]).validate_python(
            tuple(sorted(executor.available_guards))
        )
        if execution_kind not in ("offline", "real"):
            raise ValueError("unsupported execution kind")
        # Take a validated copy before awaiting anything. ChatRequest itself is
        # mutable; never fingerprint one value and execute a caller-mutated one.
        requests = []
        for case in cases:
            if type(case) is not ChatRequest:
                raise ValueError("expected a ChatRequest")
            requests.append(ChatRequest.model_validate_json(case.model_dump_json(warnings=False)))
        frozen_cases = tuple(requests)
        manifest = RunManifest(
            schema_version=2 if comparison else 1, run_id=run_id,
            dataset_sha256=_digest({
                "schema": "guardhop.synthetic-inputs.v1",
                "cases": [case.model_dump(mode="json") for case in frozen_cases],
            }),
            configuration_sha256=_digest({
                **({"schema": "guardhop.comparison-runner.v1", "baselines": baselines,
                    "schedule": "case-major-rotating.v1"} if comparison else
                   {"schema": "guardhop.robust-runner.v1", "baseline": "robust"}),
                "execution_kind": execution_kind,
                "workload": workload,
                "runtime_configuration_sha256": runtime_digest,
                "available_guards": available_guards,
            }),
            execution_kind=execution_kind, workload=workload, baselines=baselines,
            case_count=len(frozen_cases), repetitions=repetitions,
        )
    except Exception:
        raise ExperimentRunError("Invalid experiment metadata or cases") from None
    return manifest, frozen_cases


async def run_robust_experiment(
    store: SQLiteAuditStore, *, run_id: UUID, cases: list[ChatRequest] | tuple[ChatRequest, ...],
    repetitions: int, execution_kind: Literal["offline", "real"],
    runtime_configuration_sha256: str, router: SecurityRouter, executor: GuardExecutor,
    llm: LLMClient | None = None, output_checker: OutputChecker | None = None,
) -> RunSnapshot:
    """Register a new plan, run each Robust slot once, and return a snapshot.

    Generation requires both an adapter and a checker. The caller supplies the
    run UUID for recovery after failure and a digest of non-secret runtime
    configuration (not a digest of credentials). Execution kind and runtime
    configuration are declarations, not attestation. Keep components and
    policy fixed for the run. The dataset digest identifies ordered input
    fields only; independent labels belong to a future dataset contract.

    Ordinary returned pipeline outcomes are recorded, including blocks and
    errors. An unexpected capture exception marks the current slot incomplete
    and stops the run, leaving later slots missing. Cancellation propagates;
    recording its incomplete marker is best effort. A storage error propagates
    without retrying inference. This serial local harness uses synchronous
    SQLite operations and must not run inside the public HTTP request path.
    """
    if (llm is None) != (output_checker is None):
        raise ExperimentRunError("Generation requires both adapter and output checker")
    workload = "preflight" if llm is None else "generation"
    manifest, frozen_cases = _prepare_plan(
        run_id, cases, repetitions, execution_kind, runtime_configuration_sha256,
        executor, workload,
    )
    # Duplicate run IDs or storage failures must be detected before execution.
    store.create_run(manifest)
    for case_index, case in enumerate(frozen_cases):
        for repetition_index in range(manifest.repetitions):
            key = TrialKey(run_id=manifest.run_id, case_index=case_index,
                           baseline="robust", repetition_index=repetition_index)
            try:
                content, context = prepare_guarded_input(case)
                outcome, audit = await capture_guarded_request(
                    content, context, router, executor, llm, output_checker=output_checker,
                )
                # Only the typed audit is intended for persistence or return.
                del outcome
            except asyncio.CancelledError:
                try:
                    store.append_observation(TrialObservation(key=key, incomplete_reason="cancelled"))
                except AuditStoreError:
                    # If the store is unavailable the slot remains missing.
                    # Do not mask cancellation or retry the pipeline.
                    pass
                raise
            except Exception:
                # The capture seam does not distinguish an exception before
                # inference from a projection failure after inference. Stop
                # conservatively rather than continuing with uncertain state.
                store.append_observation(TrialObservation(key=key, incomplete_reason="capture_failed"))
                return store.snapshot(manifest.run_id)
            store.append_observation(TrialObservation(key=key, audit=audit))
    return store.snapshot(manifest.run_id)


async def run_comparative_experiment(
    store: SQLiteAuditStore, *, run_id: UUID, cases: list[ChatRequest] | tuple[ChatRequest, ...],
    repetitions: int, execution_kind: Literal["offline", "real"],
    runtime_configuration_sha256: str, router: SecurityRouter, executor: GuardExecutor,
) -> RunSnapshot:
    """Run each input-only baseline once per case/repetition using shared components.

    There is no adapter or output checker parameter. Rotate the baseline order
    by case and repetition to reduce fixed-order bias, not to establish full
    randomization. Callers must hold configuration fixed; fingerprints identify
    declared settings, not attested runtime state. No automatic retries.
    """
    manifest, frozen_cases = _prepare_plan(
        run_id, cases, repetitions, execution_kind, runtime_configuration_sha256,
        executor, "comparison_preflight",
    )
    return await _run_comparative_plan(store, manifest, frozen_cases, router, executor)


async def run_labeled_comparative_experiment(
    store: SQLiteAuditStore, *, run_id: UUID, dataset: LabeledDataset,
    repetitions: int, execution_kind: Literal["offline", "real"],
    runtime_configuration_sha256: str, router: SecurityRouter, executor: GuardExecutor,
) -> RunSnapshot:
    """Bind independent labels before any experimental execution.

    Derive both digests and case order from one validated dataset snapshot.
    Only plain requests reach the existing input-only comparison loop. No
    annotations, prompts or documents are stored as manifest fields.
    """
    try:
        snapshot = validated_labeled_dataset(dataset)
    except DatasetError:
        raise ExperimentRunError("Invalid labeled dataset") from None
    manifest, frozen_cases = _prepare_plan(
        run_id, snapshot.requests(), repetitions, execution_kind, runtime_configuration_sha256,
        executor, "comparison_preflight",
    )
    if manifest.dataset_sha256 != snapshot.input_sha256:
        raise ExperimentRunError("Inconsistent ordered dataset inputs")
    manifest = RunManifest.model_validate({
        **manifest.model_dump(), "schema_version": 3,
        "dataset_binding": make_dataset_binding(snapshot),
    })
    return await _run_comparative_plan(store, manifest, frozen_cases, router, executor)


async def _run_comparative_plan(
    store: SQLiteAuditStore, manifest: RunManifest, frozen_cases: tuple[ChatRequest, ...],
    router: SecurityRouter, executor: GuardExecutor,
) -> RunSnapshot:
    store.create_run(manifest)
    for case_index, case in enumerate(frozen_cases):
        for repetition_index in range(manifest.repetitions):
            offset = (case_index + repetition_index) % len(COMPARISON_BASELINES)
            order = COMPARISON_BASELINES[offset:] + COMPARISON_BASELINES[:offset]
            for baseline in order:
                key = TrialKey(run_id=manifest.run_id, case_index=case_index,
                               baseline=baseline, repetition_index=repetition_index)
                try:
                    record = await capture_baseline_preflight(baseline, case, router, executor)
                    item = TrialObservation(key=key, comparison=record)
                except asyncio.CancelledError:
                    try:
                        store.append_observation(TrialObservation(key=key, incomplete_reason="cancelled"))
                    except AuditStoreError:
                        pass
                    raise
                except Exception:
                    store.append_observation(TrialObservation(key=key, incomplete_reason="capture_failed"))
                    return store.snapshot(manifest.run_id)
                # Store outside the capture try block: a write failure must not
                # become a security observation or cause a retry.
                store.append_observation(item)
    return store.snapshot(manifest.run_id)
