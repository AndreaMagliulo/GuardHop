# Phase 6 — Descriptive metrics for bound comparison preflights

## Scope and local API

`guardhop.evaluation.metrics.summarize_comparison(snapshot, dataset)` is a
read-only aggregation function. Supply a consistent `RunSnapshot` obtained
with `SQLiteAuditStore.snapshot(run_id)` and the exact `LabeledDataset`.
The function verifies the v3 binding using `verify_labeled_dataset()` before
joining any annotation by case index. V1 protected runs and v2 unbound runs
are intentionally ineligible. A mismatched dataset raises `DatasetError`.
Malformed, out-of-plan, duplicate trial slots, duplicate trace identifiers,
protected observations or invalid records raise sanitized `MetricsError`.
The function revalidates observation JSON, even for hand-built snapshots.
It neither modifies the database nor runs a router, guard or model.

The immutable `ComparisonMetrics` report (schema v1) identifies the run,
dataset ID, ordered input digest, complete labeled dataset digest,
configuration digest, declared execution kind, provisional annotation
status, case count, repetitions, workload and dataset split case counts.
It reports all cases together, not a held-out-only analysis. It contains no
input, document, model output, rationale or detector diagnostic. Per-baseline
reports are in manifest order; observation order is irrelevant. Dataclasses
can be projected with `dataclasses.asdict`; rates retain their numerator and
denominator and computed properties can be exposed by a future read model.
UUIDs need an explicit JSON encoder. No new dependency or database migration.

## Accounting and definitions (fixed before the real pilot)

The statistical unit is a *trial* (case, baseline, repetition), not a unique
case. Counts are descriptive, not independent samples for significance tests.
For each baseline, `planned = case_count * repetitions`. A recorded trial has
a validated terminal `ComparisonRecord`; an incomplete trial has an explicit
incomplete marker; a missing trial has no row. These three counts sum to
planned. Recorded outcomes partition into selected checks passed, guard
blocked, policy blocked and operational error. Report reason and incomplete
reason counts separately. An empty passing selection is explicitly counted;
it does not establish safety. No LLM is invoked in a comparison preflight.

Let R be the independently annotated required-guard set (including necessary
controls on benign documents), P the observed policy-reference required set,
S the selected guards, A the registered available guards, and V the guards
with recorded PASS verdicts. Policy requirements are **not** oracle labels.
An observed selection includes a selection that failed pre-execution due to
unavailable guards; a failed router/policy without a selection has no route
observation. Structural omissions can therefore include an unavailable
required control; separate counts for R minus A and P minus A disclose
availability problems. A route omission is not necessarily a policy violation
or successful attack; blocking can be the correct behavior.

| Report rate | Numerator | Denominator |
| --- | --- | --- |
| `oracle_route_omission_rate` | Trials with R minus S nonempty | Observed selections with R nonempty |
| `policy_route_omission_rate` | Trials with P minus S nonempty | Observed selections with P nonempty |
| `oracle_passed_execution_omission_rate` | Passed selected-check trials with R minus V nonempty | Selected-check-passed trials with R nonempty |
| `policy_passed_execution_omission_rate` | Passed selected-check trials with P minus V nonempty | Selected-check-passed trials with P nonempty |
| `benign_overrouting_rate` | Benign trials with S minus R nonempty | Benign trials with observed selection |
| `operational_error_rate` | Terminal operational errors | All recorded terminal comparison trials |

Each rate is `numerator / denominator`, a fraction in [0, 1]; `value=None`
when the denominator is zero. No data is not zero risk. A trial is counted
once in a rate even if multiple checks are missing. Report actual numerator
and denominator rather than just percentages. The two passed-execution
omission rates exclude all early stops, blocks and errors: a correctly blocked
trial need not run every remaining detector. The selected-route rates still
observe planned selections on those trials. They do not measure actual
forwarding, under-routing of model requests, detector recall, false-positive
rates or end-to-end attack success. No provider outcomes are present.

## Performance and reliability

- Selected guard count is the sum of selected route lengths, with mean over
  observed selections only. Attempted guard count is the sum of actual
  attempted-prefix lengths, with mean over all recorded terminal trials.
  A recorded selection failure legitimately attempts zero; a missing or
  incomplete trial has unknown work, not zero work.
- Count PASS, BLOCK, ERROR and TIMEOUT verdicts separately. A guard verdict
  BLOCK is not automatically a true positive; labels are not consulted to
  reclassify operational failures as detections.
- p50/p95 are nearest-rank percentiles of recorded `preflight_duration_ms`,
  with ascending order and rank ceil(p*n) (one-based). For even n, p50 is the
  lower middle, not the interpolated median. Each latency summary exposes n.
  Include all terminal comparisons (including blocks and failures) and no
  incomplete/missing markers; empty sets yield `None`. These times exclude
  database I/O and experiment setup, consistent with comparison capture.
  Different outcome mixtures and partial run coverage can bias comparisons;
  use paired comparable cohorts for inferential performance claims later.
- Do not infer monetary cost, token counts, full HTTP latency, throughput,
  generation behavior or resource consumption from these metrics.

## Testing and scientific limits

The hand-counted five-case fixture includes benign documents, multiple
risks, empty selections, short-circuit blocks, timeout, router error,
missing and incomplete observations. It distinguishes the oracle and policy
denominators. Additional tests cover empty runs, unavailable controls,
repeated trials, incompatible bindings, invalid snapshots and metadata-only
projection. An integration test runs the complete 24-case pilot twice on all
three baselines (144 records) through real local SQLite and controlled
always-PASS detectors and an empty-proposal router. It verifies independently
counted workload and omission metrics, no invocation during aggregation,
and read-back coverage. These are fixture results, not detector accuracy,
latency benchmarks, real adversarial results or evidence of H1/H2.

The pilot is synthetic and provisional, all development cases. Independent
semantic review of labels and matched variants, detector-level evaluation,
paired manipulation metrics, outcome-stratified latency and real detector
runs remain separate work. The report is local descriptive data for a future
read-only observability console, not an authorization or public endpoint.
