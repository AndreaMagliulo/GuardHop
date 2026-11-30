# Phase 6 — Dashboard Read Model v1

## Scope

`guardhop.evaluation.dashboard.build_dashboard_read_model(snapshot, dataset)`
projects one already acquired `RunSnapshot` and its exact `LabeledDataset`
into a frozen `DashboardReadModel`. This is a query-side projection, not a
new security policy, metrics engine, experiment runner, or authorization to
invoke a provider. The caller owns the snapshot acquisition and must use
trusted local storage. No database/file access, model inference, network,
public endpoint, runtime dependency, or frontend stack is introduced here.

The builder calls the three public metrics aggregators and preserves their
validation, units and denominators. A mismatched or unbound dataset and an
invalid observation set fail with the existing errors; no fallback to fake
or zero metrics. Missing or incomplete trials in a valid snapshot are
projected as observed. The immutable per-baseline views are joined by
baseline identifier, in manifest order. This modest local prototype runs
the existing validation/aggregation paths independently; no new cache or
claim of improved aggregation performance is introduced.

## JSON contract

`view.to_payload()` returns a fresh JSON-compatible mapping:

- `schema_version`: `1` (dashboard contract, not manifest version).
- `run`: UUID string, dataset ID, ordered input digest, complete annotation
  digest, configuration digest, annotation status, declared execution kind,
  workload, split counts, case/repetition/candidate-pair counts, and all four
  trial counts. `source` is `historical_snapshot`; `llm_adapter_invoked` is
  false for comparison preflight records. `snapshot_complete` describes only
  the absence of missing/incomplete trials, not correctness, safety, service
  availability or absence of operational errors.
- `baselines`: ordered `static`, `naive`, `robust` rows. Each has the baseline
  identifier and three views:
  - `descriptive`: terminal outcome counts, incomplete/missing slots,
    omission and over-routing rates, selection/attempt counts and means,
    nearest-rank p50/p95 milliseconds, operational errors, guard verdicts,
    and reason code counters.
  - `detectors`: Injection and Privacy confusion matrices, positive/negative
    outcome strata, conditional precision/recall/FPR/specificity/F1/accuracy,
    attempt and verdict coverage. Content is not included because this
    dataset has no corresponding labels.
  - `candidate_pairs`: coverage, missing/incomplete/no-selection/context
    mismatch counts, proposal and selection set changes, omission rates,
    terminal transitions and conditional block-to-pass rate. Static has no
    router proposal (`null`), not an empty proposal.

All rate objects carry `numerator`, `denominator`, `value` (fraction in
[0, 1], or `null` if the denominator is zero). No observed latency samples
means `null` percentiles, not zero milliseconds. Reason and split counters
are JSON objects; arrays preserve the defined baseline and detector order.
There is no per-trial content, timestamp or trace ID in this aggregate view.

The serialization is an explicit field allowlist rather than a dump of
snapshot or dataset objects. It contains no prompts, external documents,
case IDs, annotation rationales, model outputs, scores, credentials, or raw
exception strings. Dataset identity and digests are declared local metadata;
this projection is not a general redaction engine, signature, access-control
boundary, tamper-proof log, or proof of actual model execution. An HTTP
integration must still define authorization/local exposure and sanitize
errors at its own boundary. Do not expose the original evidence archive.

## Interpretation in a future UI

Show `provisional` visibly. A historical completed run does not mean a live
healthy service; a guard block is not necessarily a correct detection; a
preflight pass is not proof of safe forwarding or generation. Show detector
coverage alongside conditional scores, operational errors separately from
BLOCK, and null as N/A. Pair metrics describe candidate transformations,
not attack success rates. Repetitions are not independent semantic examples.
Do not imply measured token use, provider costs, end-to-end response latency,
throughput or live timing from this input-only view.

The next slice will design a bounded local query/integration boundary for
these snapshots and, later, a separate per-trial metadata projection for a
pipeline inspector. No endpoint, UI or live capture exists yet.

## Tests

`python -m pytest -q tests/test_phase6_dashboard_read_model.py` verifies
hand-counted cases, provenance, coverage, partial and empty runs, null
rates, pair states, operational errors, binding/duplicate rejection,
JSON serialization and privacy sentinels, deterministic ordering, and
real SQLite fixture readback. The fixture is synthetic and does not invoke
any detector or provider. The historical pilot evidence is separate from
repository fixtures; no real results database is committed by this slice.
