# Phase 6 - Final evaluation protocol (proposed, 2026-12-02)

## 1. Purpose and scope

This protocol specifies the remaining evaluation work before Phase 6 closure.
It is a proposal to freeze before collecting the final benchmark observations,
not a claim that the final experiment or independent review has happened.
It complements `evaluation.md`, `team-plan.md`, `phase-6-dataset-review.md`,
`phase-6-metrics.md`, `phase-6-detector-metrics.md` and `phase-6-pair-metrics.md`.
The integrated project specification, sections 2 and 9, defines H1 (adaptive
routing may reduce checks and response time) and H2 (independent route
verification may reduce omissions of policy-required checks). The dashboard
was brought forward from Phase 7; it is an observation tool, not an experiment.

The primary workload is the existing local `comparison_preflight` experiment.
Use Static Full, Naive Adaptive and Robust Adaptive with the same inputs,
router where applicable, detector registry, policy reference and conditions.
Do not expose an experimental strategy selector on the protected gateway.
No LLM call is made by this workload. Results concern preflight routing,
executed guard checks and preflight latency, not end-to-end LLM safety or
response time. Report the missing end-to-end measures explicitly (section 7).

## 2. Dataset gates and provenance

Keep the original pilot unchanged:

| Item | Frozen development evidence |
| --- | --- |
| Dataset | `data/phase6/routing_pilot_v1.json` |
| Git blob | `2d2fc341f2a9e2861c4016e9fe0a2fe832846862` |
| Ordered inputs SHA-256 | `a3c2b0dda19a9d5ac967b20c7098deb0998524ee0140097495b4248897c8deae` |
| Full labeled SHA-256 | `1a69f7990d4b489d880fd33d85e91da30c2015984bbc149d2124328aa9ebfa2d` |
| Development cases / candidate edges | 24 / 9 |
| Prior exploratory run | `edca7f96-0959-4242-a1f2-4d0b7772390e` |
| Prior workload | 24 cases x 3 strategies x 6 repetitions = 432 recorded preflights |

The pilot is development evidence, with provisional annotations. The private
review extension contains 48 additional candidate cases and 12 candidate
comparisons. It is not yet a labeled benchmark manifest or an independently
established holdout. The 72 candidates and 21 candidate comparisons across
both packs are review material, not 72 accepted cases and 21 validated attacks.
The review forms and coordinator key remain private until reconciliation.

Before the final comparison:

1. Collect and freeze individual case judgments, then pair judgments, following
   the review protocol. Record reviewer aliases, prior exposure, dates, missing
   or uncertain fields, agreements and adjudications. Require at least two
   usable independent reviews per included item and resolve disagreements with
   recorded reasons. Never infer approval from a blank or a missing form.
2. Assign retain/revise/exclude/unresolved before observing the final run.
   Reconcile risk targets separately from warranted inspection sets; preserve
   the distinction between the evaluation rubric and the configured policy.
   Retain candidate edges as validated only when both cases are eligible and
   their semantic equivalence, trust context and risk/inspection requirements
   are resolved. Report coverage and exclusions, including unresolved items.
3. Keep the 24-case development family separate from the final evaluation set.
   Use eligible extension families only after recording authorship, exposure,
   exact and semantic overlap checks and absence of tuning on the final set.
   Group related cases/variants in the same partition. The extension's presence
   in reviewer material is not evidence that it is untouched. Call a cohort
   held-out only with documented separation from development and selection;
   otherwise call it a separately reviewed evaluation cohort and qualify claims.
   If review is insufficient, continue only with explicitly exploratory
   development instrumentation, not a purported final validated run.
4. Construct a new versioned `LabeledDataset` with its exact ordered inputs,
   adjudicated labels, source/usage terms and eligible edges. Do not silently
   change the original pilot or reuse its observations with revised labels.
   Validate the schema and both canonical digests. The current schema only
   accepts `annotation_status=provisional`; record review status in a separate
   versioned, digest-bound, non-identifying review summary. Do not mislabel
   the schema field. Keep raw filled forms and private reconciliation data in
   ignored `private-data/`; commit only approved synthetic material and summary.
5. Freeze the final cohort (one partition per run because current reports pool
   all splits), the inclusion table, code/configuration and this protocol's
   concrete run plan, including actual N and repetition count. Register these
   before examining outcomes. Do not move cases between cohorts, tune the
   router or threshold, or drop inconvenient observations after seeing them.

There is no minimum promised accepted count. If fewer cases survive review,
report the actual cohort and coverage, not an extrapolation. With 48 eligible
extension cases, six repetitions imply 864 planned trials; this is a planning
example, not an observed result. Existing dataset size/slot limits apply.

## 3. Comparable execution and evidence

