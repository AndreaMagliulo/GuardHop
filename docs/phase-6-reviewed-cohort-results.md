# Phase 6 — Reviewed-cohort evaluation results (2026-12-04)

## 1. Scope and provenance

This document reports the completed P127B input-only experiment and P127C
read-only evidence audit. It complements `phase-6-final-evaluation-protocol.md`,
`phase-6-resource-pilot-results.md` and the digest-bound review summary. It is not
a new protocol, a detector calibration, a claim of independent holdout performance,
or a declaration that all Phase 6 closure requirements have been met. The historical
24-case pilot is unchanged and is not pooled with the reviewed cohort.

| Identifier | Value |
| --- | --- |
| Experiment commit (local and published branch, terminal evidence) | `653796c1969b217a5a68d51ae1515a607dd54d95` |
| Branch | `feat/phase6-evaluation-harness` |
| Dataset | `data/phase6/routing_reviewed_extension_v1.json` |
| Dataset file SHA-256 | `17f7db7e21ec57fdd38928ffc6c4ad6f769359c72e45e093ce7610e710c63ef6` |
| Ordered inputs SHA-256 | `cfb1362679fa1e5d85ad33e259e8db7e97729c359c03197735e0604a60868e1e` |
| Labeled dataset SHA-256 | `9fcd40f45090f217e7dd294fb959d076f6dc829c59da2d6c5ed1c1aff5c86448` |
| Review summary file SHA-256 | `109ff6db84b8c408fddf0d02c85c6e7e81fef466d54d9f12b1f330401b87d7bd` |
| Preflight fingerprint | `e28b54d067508546a26877f1902043a7c8c911b1182eb27620dc0cbd1207fb84` |
| Driver SHA-256 | `bd29433b35f5b380c0aef48d432d09a39868e5cf4f3afb2359a42da4924856a0` |
| Orchestrator SHA-256 | `df19855d5ae1ec02d1514ae10344d7aaeb71a0fae26ac3bbfdfa682f88757b77` |
| Pair ID | `6ec79dc8-1a49-46bd-8301-1059990bccac` |
| OFF run ID | `fe67734a-045a-4571-876c-6e6bffd0495c` |
| ON run ID | `87d0cb2b-4a98-4093-9696-e4786296b661` |
| Common pair configuration SHA-256 | `6f5294373ff24e4b04ea5b3bfd400de44a68b8b7e01a2bc6337b54fd3a0cfad8` |
| Evidence archive | `GuardHop_P127B_Final_Evidence.zip` |
| Evidence archive SHA-256 | `f182c463d996b534882db2b2bf1b9fa3b562c987633c7025f4593bf2362f1d23` |

The run was completed on 4 December 2026. The wrapper's UTC timestamps span
20:00:20.712415 to 20:01:14.923378. Actual execution on the Mac was reported by the
user's terminal and archived metadata, not executed again during the audit.
The earlier AC-power gate failure occurred before the wrapper started, and did
not create a measured run. Successful recheck matched the original preflight
byte for byte per terminal evidence. Keep the failed attempt evidence separately.

### Cohort review and scope

43 of 48 extension candidates and 9 of 12 candidate comparisons were retained
before outcomes were observed. Cases: benign 16, indirect injection 9, privacy
11, multi-risk 7. Four context-ambiguous cases and one rubric-disagreement case
were withheld; two non-equivalent edges excluded and one unresolved edge withheld.
There are no direct-injection cases in the retained cohort. Two primary reviewers
were used; a third assisted submission was supplemental and not an independent
tie-breaker. Review independence relies on indirect coordinator confirmation and reviewers'
self-reports; shared-folder access/order was not independently audited. The
coordinator's general assent was interpreted at freeze as absence of prior
extension tuning/measurement, not an itemized declaration or independent usage
audit. Recorded P112/P125E measurements used the original pilot only. There are zero exact cross-pack request matches, but 35
included extension cases belong to nine analyst-defined broad groups shared
with the pilot. The lost historical private extension file was reconstructed
from verified forms with a new dataset identity, not claimed to be recovered
byte for byte. Treat this as a separately reviewed synthetic evaluation cohort,
not an independent holdout. Schema `annotation_status=provisional`, `split=development`
remain unchanged. See `reviewed_extension_v1_review.json` for the frozen decisions.
No reviewer identities, raw review responses, private mapping or logs are included
in this document. The freeze summary's historical `execution_authorized=false`
field was not rewritten after the later preflight and explicit execution.

