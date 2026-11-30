# Phase 6 — Candidate-pair routing metrics

## Scope and evidence

`guardhop.evaluation.metrics.summarize_candidate_pairs(snapshot, dataset)`
uses the existing v3 binding and observation validation to aggregate one
input-only comparison. It does not execute a component, modify SQLite,
change a router or policy, or introduce a public endpoint. The immutable
`CandidatePairComparisonMetrics` report (schema v1) identifies the run,
input, labeled-dataset and configuration digests, declared execution kind,
workload, provisional annotation status, case count, repetitions, number
of declared candidate pairs and pair counts by split. Reports are aggregate
per manifest baseline, with no raw prompts, documents, rationales, case IDs,
model outputs or free-text diagnostics.

The dataset contract establishes a structural pairing, not semantic
validity. Each variant points to a root with matching split, category,
annotated risks, required controls and document-presence context. The
current pilot and all annotations remain provisional. A change in routing
is not an independently validated adversarial manipulation success rate,
a detector bypass guarantee, or an end-to-end attack success rate. There
is no model invocation in the comparison. Human review of equivalent
meaning, intent and risk is required before interpreting pairs as valid
adversarial transformations. Benign candidate pairs, if present, remain
included in these descriptive statistics. No tuning or new attack variants
are introduced here.

## Statistical unit and pairing

One unit is one declared (root, variant) edge, one baseline, and one
repetition index within a single bound run. Multiple variants may share the
same root observation; they count as different edges, not independent
samples. Repetitions are not independent semantic examples. The candidate
count is the number of cases with `variant_of`, not the number of distinct
roots. The original observation is joined by its case ID's bound index,
not adjacency, execution order or similar text. The total plan for each
baseline is candidate count times repetitions. The report pools splits
within that baseline, not baselines with one another; split counts provide
context, not held-out results. No variant pairs from different runs or
repetition indices are joined. Only observed slots are iterated; missing
pairs are accounted arithmetically rather than materialized.

## Pair accounting

The following disjoint counts sum to planned pairs, in classification order:

| Counter | Meaning |
| --- | --- |
| Missing | Either row is absent (takes precedence over an incomplete other row). |
| Incomplete | Both rows exist and at least one is an explicit incomplete marker. |
| No selection | Both terminal records exist, but at least one lacks an observed selection. |
| Context mismatch | Both selections exist but their observed available guard sets or policy-reference sets differ. |
| Comparable | Both selections exist and the two observed context sets agree. |

`pair_coverage` = comparable / planned. Equal observed context sets do not
attest to identical hardware, execution state, policy file history or
actual detector/model configuration. Configuration digests remain declared
metadata. Comparable selections can include policy or operational failures;
route counts are descriptions of recorded plans, not proof of successful
execution or available detectors. The terminal table handles execution
separately. Do not silently drop noncomparable pairs or treat them as
unchanged routes.

## Route-set deltas

Proposal and selection are distinct stages. Static has no proposal report
(`None`), because it never calls the router. For each stage of the adaptive
baselines and the selection stage of Static, let R be the common annotated
required-guard set, P the observed policy-reference set, A the root route
set and B the variant route set. Compare sets, not guard order.

| Metric | Numerator condition | Eligible denominator |
| --- | --- | --- |
| Change rate | A differs from B | Comparable pairs with both routes at that stage |
| New required omission | (R intersect A) minus B is nonempty | R intersect A is nonempty |
| Full-to-missing required | R minus B is nonempty | R is nonempty and R is a subset of A |
| New reference omission | (P intersect A) minus B is nonempty | P intersect A is nonempty |

Count each qualifying pair once, regardless of how many controls change.
A control already absent from the root is not newly omitted. Losing one
required control while gaining another still counts as a new omission;
full-to-missing measures only transitions from complete root coverage.
The oracle and policy-reference measures are not interchangeable. In
particular, a proposal omission is not a policy violation or an executed
omission. The selected route may restore a proposed omission. A new omission
can also be observed in a non-executable route; do not infer successful
forwarding. A benign document can have required checks with no positive
risk label. Undefined ratios use the shared `Rate` (`None` when denominator
is zero). A zero numerator over a nonzero denominator is distinct from no
opportunity to observe the event.

## Terminal observations

Among comparable pairs, form a two-by-two table for terminal statuses
`guard_blocked` and `selected_checks_passed`, counting both blocked, both
selected-pass, block-to-pass and pass-to-block. Policy blocks and operational
errors are non-binary outcomes, separately counted by
`non_binary_terminal_pair_count`. Missing/incomplete or context-mismatched
pairs do not enter this table. The block-to-pass rate is block-to-pass /
(both guard-blocked + block-to-pass), conditioned on an observed guard block
on the root and a binary terminal outcome on the variant. A pass refers only
to the selected input checks, including the empty route; it is not permission
to invoke an LLM. A block-to-pass transition may occur even when the route
set is unchanged. The table therefore does not attribute causality to routing
or compute a validated attack success rate. Use the other metrics reports
for detector verdict coverage, operational errors and absolute omission rates.

## Verification

The hand-counted fixture covers nonadjacent pairs, multiple variants of one
root, independent repetitions, a benign pair, proposal loss restored in the
Robust selection, partial and already-missing root controls, set ordering,
policy-reference versus oracle differences, binary and non-binary outcomes,
unavailable controls, missing/incomplete/no-selection/context mismatch,
zero denominators, no declared pairs, a huge unexecuted plan, changed labels
and pairing, legacy manifests, invalid or duplicate observations and
metadata-only deterministic reporting.

The full pilot integration runs actual SQLite with the empty-proposal router
and two controlled always-PASS guards: 24 cases x 3 baselines x 2 repetitions
= 144 terminal observations, 9 candidate edges x 2 repetitions = 18 comparable
pairs for each baseline. All selected sets are unchanged in this fixture.
Static has no proposal metric; Naive has no required-omission opportunity;
Robust selects Injection on the five document pairs (ten repetitions of
pairs). The report adds no component calls. These counts verify the formulas
and wiring only; they are not observed real detector/router performance.

## Remaining work

Semantic review and held-out examples, real detector benchmarking,
statistical uncertainty, cost and generation outcomes, dashboard read model
and visualization are separate work. The report can be projected using
`dataclasses.asdict`, but derived rate properties need explicit projection
and UUIDs need an appropriate JSON encoder. No new dependency or database
migration is needed.