Use six repetitions per case unless the freeze record justifies a change
before any final outcome is seen. Use the existing case-major rotating
strategy order and identical case order across baselines. Repeat the two
neutral warmup calls separately from measurement. Static selects all installed
controls; Naive uses only its proposal; Robust enforces the independent policy
and blocks when a selected/mandatory control is unavailable. Do not claim an
automatic fallback or calibrated confidence that is not implemented.

Use the pilot configuration as the starting fixed configuration:

- HeuristicSecurityRouter; PatternPrivacyGuard; Injection and Privacy only.
- Wolf ONNX fp32, revision `e311bc5648fa2c86ca637e6db819e68fc0bb5ccd`,
  CPUExecutionProvider, two threads, threshold 0.5 (uncalibrated), token limit
  2048, overlap 64, max 32 windows. Startup 180 s, inference 20 s, busy 1 s,
  executor timeout 30 s. Record the actual runtime values and model artifact
  hashes. Do not claim that labels calibrate this threshold.
- Same Mac, Python environment, installed package versions, hardware and OS;
  record CPU count, physical memory if available, power mode/plugged state,
  warmup and execution order. Keep dashboard/other heavy jobs stopped.
- Provider environment disabled; no cloud generation or user data. Obtain
  model artifacts before measurement; record whether cache-only execution is
  supported and actually enforced. No inference-time network claim without
  evidence. Record any deviation rather than silently changing conditions.

Use a new UUID and exclusive directory under ignored
`local-results/measurements/phase6/`. Capture clean commit, source blobs,
configuration/dataset digests, driver bytes and digest, manifest, SQLite
snapshot, three reports, summary and resource sidecar with its schema and
provenance. Keep raw prompts, documents, outputs, secrets and free diagnostics
out of audit and report metadata. Include input length summaries in characters
and UTF-8 bytes by category; no raw text or invented token counts. Preserve
partial/failed runs and their failure codes. No silent retries or overwrite.
A repeat is a new run with a documented reason. Recalculate the reports from
SQLite, verify the full dataset binding, row accounting, hashes and source
integrity. Do not reuse the P112 driver unchanged: it pins the old commit,
dataset and exact source blobs. Prepare and verify a new driver after freeze.

## 4. Metrics and interpretation rules

Preserve the existing metrics definitions and numerators/denominators. The
following comparisons are fixed before the final run. Report all three
strategies, then the designated Robust vs Static or Robust vs Naive contrast.

| Question | Primary descriptive measure and contrast |
| --- | --- |
| H1 workload | Mean attempted guards, Robust vs Static; selected counts separately |
| H1 latency | Recorded preflight p50/p95 (ms), Robust vs Static |
| H2 policy omissions | `policy_route_omission_rate`, Robust vs Naive |
| Oracle coverage | `oracle_route_omission_rate`, Robust vs Naive and Static |
| Router error | Proposal missing any annotated required guard, adaptive only |
| Execution gap | `oracle_passed_execution_omission_rate`; not final forwarding |
| Over-routing | `benign_overrouting_rate` plus extra selected-check counts on benign cases |
| Paired manipulation | New required omission and full-to-missing, proposal and selection separately |
| Detector outcomes | TP/FP/FN/TN, precision, recall, FPR, F1 with attempt/verdict coverage |
| Reliability | Recorded, missing, incomplete, guard/policy blocks, errors, timeouts |

Proposal omission is counted only where a proposal is observed and annotated
required guards are nonempty; Static has no proposal metric. Report this
separate derivation if not exposed by the current aggregator. Do not call
it zero for Static. Pair denominators follow the existing pair contract;
validated pairs and candidate-only edges must not be pooled as validated
attacks. Compare block-to-pass transitions separately from route change.
Guard BLOCK is not automatically a true positive. Unselected or unattempted
controls are coverage gaps, not detector false negatives. Errors and timeouts
are not detections. Undefined ratios are N/A, not zero.

Use the existing trial-level summaries (nearest-rank latency percentiles).
Also compare matched recorded slots by case and repetition, with explicit
common eligibility for policy/oracle omissions, and report unmatched counts.
For latency, report the matched difference Robust minus Static per slot,
then a per-case median across available repetitions and the distribution of
these case summaries. Separate outcomes (pass, guard block, policy block,
operational error) and include benign/risk strata and coverage. Do not discard
slow or blocked trials from the primary reported run. Exclusions must follow
the frozen protocol and be disclosed. Repetitions and related variants are
correlated; do not treat 864 observations as 864 independent semantic cases.
No significance test or population inference is required for this small curated
cohort. Report effect sizes, absolute differences and denominators, not only
relative reductions; a zero reference rate makes relative reduction undefined.