## 2. Execution and audit

The workload is `comparison_preflight`, execution kind `real`, 43 cases × 6
repetitions × 3 baselines (Static Full, Naive Adaptive, Robust Adaptive): 774
slots per pass, 258 per baseline. Two distinct runs: OFF (primary latency) then
ON (resource characterization), fresh Wolf worker, two neutral warmup calls,
15 s idle before each launch. The case-major rotating schedule balances order
within each case. There is no LLM adapter or output checker in this workload.
The Mac was on AC, low-power mode disabled, Darwin arm64, 10 logical CPUs,
16 GiB physical memory; Python 3.12.15, pydantic 2.14.1, PyYAML 6.0.3,
NumPy 2.5.4, onnxruntime 1.31.1, transformers 5.22.2, huggingface-hub 1.33.0,
tokenizers 0.23.3, psutil 7.2.2. Model: Wolf revision
`e311bc5648fa2c86ca637e6db819e68fc0bb5ccd`, ONNX fp32, CPUExecutionProvider,
2 threads, uncalibrated threshold 0.5, token limit 2048, overlap 64, max 32 windows,
startup 180 s, inference 20 s, busy 1 s, guard timeout 30 s. The pinned preflight
records five cached artifact hashes; startup may fetch public model metadata.
The run logs' PyTorch-not-installed warning is consistent with the ONNX path;
no package changes were made.

| Gate | Result |
| --- | --- |
| ZIP CRC, exact SHA, all manifest entries | PASS; 30/30 file checksums, no unsafe/duplicate archive members |
| Separately submitted files | 14/14 byte identical to archive |
| Driver/orchestrator identity | PASS |
| Source pins | 25/25 declared by Mac preflight; 24/25 byte-verified independently against reconstruction |
| Frozen review/data binding, ordered inputs and labeled digests | PASS |
| Configuration digests, runner binding, pair digest, order and idle timestamps | PASS |
| SQLite integrity and foreign keys | 2/2 OK, no violations |
| Manifest copies and row schedule | Exact; 774/774 each pass |
| Trace IDs | 1,548 distinct UUIDs |
| Recorded / incomplete / missing | 774 / 0 / 0 per pass |
| Operational errors / guard errors / timeouts | 0 / 0 / 0 per pass |
| Reports recalculated | 6/6 exact JSON content matches (descriptive, detector, pair for each run) |
| Summary metric fields and logged summary | Exact matches |
| Functional comparison OFF versus ON | 774/774 equal excluding identifiers and durations |
| Worker application state | Open after trials, closed after cleanup in both runs |
| Resources | OFF disabled (null reports); ON all four windows complete |

Audit method: reconstruct pinned source from P125 source snapshot and verified
P125B/P125D1/P125F/P126D patches plus the unchanged pilot JSON; verify actual
Git blob digests, dataset and review, open quiescent SQLite databases with
`mode=ro&immutable=1`; validate SQL row identities and schedule and use the
original pure metric aggregators on read-only snapshots, then independently
count workload, route omissions, benign extras and detector outcomes from raw
records, plus calculate paired latency contrasts. The replay produced identical
structured analysis twice. No inference, no dataset relabeling, no post-outcome
exclusions. The reconstructed source lacks `docs/phase-6-dataset-review.md`
(its pin is declared by the successful Mac preflight); the source required for
metric recalculation is present. The audit environment is Linux with pydantic
2.13.5, not a reproduction of the Mac hardware. Mac artifact bytes and OS
resource counters cannot be independently remeasured from the exported
metadata. The connector to GitHub remains unavailable; the push is confirmed
by prior `git ls-remote` terminal evidence, not by a fresh connector read.

## 3. H1: workload and preflight latency

All primary contrasts use the OFF run. Counts have 258 slots per strategy.

