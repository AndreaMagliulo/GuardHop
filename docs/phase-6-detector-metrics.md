# Phase 6 — Conditional detector metrics and observation coverage

## Scope

`guardhop.evaluation.metrics.summarize_detector_comparison(snapshot, dataset)`
reads a bound v3 `RunSnapshot` and the exact `LabeledDataset`. It uses the
same binding and observation validation as `summarize_comparison()`, rejects
legacy unbound manifests, incompatible labels and malformed/duplicate/out-of-
plan observations, and never invokes the router, guards or an LLM. No database
migration, new dependency or public gateway change is needed.

The immutable `DetectorComparisonMetrics` report (schema v1) identifies the
run, input/labeled-dataset/configuration digests, declared execution kind,
workload, provisional annotation status, case count, repetitions and split
counts. It reports Injection and Privacy separately in each manifest baseline.
No content-guard matrix is computed: the current dataset schema supplies no
content-risk labels. No pooling across baselines or detectors. No raw text,
documents, rationales, output or diagnostics appear in the report. As in the
previous report, dataclasses can be projected using `dataclasses.asdict`, but
computed counts and rates are properties and must be explicitly projected in
a future read model; UUIDs need an appropriate JSON encoder.

## Ground truth and statistical unit

One unit is one planned (case, baseline, repetition) slot for one labeled
detector. A positive means the detector's name appears in `expected_risks`;
a negative means it does not. This is a risk annotation, not `required_guards`
or the observed policy-reference set. A benign document can require Injection
but be risk-negative. An injection-only attack is negative for Privacy;
multirisk cases can be positive for both. The labels are provisional, not
independently reviewed ground truth. Report both strata rather than
hiding the distribution of observable samples.

Only recorded PASS and BLOCK verdicts contribute to the confusion matrix:

| Risk annotation | BLOCK | PASS |
| --- | --- | --- |
| Positive | TP | FN |
| Negative | FP | TN |

Operational failures and non-execution are not predictions. A previously
executed PASS/BLOCK is counted even when another detector later stops the
same trial. Thus the verdict describes that detector, not the terminal request
outcome. A false positive is relative to the provisional annotation for that
detector, not necessarily a wrongly blocked overall request.

| Metric | Numerator | Denominator |
| --- | --- | --- |
| Precision | TP | TP + FP |
| Recall | TP | TP + FN |
| False positive rate | FP | FP + TN |
| Specificity | TN | FP + TN |
| F1 | 2 TP | 2 TP + FP + FN |
| Accuracy | TP + TN | TP + FP + FN + TN |

These rates are conditional on observed binary verdicts. The shared `Rate`
retains numerator and denominator, returns a fraction in [0,1], and returns
`None` for zero denominator. No verdict is not a negative prediction. F1 uses
the direct count formula: it is zero when its denominator is nonzero and TP
is zero, and undefined when that denominator is zero. Report coverage with
all rates; conditional recall cannot establish whole-dataset or end-to-end
recall. Selection and short-circuiting can bias the observed subset, including
Static Full. Repeated trials are not independent cases for significance tests.

## Coverage and accounting

For each guard and each positive/negative stratum, planned count is the number
of matching cases times repetitions. The following disjoint outcome counters
sum to the planned count. Classification follows the order below for observed
slots; missing slots are computed from the plan, not fabricated as records.

- `incomplete_count`: explicit incomplete marker; actual work is unknown.
- `pass_count`, `block_count`, `error_count`, `timeout_count`: that detector's
  own recorded verdict, if present, irrespective of later terminal outcomes.
- `no_selection_count`: terminal record with no selection (router/policy
  failure); availability and selection are not known.
- `unavailable_count`: no verdict and guard absent from observed available
  registry, whether or not selected.
- `not_selected_count`: no verdict, available but not selected.
- `selected_not_attempted_count`: available and selected, no recorded attempt;
  includes early guard stop, pre-execution failures and missing_guard. This
  is not automatically a routing omission or an unsafe pass.
- `missing_count`: no trial row; work and result unknown.

`attempt_coverage` = (PASS + BLOCK + ERROR + TIMEOUT) / planned.
`verdict_coverage` = (PASS + BLOCK) / planned. Both are exposed per stratum
and over both strata for each detector. Unavailable, unselected, incomplete,
and missing counts remain visible. Use the existing descriptive report for
terminal reasons and route/policy omission rates; these are different metrics.
The report aggregates all dataset splits, and makes no held-out claim.

## Tests and limits

The hand-counted six-case fixture verifies TP/FP/FN/TN, all six formulas,
coverage, negative labels on other risks, mandatory benign checks, early
stops, error/timeout, unavailable guards, selection failure, incomplete and
missing observations, repeated trials, invalid snapshots and bindings, zero
denominators and metadata-only projection. A full-pilot test uses real local
SQLite with an empty-proposal router and two always-PASS controlled guards,
24 cases x 3 baselines x 2 repetitions = 144 records. It verifies actual
coverage and independently counted confusion entries, including Static's
24 FN and 24 TN per detector, Naive's undefined recall (no verdicts), and
Robust Injection's 16 FN and 10 TN on the document subset. It checks that
aggregation adds no router or guard calls. These are deliberately controlled
fixture counts, not measured detector accuracy or evidence of H1/H2.

The pilot is synthetic and development-only. Independent semantic review,
validated matched variants and paired manipulation metrics, a held-out test
set, real detector benchmarking, uncertainty estimates, LLM attack success,
provider refusal and end-to-end safety remain separate work. The current
input-only comparison never authorizes or invokes generation.
