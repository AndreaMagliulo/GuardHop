# Phase 6 - Input-only comparative experiment runner

## Scope

`evaluation/benchmark.py` now provides `run_comparative_experiment()` for a
controlled, local comparison of Static Full, Naive Adaptive and Robust
Adaptive. It calls the existing `run_baseline_preflight()` harness, using the
same router, registry, detector implementations and sequential guard loop for
all three baselines. There is deliberately no LLM adapter or output checker
parameter. Naive is a laboratory path, not an authorization to skip the
Safety Floor of the protected HTTP gateway. No public API has changed.

The existing `run_robust_experiment()` retains its input-only and generation
modes, original manifest version and configuration fingerprint. Do not mix
its protected records with comparative measurements, even for Robust.

## Versioned records and SQLite

`ComparisonRecord` (schema v1) is a typed, metadata-only terminal observation:
trace UUID, baseline, measured `preflight_duration_ms`, status, allowlisted
reason, selection if known, attempted guard IDs, observed guard results and
`adapter_invoked=false`. The `ComparisonSelection` retains proposal (None
means not observed), reference requirements, selected and available guard
IDs, and the actual policy action if applicable. Its derived properties
identify omitted reference guards and unavailable guards. These reference
requirements are not the independent dataset oracle.

Static's proposal is None, Naive preserves omissions, and Robust records the
union of proposal and policy requirements. A passing empty selection remains
`selected_checks_passed`, with no attempted guards. It is not evidence that
an input was safe. The record validator checks selection semantics, status
and reason, the attempted route prefix, result IDs and short-circuit verdicts.
Errors, timeouts, unavailable guards and policy blocks retain their distinct
reason codes. No raw prompt, document, model candidate, guard diagnostic or
exception text is a persistence field.

`RunManifest` v2 requires workload `comparison_preflight` and the ordered
baseline tuple `(static, naive, robust)`. A `TrialObservation` contains
exactly one protected `audit`, comparative `comparison`, or incomplete
marker. The comparative record must match the key baseline. `SQLiteAuditStore`
rejects a protected audit in a comparison run and a comparison record in a
protected run; it revalidates nested fields and checks row identities on read.
Trace UUID uniqueness spans both record types. Duplicate trials are rejected.
`RunSnapshot.recorded_count` counts both kinds of terminal observations;
incomplete and missing slots remain distinct from all security outcomes.

The physical SQLite schema (application ID and user_version 1) is unchanged:
existing databases and old v1 JSON records can be read without migration.
New v1 protected records retain their original JSON shape. Older application
code cannot interpret the new v2 manifests; do not treat mixed-version
clients as supported. This is local trusted storage, not tamper-proof logging.

## Plan, schedule and time

Pass a fresh run UUID, ordered synthetic/sanitized `ChatRequest` instances,
positive repetitions, declared execution kind, non-secret runtime SHA-256,
router and executor. The runner validates and copies all input cases before
registration and the first await. The total plan has at most 10,000 slots,
including the factor of three for the baselines. The shared input fingerprint
retains schema `guardhop.synthetic-inputs.v1`. The configuration digest uses
`guardhop.comparison-runner.v1`, the baseline tuple, workload, execution kind,
actual registry IDs, supplied runtime configuration digest and schedule
`case-major-rotating.v1`. Fingerprints do not attest the runtime; keep the
components, policy and model/guard settings fixed. Dataset labels and source
provenance still require an independent contract.

For every case in input order and repetition starting at zero, rotate the
baseline tuple left by `(case_index + repetition_index) % 3`. For example,
case zero, repetition zero: Static, Naive, Robust; repetition one: Naive,
Robust, Static. Each slot executes once. Rotation reduces systematic
first-position bias, but is not full randomization or proof of balanced
warm-up/thermal conditions. The snapshot sorts by key, not execution time.

`perf_counter_ns()` brackets the existing baseline harness. The observed
wall-clock time includes input validation, reference-policy acquisition,
router when applicable, guard execution and projection inside that harness.
It excludes UUID creation, the additional record projection/validation,
SQLite I/O and experiment setup. This is not HTTP latency, generation latency,
or a breakdown of router/policy stages. Report the instrumentation overhead
when interpreting comparative timings. Guard durations retain the executor's
existing semantics; no missing stage durations are invented.

## Failures and recovery

Every ordinary terminal observation, including operational failures, is
persisted once and the runner continues. An unexpected capture/projection
exception writes `capture_failed` and stops; later slots are missing.
Cancellation propagates after best-effort recording of `cancelled`. A storage
failure propagates immediately; it must not be relabelled as a security
block or cause a retry. Prior committed rows remain accessible by run UUID.
There is no implicit resume, automatic retry or overwrite. A process crash
can still leave an unrecorded slot. Check expected, recorded, incomplete and
missing counts; a fully recorded run is not necessarily a successful run.

## Example composition

```python
from uuid import uuid4
from guardhop.evaluation.benchmark import run_comparative_experiment
from guardhop.evaluation.logger import SQLiteAuditStore

# Inside a trusted local async evaluation context, with fixed components,
# a documented non-secret configuration digest and synthetic ChatRequests.
run_id = uuid4()
store = SQLiteAuditStore("local-results/measurements/phase6-comparison.sqlite3")
snapshot = await run_comparative_experiment(
    store, run_id=run_id, cases=cases, repetitions=3,
    execution_kind="offline", runtime_configuration_sha256=configuration_digest,
    router=router, executor=executor,
)
```

This is a composition example, not a standalone CLI or a measured result.
`offline` refers to controlled test components, not evidence from real
models. The database contains no prompt or response text and belongs in the
ignored local-results directory. The runner uses synchronous SQLite operations
inside the serial async laboratory harness; never call it from the public
HTTP request path.

## Verification and next

The comparative runner tests use the actual selection and guard execution
loop, trusted-boundary helper, policy engine and disposable SQLite databases
with controlled guards/router. They cover rotation, exact calls, omitted
versus empty or unknown routes, block/error/timeout, workload separation,
old record compatibility, immutable input copies, measured time, malformed
records, duplicate traces, cancellation, capture failures and failed writes.
No real model inference or statistical comparison is established by these
tests. Next: independently labelled datasets and matched adversarial pairs,
metrics with valid denominators, repeated real-detector runs, separate
controlled generation evaluation if appropriate, and a read-only dashboard.