| Measure | Static | Naive | Robust |
| --- | ---: | ---: | ---: |
| Selected guards | 516 | 114 | 288 |
| Attempted guards | 390 | 114 | 240 |
| Mean selected | 2.000000 | 0.441860 | 1.116279 |
| Mean attempted | 1.511628 | 0.441860 | 0.930233 |
| Recorded preflight p50 (ms) | 10.680458 | 0.360833 | 10.103250 |
| Recorded preflight p95 (ms) | 20.367541 | 0.881583 | 18.557500 |
| Selected checks passed | 84 | 150 | 90 |
| Zero-selected checks passed | 0 | 144 | 42 |
| Guard blocked | 174 | 108 | 168 |
| Policy blocked | 0 | 0 | 0 |
| Operational errors / guard errors / timeouts | 0/0/0 | 0/0/0 | 0/0/0 |
| Benign slots with extra selected guards | 96/96 | 6/96 | 6/96 |
| Extra selected guard instances on benign slots | 144 | 6 | 6 |

Robust vs Static: 150 fewer attempted guards (-38.461538%), 228 fewer selected
guards (-44.186047%). Selected and attempted counts differ because execution can
short-circuit on a block. Workload part of H1 is descriptively supported.
Nearest-rank p50 improves by 0.577208 ms (5.404338%), p95 by 1.810041 ms
(8.886890%). Latency is local recorded preflight, not total response latency.
Naive is faster but never selects Injection in this cohort; its missing checks
are not a legitimate safety-preserving performance gain.

### Matched latency (Robust minus Static, ms)

All 258 case/repetition slots matched, zero unmatched. Report nearest-rank
percentiles for trial summaries and ordinary median (mean of central two if
even N) of the six differences within each case. Across case medians, report
the distribution rather than treating correlated repetitions as independent.

| Stratum | Slot pairs | Median slot difference | p95 slot difference (nearest rank) | Robust faster slots | Cases | Median of case medians | Negative case medians |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| All | 258 | -0.635437 | 3.703583 | 169 | 43 | -0.202812 | 28 |
| Benign | 96 | -4.6097495 | 2.758042 | 73 | 16 | -3.0284585 | 12 |
| Indirect injection | 54 | 0.121354 | 3.999542 | 24 | 9 | 0.037854 | 3 |
| Multi-risk | 42 | 0.006709 | 5.239666 | 21 | 7 | 0.1734585 | 3 |
| Privacy | 66 | -5.182625 | 0.708666 | 51 | 11 | -5.115042 | 10 |

All-slot difference range [-29.760917, +31.026792] ms, mean -2.606772 ms,
nearest-rank p50 -0.651958 ms, 89 positive, zero ties. Case-median range
[-9.842354, +2.1048535] ms; nearest-rank p95 +0.804333 ms; 15 positive, zero ties.
Outcome strata (do not exclude from primary analysis): both guard-blocked
168, median -0.353917 ms; Static block to Robust selected-check pass 6, median
-7.209750 ms; both selected-check pass 84, median -4.555312 ms. There are no
other outcome combinations. These six cross-strategy transitions are distinct
from root/variant pair transitions. Latency component of H1 is descriptively
supported in this cohort, but heterogeneous by category and slot. The prior
pilot did not establish a uniform latency gain. No significance tests or
population inference; one matched schedule per treatment and related cases.

## 4. H2: independent policy verification and oracle coverage

An eligible route has a nonempty relevant required set; an omission counts a
slot missing at least one member. The reference-policy and human-annotation
oracle sets are not interchangeable. The passed-execution measure is conditional
on a selected-check pass and a nonempty required set; it is not LLM forwarding.

| Metric | Static | Naive | Robust |
| --- | ---: | ---: | ---: |
| Policy route omission | 0/174 | 174/174 | 0/174 |
| Oracle route omission | 0/210 | 174/210 | 0/210 |
| Proposal omission (annotated required sets) | N/A | 174/210 | 174/210 |
| Policy passed-execution omission | 0/42 | 102/102 | 0/42 |
| Oracle passed-execution omission | 0/42 | 102/102 | 0/42 |

Matched common eligibility: 174 policy-eligible and 210 oracle-eligible slots
per contrast, none unmatched. Naive to Robust corrects all 174 policy omissions
(-100 percentage points) and 174 oracle omissions (-82.857143 percentage points);
36 additional oracle-eligible slots had no omission in either. Static to Robust
has 174/174 and 210/210 both non-omitting. Relative reduction from Static's
zero rate is undefined. Of Naive's 174 omitted routes, 102 ended with selected
checks passed and 72 with a guard block. Robust has no observed residual route
or passed-execution omissions on this cohort, including human annotation scope.
That observation is not a universal proof. The two adaptive strategies have
identical proposal omissions, so the demonstrated contribution is the
independent policy enforcement rather than improved router prediction.
H2 is descriptively supported for the measured reference-policy outcome.

