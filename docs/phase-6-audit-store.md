# Phase 6 - Local experiment identity and audit persistence

## Scope

`evaluation/experiment.py` defines the declared run and trial identities.
`evaluation/logger.py` implements an internal SQLite store using Python's
standard library. It consumes the metadata-only `AuditRecord` from the
previous capture slice; it does not persist `PipelineOutcome`, run a guard,
call a provider, choose a baseline or change the protected HTTP pipeline.
There is no new HTTP API or frontend in this slice.

SQLite fits the local academic prototype: the SQL uniqueness constraints and
transactions prevent accidental duplicate observations, and a single file
can be queried for later analysis without deploying a database service.
JSONL would be simpler to append, but would need additional application-level
handling for unique trial keys, consistency and run queries. This is not a
production logging architecture.

## Identity and accounting

| Object | Meaning |
| --- | --- |
| `RunManifest` | UUID, SHA-256 fingerprints of the ordered dataset and non-secret experiment configuration, declared execution kind, workload, baselines, case count and repetitions. |
| `TrialKey` | Run UUID, zero-based case index, baseline (`static`, `naive`, `robust`), zero-based repetition index. |
| `TrialObservation` | Exactly one captured audit or one allowlisted incomplete reason. |
| `RunSnapshot` | The declared manifest and its observed trials in a single read transaction, ordered by case index, baseline identifier and repetition. |

Use a new UUID for a new run. The configuration and dataset fingerprints are
provided by the trusted experiment caller; the store validates their syntax,
not their provenance or actual equality to the executed configuration.
Use an ordered, synthetic or appropriately sanitized dataset, with versioned
independent labels. Never fingerprint private inputs or API keys for storage.
Canonical fingerprint generation and evidence manifests belong to the future
run controller. `execution_kind` (`offline` or `real`) and `workload`
(`preflight` or `generation`) are declared metadata, not proof of inference,
calibrated detectors or hardware identity. The baseline identifier is a label,
not an implemented strategy selector.

The declared plan is the Cartesian product of cases, baseline identifiers and
repetitions. An observed slot must belong to this plan. There are three
mutually exclusive accounting states:

- **Recorded**: a terminal `AuditRecord` exists, regardless of its security
  outcome (a block, provider refusal, timeout or error is still a recorded
  observation).
- **Incomplete**: the caller explicitly records `execution_exception`,
  `cancelled` or `capture_failed`, without inventing a security verdict or
  latency. The reason is a fixed code, never exception text.
- **Missing**: no observation for a declared slot. Absence is not a result.

`expected_count = case_count * len(baselines) * repetitions`.
`missing_count = expected_count - recorded_count - incomplete_count`.
Neither missing nor incomplete trials count as detected attacks or successful
requests; future metrics must report the accounting denominators and exclude
unavailable measurements appropriately. A fully accounted run can still
contain incomplete trials. An unknown run raises an error, rather than
returning a misleading empty run.

## Storage contract

The caller constructs `SQLiteAuditStore` from the repository root with a
fresh `.sqlite3` path below `local-results/` (already ignored by Git), or
reopens a recognized database. An application ID (`GHOP`) and schema version
1 distinguish the store. Existing unknown/unsupported databases are rejected,
not migrated, replaced or truncated. Operations use parameterized SQL, explicit
transactions, foreign keys and connections closed after each operation. The
run ID is unique; the composite trial key and non-null trace ID are unique.
The store revalidates metadata at its write boundary and on reading stored
JSON, and checks that indexed trial identities match the payload. Duplicate
slots, duplicate trace IDs and duplicate runs raise a sanitized error. No
update, delete, implicit retry or upsert is exposed by this API. Use a new run
for repeat experiments, rather than overwrite existing evidence.

Typical internal composition (variables below are supplied by the future
trusted run controller, not user text):

```python
store = SQLiteAuditStore("local-results/measurements/phase6.sqlite3")
store.create_run(manifest)  # RunManifest, registered once
# audit is the AuditRecord returned by capture_guarded_request(...).
store.append_observation(TrialObservation(key=trial_key, audit=audit))
snapshot = store.snapshot(manifest.run_id)
```

The caller may instead append a `TrialObservation` with `incomplete_reason`
when it has actually observed that failure. Cancellation and unexpected
capture errors still propagate from the existing capture seam. Storage does
not itself catch a pipeline error, automatically register a run, retry an
LLM call or guarantee a record after a crash. A storage error is not a
security block; a controller must account for missing observations separately.
Preflight/generation contradictions visible in the audit are rejected.

## Boundaries

The file contains typed metadata, not raw prompts/documents, model candidates,
API keys or free-text guard/exception diagnostics. Only a fixed reason code,
identifiers, routes, verdicts and observed durations are stored. This does
not constitute anonymization, encrypted storage, tamper-proof logging or
proof that a trial actually ran the declared configuration. Use synthetic
inputs, a trusted local filesystem and ignored local output paths. The path
check rejects traversal, symlinks, non-regular or hard-linked database files
and sidecars; it is not protection against a hostile process racing local
filesystem changes. The store is not exposed as a network service. It has no
retention manager, production auth, live event stream, pagination or public
read endpoint. A snapshot reads the run's observations into memory; use it
for small local experiments, not unbounded production telemetry.

## Tests and next work

`tests/test_phase6_audit_store.py` uses disposable real SQLite files, with
typed synthetic observations and independently stated expected accounting.
It covers round trips after reopen, missing/incomplete distinction, multiple
cases/baselines/repetitions, duplicate and foreign/out-of-plan rejection,
validation, workload separation, no diagnostic echo, path safety, rejection
of incompatible or corrupted metadata and rollback on duplicate writes. No
provider or detector inference is needed. The test data is not a security or
latency benchmark.

Next: a controlled evaluation runner that creates the actual configuration
fingerprints and associates trials with captured records; comparable execution
strategies and independent dataset labels; metrics and a read-only dashboard.
The protected HTTP path must continue to use the independent Safety Floor.
Naive experimental execution must not become a public security-policy switch.