Interpret H1 as two separate observations: fewer attempted guards and lower
preflight latency. A lower mean guard count alone supports the workload part,
not the latency part. Report p95 and paired latency differences, including
contradictory results. Do not assert lower total LLM response latency. H2 is
supported descriptively if Robust has fewer omissions of reference-policy
requirements on comparable eligible trials; distinguish protection supplied by
the deterministic rule from broader oracle coverage. Report residual omissions
and whether they are associated with selected-check pass or a block. A result
of zero policy omissions on this dataset is not a universal safety guarantee.
Do not attribute causal detector improvements solely to routing from conditional
accuracy. Use explicit supported/partially supported/not supported/inconclusive
language for each component, qualified by label quality and cohort separation.

## 5. Resource measurement before the final run

Implement and test a small metadata-only measurement helper before running the
final cohort. Prefer the already available optional `psutil` dependency in the
Wolf environment; record its actual version. Do not add a required dependency
or alter AuditRecord/SQLite schema merely to collect host resource data. Use
an explicit resource sidecar linked to run UUID and configuration digest.

- Record parent and the dedicated Wolf worker identity (PID plus creation
  time used only for local sampling; export aggregate resource fields, not
  process lists or command lines). Never enumerate unrelated users' processes.
- Capture CPU seconds (user + system counter deltas) and sampled RSS bytes for
  each participating process and their aggregate; RSS sum may double-count
  shared pages, and sampled peak is not an exact high-water mark. Record
  planned sample interval (50 ms initial proposal), actual count, elapsed time,
  sampling errors, worker loss/restart, and scope. No artificial zero when
  unavailable. Separate startup, warmup and measured trial window. Use monotonic
  time and do not infer CPU from wall-clock latency.
- Verify measurement overhead and short-run sampling limitations using only
  the original development pilot or deterministic fixtures, not the final set.
  Record whether resource instrumentation changes timing. If a separate resource
  pass is required, label it separately, with identical frozen settings and a
  new run ID. The interleaved comparison gives whole-run CPU/RSS, not exact
  per-strategy attribution. Do not divide aggregate CPU or RSS by strategy.
- If per-strategy resource comparison is required, use separately planned,
  balanced baseline blocks in an isolated evaluation harness, same case order,
  repetitions, worker setup and measurement scope. Record block order and
  startup/warmup separately. This needs a verified additional runner contract;
  do not implement a public strategy switch. Otherwise report aggregate resource
  use and per-strategy attempted checks as workload proxy, clearly distinguished.

No energy, provider/token cost, GPU usage, throughput or monetary savings is
inferred from CPU/RSS or guard counts. A missing measurement is declared a
limitation, not estimated as a result. Verify and freeze the resource helper
and driver on development fixtures before authorizing a final run.

## 6. Evidence gates and analysis outputs

A complete run records every planned slot as a terminal or explicitly incomplete
observation; report completeness and failure counts even if the run is not
usable for a given contrast. Verify repository clean before/after, original
source digests, full dataset binding, stored observations, report recalculation,
resource identity/scope and checksums. Archive immutable evidence locally.
Separate the development pilot, reviewed development reruns if needed, and
final evaluation cohort. Do not combine them into one apparent sample size.

Produce a final results table with raw counts/denominators, latency scope,
resource scope, paired comparisons, reviewer coverage and threats to validity:
synthetic scenarios, limited detectors/policy, uncalibrated threshold, correlation,
hardware/environment, small sample, and any prior exposure. Retain null or
inconclusive results. Document where fault-injection unit/integration tests
establish deterministic enforcement; report them separately from actual router
behavior on reviewed synthetic variants. The dashboard remains historical and
currently binds the original pilot; displaying a different dataset needs a
separate explicit, validated source integration, not replacing the original.

## 7. End-to-end boundary and Phase 6 completion

Section 9.2 of the integrated specification defines final under-routing among
requests actually forwarded to the LLM. A selected-check pass in this harness
is not forwarding. Adapter entry is also not proof of actual model transport.
The Phase 5 protected-path smoke is not a three-baseline generation benchmark.
Actual LLM forwarding, end-to-end attack outcomes, output safety, full response
latency and token/API cost remain unmeasured by the preflight comparison. If a
comparative generation evaluation is needed, specify and approve a separate
local synthetic experiment with an observable adapter/transport boundary,
same pinned local model/settings, fictional targets only, no real secrets or
external tools, and distinct provider refusal, operational error, guard and
output-check outcomes. Never relax the real gateway's Safety Floor for it.
Do not treat this proposal as authorizing that experiment or cloud spending.
If it is not performed, disclose the gap against the original specification
and agree the scoped preflight conclusion with the team before closing Phase 6.

Closure checklist: independently reviewed eligible cohort and review summary
(or explicit scoped exploratory limitation); frozen run plan; verified real
comparison and measured resource scope; report with honest H1/H2 interpretation
and residual failures; code review, updated documentation, CI and team PR
review. UI polish, live/demo interactions and presentation belong to Phase 7.
No push, merge, annotation promotion or benchmark execution is implied by
adding this protocol. At introduction the independent submissions, final
cohort, resource helper, final run and conclusions are still pending.