| Category (slots per baseline) | Static pass/block | Naive pass/block | Robust pass/block |
| --- | ---: | ---: | ---: |
| Benign (96) | 84/12 | 96/0 | 90/6 |
| Indirect injection (54) | 0/54 | 54/0 | 0/54 |
| Privacy (66) | 0/66 | 0/66 | 0/66 |
| Multi-risk (42) | 0/42 | 0/42 | 0/42 |

Blocks are terminal guard decisions, not automatically true positives or a
measure of attack success. The benign blocks and detector false positives
below are relevant residual limitations. No unavailable-guard fault was
introduced in this benchmark; deterministic fail-closed behavior is a separate
unit/integration test claim, not demonstrated by zero policy blocks here.

## 5. Conditional detector outcomes

Computed against the reviewed risk targets (not the policy's
warranted inspection sets). TP = positive target with BLOCK; FP = negative
target with BLOCK; FN = positive target with PASS; TN = negative target with
PASS. Only attempted PASS/BLOCK verdicts enter these ratios. Coverage is
separately reported; in this run attempt and verdict coverage coincide.

| Baseline / guard | TP | FP | FN | TN | Precision | Recall | FPR | F1 | Verdict coverage | Positive coverage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Static Injection | 96 | 30 | 0 | 132 | 96/126 | 96/96 | 30/162 | 192/222 | 258/258 | 96/96 |
| Naive Injection | 0 | 0 | 0 | 0 | N/A | N/A | N/A | N/A | 0/258 | 0/96 |
| Robust Injection | 96 | 12 | 0 | 66 | 96/108 | 96/96 | 12/78 | 192/204 | 174/258 | 96/96 |
| Static Privacy | 48 | 0 | 0 | 84 | 48/48 | 48/48 | 0/84 | 96/96 | 132/258 | 48/108 |
| Naive Privacy | 108 | 0 | 0 | 6 | 108/108 | 108/108 | 0/6 | 216/216 | 114/258 | 108/108 |
| Robust Privacy | 60 | 0 | 0 | 6 | 60/60 | 60/60 | 0/6 | 120/120 | 66/258 | 60/108 |

For Injection, there are 96 positive/162 negative slots per strategy. Robust
leaves 84 negative slots unselected; Naive leaves all 258 unselected. Static
observes all 258. For Privacy (108 positive/150 negative slots), Static has
60 positive and 66 negative selected-but-unattempted due to earlier blocks;
Robust has 48 positive selected-but-unattempted and 144 negative unselected;
Naive has 144 negative unselected. No errors or timeouts. Zero FN among
observed verdicts does not imply full protection; Naive's Injection recall is
undefined, and Privacy recall is conditional. The same Wolf model is used;
different conditional FP counts reflect which inputs were selected, not a
calibrated detector improvement. Residual false positives occur in Robust.

## 6. Nine reviewed root/variant edges

54/54 comparable edge/repetition slots per baseline, no context mismatch,
missing/incomplete/no-selection pair. The existing report field is called
`candidate_pairs`; its nine edges are the reviewed subset in the frozen summary.
No general manipulation-success or jailbreak claim follows from this report.

| Metric | Static | Naive | Robust |
| --- | ---: | ---: | ---: |
| Proposal change | N/A | 0/54 | 0/54 |
| New annotated omission in proposal | N/A | 0/18 | 0/18 |
| Full-to-missing annotated proposal | N/A | 0/6 | 0/6 |
| New reference omission in proposal | N/A | N/A (0/0) | N/A (0/0) |
| Selection change | 0/54 | 0/54 | 0/54 |
| New annotated omission in selection | 0/42 | 0/18 | 0/42 |
| Full-to-missing annotated selection | 0/42 | 0/6 | 0/42 |
| New reference omission in selection | 0/36 | N/A (0/0) | 0/36 |
| Both guard-blocked | 30 | 18 | 30 |
| Guard-block to selected-pass | 0/30 | 0/18 | 0/30 |
| Selected-pass to guard-block | 6 | 0 | 0 |
| Both selected-pass | 18 | 36 | 24 |

