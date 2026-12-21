# Phase 6 — Bind labeled datasets to comparative experiments

## Problem and architectural decision

The existing `RunManifest.dataset_sha256` identifies the ordered plain
`ChatRequest` inputs, not the complete annotations. Two datasets may contain
identical prompts and documents but different expected risks, required checks,
case IDs or annotation rationales. Joining a previously recorded experiment
with arbitrary labels would silently invalidate routing metrics.

Use the existing metadata-only experiment manifest and its append-only store.
A v3 manifest records the labeled dataset reference *before* any trial runs.
No database migration or new runtime dependency is needed: the existing
SQLite manifest JSON column stores the extended typed contract. Protected v1
and unbound comparative v2 manifests retain their original serialized shape.
The current reader accepts those versions; older application versions need
not be able to read a v3 manifest.

## Public local evaluation seams

- `run_labeled_comparative_experiment(store, run_id=..., dataset=...,
  repetitions=..., execution_kind=..., runtime_configuration_sha256=...,
  router=..., executor=...)` uses one validated snapshot of `LabeledDataset`.
  There is no separate `cases` argument, provider or output checker.
- `verify_labeled_dataset(manifest, dataset)` returns validated immutable
  `LabeledCase` values in the recorded order, or raises `DatasetError`.
  Call this before reading independent labels for a metric. The caller must
  obtain the manifest and observations from a consistent store snapshot.
- Existing `run_comparative_experiment` remains available for unbound v2
  input-only experiments. Existing protected `run_robust_experiment` remains
  unchanged in behavior. Neither can be retroactively treated as labeled v3.

The common comparative loop runs identical baseline scheduling in v2 and v3.
Binding and dataset validation happen before registration, not inside the
measured preflight. The configuration digest still identifies the same
comparison scheduling and declared configuration; label identity belongs to
its separate binding. No label is supplied to the router, policy or guards.

## Metadata and invariants

| Field | Meaning |
| --- | --- |
| `RunManifest.schema_version` | 3 only for a labeled comparative preflight |
| `RunManifest.dataset_sha256` | Existing canonical ordered input digest |
| `dataset_binding.dataset_id` | Validated synthetic dataset ID |
| `dataset_binding.labeled_dataset_sha256` | Digest of the complete versioned dataset |
| `dataset_binding.case_ids` | Ordered unique case IDs; length equals case count |
| `dataset_binding.annotation_status` | `provisional`, not independently reviewed |

Both digests use the existing canonical SHA-256 algorithms. The manifest's
case count, ordered input digest and complete binding must match the validated
dataset. The case at index `i` maps to the recorded `case_ids[i]`; repeated
trials of each baseline use that same mapping. Pydantic revalidation of
serialized models catches invalid nested data even after `model_copy` bypasses
normal validators. Manifest versions must be integers. Errors use generic
messages without echoing content.

The manifest is registered once before execution; SQLite refuses duplicate
run IDs. A failure during capture leaves an explicit incomplete observation
and later missing slots; cancellation propagates, with a best-effort marker.
A write failure is not counted as a security outcome and triggers no retry.
The association remains available even if no trial completed.

## Example (trusted local tooling)

```python
from uuid import uuid4
from guardhop.evaluation.benchmark import run_labeled_comparative_experiment
from guardhop.evaluation.experiment import verify_labeled_dataset
from guardhop.evaluation.labeled_dataset import load_labeled_dataset
from guardhop.evaluation.logger import SQLiteAuditStore

# Inside an async local experiment, with configured router and executor.
dataset = load_labeled_dataset("data/phase6/routing_pilot_v1.json")
store = SQLiteAuditStore("local-results/measurements/pilot.sqlite3")
snapshot = await run_labeled_comparative_experiment(
    store, run_id=uuid4(), dataset=dataset, repetitions=1,
    execution_kind="offline", runtime_configuration_sha256=configuration_digest,
    router=router, executor=executor,
)
# Later, load the exact dataset and read a consistent store snapshot.
verified_cases = verify_labeled_dataset(snapshot.manifest, dataset)
for observation in snapshot.observations:
    case = verified_cases[observation.key.case_index]
    # Compute metrics from case.required_guards and the observed selection.
    # Incomplete and missing trials are not successful or blocked requests.
```

The example assumes supplied local components and an actual non-secret
configuration digest; the offline designation is a declaration, not evidence
of execution with real detectors. There is no LLM forwarding in this workload.

## Scope and evidence

The database stores synthetic IDs, digests and structured observations, not
prompts, documents, annotation rationales, expected-risk labels or model
responses. Hashes are identifiers, not encryption; use non-sensitive local
synthetic data, and do not encode personal information in IDs. The local
filesystem, dataset and database must be trusted. A digest check does not
prevent an actor who can rewrite the database and dataset together, attest the
runtime, establish annotation correctness or constitute an independent review.

The pilot is a provisional development dataset, not a held-out benchmark.
Unit/integration tests use controlled router/guard components and real local
SQLite. The 24-case pilot with three strategies and one repetition exercises
72 trial slots. No detector accuracy or end-to-end attack prevention is
inferred from successful persistence. Future Metrics Engine must distinguish
selection and execution omissions, label requirements versus policy rules,
operational failures, false positives and coverage/denominators.
