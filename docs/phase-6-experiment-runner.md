# Phase 6 - Controlled Robust experiment runner

## Scope and design

`evaluation/benchmark.py` now provides `run_robust_experiment()`, the first
internal run controller. It composes the existing trusted-boundary helper,
timed capture and SQLite store. It uses the unchanged protected pipeline and
its independent Safety Floor. It does not expose a baseline selector, change
HTTP endpoints, bypass mandatory checks or implement Static/Naive execution.
This is a functional runner, not yet a comparative benchmark.

The caller explicitly provides a fresh run UUID, an ordered list or tuple of
synthetic/sanitized `ChatRequest` instances, positive repetitions, declared
execution kind, a non-secret runtime-configuration SHA-256, router and
executor. Preflight requires neither adapter nor output checker; generation
requires both. The runner limits a plan to 10,000 trial slots for the small
local experiment and validates and copies all cases before registering it or
invoking any component. The bound is on trial count, not total memory or
inference cost. Choose small, appropriate cases and repetitions.

## Identity

The manifest's baseline is exactly `robust`; it is not caller-selectable.
The workload is derived from the supplied components. The caller provides
`run_id` so a registered run remains discoverable by UUID after a failure or
cancellation. Duplicate IDs fail before executing a trial. No implicit
resume, automatic retry, overwrite or baseline switch is offered.

For this input-only slice, canonical JSON is serialized with sorted object
keys, compact separators, ASCII escaping and no non-finite numbers, then
hashed with SHA-256. The dataset payload is
`{"schema":"guardhop.synthetic-inputs.v1","cases":[...]}`; cases contain
exactly the validated prompt and external-document fields in the declared
order (including null documents). The caller's objects are copied before
any await. Do not fingerprint real private inputs or credentials. This
identifies the input content/order, not independent oracle labels, provenance
or dataset license. The labelled dataset contract must extend/version the
fingerprint before formal evaluation.

The configuration payload has schema `guardhop.robust-runner.v1`, baseline,
workload, declared execution kind, sorted available guard identifiers and
the caller's `runtime_configuration_sha256`. That digest must identify a
non-secret, documented configuration (code, policy, model/guard versions,
parameters and relevant environment). It is checked for syntax; actual
registry names are observed. This is not a measurement of provider/model
identity or an attestation of the caller's configuration. The caller must
keep the policy and components fixed for the run, including their parameters.
Run UUID, case count and repetitions remain separate manifest fields;
no credentials or private inputs belong in the runtime fingerprint.

## Execution and accounting

The runner registers the plan once, then visits case-major order with
repetition index increasing from zero for each case. For every slot it
builds a fresh guard input and server-derived document-presence context from
the validated request, calls `capture_guarded_request()` exactly once and
appends only the resulting `AuditRecord` in a `TrialObservation`. The
internal `PipelineOutcome` is neither persisted nor returned. The existing
capture duration excludes storage, manifest preparation and dataset hashing;
it is not HTTP latency or an independently measured per-stage duration.

All terminal pipeline outcomes are recorded as returned, including policy
blocks, input/output blocks, provider refusals, timeouts and operational
errors. These are distinct from an unexpected exception escaping capture.

| Situation | Runner behavior |
| --- | --- |
| Terminal captured outcome | Append audit; continue to next planned slot. |
| Exception escaping preparation/capture | Append `capture_failed` incomplete marker, stop and return snapshot; later slots are missing. |
| Cancellation during preparation/capture | Best-effort append `cancelled`, propagate cancellation; no new trial. If storage rejects the marker, the slot remains missing. |
| Database registration or append fails | Propagate storage error, stop; no retry or invented verdict. Prior committed observations remain. |

Capture does not distinguish failure before generation from projection failure
after generation. Do not invent a stage or repeat a possibly completed model
call. Unexpected capture failures stop the run conservatively. A caller
receiving a snapshot must check recorded, incomplete and missing counts;
fully recorded does not mean all requests succeeded. Cancellation propagates;
a process crash may still leave slots missing. Reopen the store and use
`snapshot(run_id)` to recover accounting. Use a new UUID for any deliberate
repeat, and retain prior evidence. The internal async runner deliberately
uses synchronous SQLite operations for serial local experiments; do not
invoke it in the public HTTP request path.

## Example composition

```python
from uuid import uuid4
from guardhop.core.models import ChatRequest
from guardhop.evaluation.benchmark import run_robust_experiment
from guardhop.evaluation.logger import SQLiteAuditStore

# Inside an async, trusted local evaluation context; components and a
# non-secret configuration digest are prepared by the caller.
run_id = uuid4()
store = SQLiteAuditStore("local-results/measurements/phase6.sqlite3")
snapshot = await run_robust_experiment(
    store,
    run_id=run_id,
    cases=[ChatRequest(prompt="Summarize a fictional architecture note.",
                       external_document="The note discusses modular testing.")],
    repetitions=1,
    execution_kind="offline",  # Only when using controlled offline components.
    runtime_configuration_sha256=configuration_digest,
    router=router,
    executor=executor,
)
```

This is a composition example, not a standalone CLI or a real inference
result. The current module does not start/close a managed runtime, own
provider credentials, create independent labels, aggregate measurements or
serve a read API. Never persist raw prompts, documents, candidate output or
exception diagnostics. SQLite is local trusted storage, not a production
security audit or tamper-proof log. Use the existing ignored output directory.

## Verification and next

`tests/test_phase6_experiment_runner.py` exercises the actual pipeline, policy,
executor, timed capture and SQLite storage with controlled offline detector
and provider components. It verifies deterministic slot ordering, canonical
fingerprints and their changes, validation before execution, copied cases,
workload consistency, mandatory route enforcement, distinct terminal outcomes,
metadata-only persistence, duplicate runs, cancellation and storage failure,
and an injected projection failure after adapter invocation. These are not
real model performance or detection-accuracy measurements.

Next: implement the controlled Static Full and Naive Adaptive paths without
weakening the protected gateway's policy or route invariants; agree independent
labels and equivalent workload; implement repeatable benchmark and metrics.
The future console consumes observed data, not fictional events; this runner
produces terminal records for inspection/replay, not a live stream.