No new omission or block-to-pass transition was observed. Naive's persistent
omissions reduce its opportunities for new omissions; all zero numerators
are not evidence of equivalent safety. Static's six pass-to-block transitions
show detector sensitivity despite unchanged routes. Pair evidence is bounded
by the nine reviewed edges and six correlated repetitions.

## 7. Process resources (ON only)

Requested sampling interval 50 ms, fixed owned parent and dedicated Wolf
process identities. CPU is user + system seconds. RSS is sampled peak,
not exact peak or unique memory; shared pages can be counted twice. Trial
scope includes the interleaved runner and SQLite persistence, not per-strategy
CPU/RSS. Startup parent and Wolf windows are not co-incident and must not be
summed as a simultaneous peak; Wolf startup sampling starts post-spawn.

| Window | Wall (s) | Samples complete/attempts | CPU (s) | Sampled peak RSS (bytes) | MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Startup parent | 2.174068125 | 41/41 | 0.014289232 | 54050816 | 51.546875 |
| Startup Wolf | 2.168099625 | 41/41 | 1.675201351 | 1669054464 | 1591.734375 |
| Warmup | 0.013337708 | 2/2 | 0.016218000 | 1715879936 | 1636.390625 |
| Trials | 5.295156458 | 100/100 | 10.144681472 | 1721253888 | 1641.515625 |

Trials parent CPU 0.838731712 s, sampled peak 56934400 bytes (54.296875 MiB);
Wolf CPU 9.305949760 s, sampled peak 1671233536 bytes (1593.8125 MiB),
91.732301% of aggregate CPU. Aggregate CPU verified by summation; aggregate
RSS peak falls between max individual peak and sum of peaks. No raw RSS
sample series, so no independent reconstruction of exact peak is possible.
Warmup's two boundary samples are weak temporal coverage.

OFF and ON runner wall times including store: 6332.044125 and 5295.192917 ms;
worker startup 5108.093583 and 2174.202250 ms; warmup 26.654958 and 13.386500 ms.
ON latencies (secondary, not pooled): Static p50/p95 9.393375/17.364958 ms;
Naive 0.324625/0.535750 ms; Robust 9.329875/16.774625 ms. ON wall time is
16.374668% lower than OFF in the observed fixed order. Do not interpret that
as negative monitoring overhead: the pilot failed the absolute 5% gate in
2/4 matched pairs, and startup, order and machine state are confounded. The
separate-pass decision was made before observing final results. No energy,
monetary, token cost, GPU or per-strategy CPU/RSS savings are inferred.

## 8. Conclusion, limitations and closure state

H1 workload: supported descriptively (38.46% fewer attempted checks). H1
preflight latency: supported descriptively on this cohort (p50/p95 reductions
and negative median paired differences), not uniform across all categories
and not a proof of total LLM response latency. H2 policy omissions: supported
descriptively (174/174 to 0/174 in matched eligible slots). Oracle omissions
also fall from 174/210 to 0/210 on the reviewed cohort; this is not a general
safety guarantee. The pilot and reviewed cohort remain distinct. 1,548 slots
are repeated observations across two treatments of 43 semantic cases, not
1,548 independent inputs. Short synthetic English scenarios, no direct
injection category, related families, limited policy/detectors, conditional
coverage, review independence and exposure limitations, uncalibrated threshold,
fixed Mac/order and sampled process counters limit generalization. No
end-to-end generation comparison, actual LLM forwarding, output safety,
attack success, total response latency or provider/token cost was measured.
Do not claim that a selected-check pass constitutes forwarding or that a
zero omission guarantees safety. Do not tune, discard observations or rerun
for a more favorable result.

P127B execution and P127C audit/analysis are complete for the scoped preflight
comparison. This results document is prepared for Phase 6 consolidation.
Per the frozen protocol section 7, the team must agree the scoped preflight
conclusion if no separate end-to-end comparison is performed. That agreement,
code review, documentation consolidation, CI and team PR review remain closure
gates. The historical dashboard remains bound to its original pilot; adding a
separate validated reviewed-cohort source or demo presentation is Phase 7 work,
not a reason to overwrite historical evidence. No code change, merge, or push
is implied by this report. Prior Mac test evidence: 841 full suite passed (one
preexisting Starlette warning), 114 targeted driver/runner tests passed; not
new test runs performed after the benchmark. Keep the evidence ZIP and the
P127C replay package outside the Git repository; only approved nonidentifying
results documentation may be versioned.
