# Phase 6 - Resource pilot results (P125E, 2026-12-03)

**Status: development resource validation complete; final evaluation not authorized.**

This record closes the resource measurement development pilot specified in
[section 5 of the final evaluation protocol](phase-6-final-evaluation-protocol.md#5-resource-measurement-before-the-final-run).
The [monitor contract](phase-6-resource-monitor.md) and
[comparative runner](phase-6-comparative-runner.md) remain unchanged. The P125D2
external driver and its evidence are preserved separately; this record is not a
new executable benchmark and does not change the gateway, policy, detector,
SQLite schema or dependency configuration.

## Design and provenance

- Measured source commit: `2d9f87b8d8917b5a8ae84b0cf4444aad242b3005`, branch
  `feat/phase6-evaluation-harness`. This is the historical measured commit,
  not the commit that introduces this record.
- Driver SHA-256: `f69d937013bec930f79bde56e43d3c8bf10d3076afbd00fc735d61c15c125eb6`.
- Original development dataset: `guardhop-routing-pilot-v1`, 24 cases, nine
  candidate pairs, provisional annotations; no extension/final cases used.
  Input SHA-256 `a3c2b0dda19a9d5ac967b20c7098deb0998524ee0140097495b4248897c8deae`;
  labeled SHA-256 `1a69f7990d4b489d880fd33d85e91da30c2015984bbc149d2124328aa9ebfa2d`.
- Each run uses six repetitions, three baselines and case-major rotating
  order: 432 planned preflights. Four pairs, eight runs, 3,456 slots; the
  semantic case count remains 24. OFF/ON, ON/OFF, OFF/ON, ON/OFF were fixed
  before running the comparisons. Wrappers wait 15 s before each run.
- Local input-only `comparison_preflight`, HeuristicSecurityRouter,
  PatternPrivacyGuard and Wolf ONNX fp32, CPUExecutionProvider, two threads,
  revision `e311bc5648fa2c86ca637e6db819e68fc0bb5ccd`, threshold 0.5
  (uncalibrated), token limit 2048, overlap 64, at most 32 windows. Startup
  180 s, inference 20 s, busy 1 s, guard timeout 30 s; two neutral warmup calls.
- Declared runtime: Darwin arm64, ten logical CPUs, Python 3.12.15,
  psutil 7.2.2, onnxruntime 1.31.1, transformers 5.22.2. Full package versions,
  22 source blobs, five cached artifact hashes and policy digest are in each
  `configuration.json`. The model revision may be verified with Hugging Face;
  cache-only/network isolation was not established. No generative adapter invoked.
- Resource sidecar `guardhop.resource-sidecar.v1` binds each run UUID and runtime
  configuration digest. Sample interval nominally 50 ms; OFF reports disabled,
  not zero. Parent and dedicated Wolf worker only, not process trees or GPU.

### Evidence inventory

The ZIPs remain local evidence, not tracked raw data. Each contains two run
UUID directories with `driver.py`, `plan.json`, `configuration.json`,
`audit.sqlite3`, `manifest.json`, `metrics.json`, `resources.json`, `summary.json`.
The original per-run logs are preserved separately. Archive names and checksums:

| Pair | Archive | SHA-256 |
| --- | --- | --- |
| 1 | `GuardHop_P125E_Pair1_Evidence.zip` | `38f7161b18a58e81bce0bee95789109a519b394f7c61bd8f2acc8a40d5c9a6db` |
| 2 | `GuardHop_P125E_Pair2_Evidence.zip` | `ca94b4ff97e8752527b99ed68ca5fcf0d7ba408c672fc5ad2b58b715068e29eb` |
| 3 | `GuardHop_P125E_Pair3_Evidence.zip` | `19c3cc9504c5a74d9ea9fcf72fcc1462202be4fc39ed2cf45db2344daa127433` |
| 4 | `GuardHop_P125E_Pair4_Evidence.zip` | `df5968a2d0b310d0d988d388e19bd15a5562b4787d90717fd92d3c825c441d23` |

| Pair | Pair UUID | Position 1 (mode / run UUID) | Position 2 (mode / run UUID) |
| --- | --- | --- | --- |
| 1 | `92f659f4-5087-444d-bd14-b237b680ff6e` | OFF / `7071ba9e-8df7-45ec-818c-df7f74bd170f` | ON / `84e564c0-89fe-450a-974a-deea22088e1a` |
| 2 | `5a8ed24e-7387-4528-963f-7dd205cf8ce6` | ON / `1f018d59-83bd-4bed-8e89-5e751ad81f34` | OFF / `a7b09c99-f5ae-4a98-842b-7ac440a62eac` |
| 3 | `bc4810d0-1ae3-43dc-84ad-94bbc0b3aea5` | OFF / `64df0117-f789-4964-b570-548be6cdb9df` | ON / `50e9955c-9e09-4f14-b9a5-36c94e0527dc` |
| 4 | `5d7b2bd4-0236-420e-85a6-78615d53ba4d` | ON / `0aaad16b-6fc9-4c99-8fb3-97f13aa99432` | OFF / `a91b5961-9d90-4d51-a644-d8c1d6df1705` |

The first pair-4 command failed before executing Bash because the wrapper was
not present. The next attempt (`383e764d-ec0b-4506-a378-9cc058675b13`) passed
prechecks, then was interrupted before the first `Running position` message.
The wrapper prints the pair ID/directory, sleeps 15 s, then starts the first
run. The maintainer subsequently listed the attempt's log directory: `total 0`,
only `.` and `..`. This is consistent with interruption during preliminary
wait; no measured slots or artifacts from that attempt are included. Keep the
empty directory and attempt record. The cache precheck may have affected
machine state, an unquantified limitation. The completed pair 4 has its own
UUID and remains included; no completed pair was discarded or rerun.

## Independent evidence audit

The read-only archive audit was repeated on 2026-12-03. All four ZIP hashes
and CRC checks passed; no unexpected paths, duplicates or symlinks. All eight
SQLite databases passed integrity and foreign-key checks. Stored manifests,
run UUIDs, configuration/runner/pair digests, driver bytes and schedule were
consistent. The declared configurations matched after normalizing only
pair ID, position and resource treatment. All 3,456 trace UUIDs were distinct;
all 432 corresponding slots matched across all eight runs in decision, reason,
route, attempted guards and guard verdicts (excluding trace IDs and durations).
Recorded, selected/attempted, status/reason/verdict counts, policy omissions
and nearest-rank p50/p95 were recalculated from SQLite. No missing/incomplete
slots, operational errors, guard errors, timeouts or adapter invocations were
observed. The four ON runs have all 16 expected windows complete with no
reported sample errors; the four OFF runs have all windows disabled/null.

The audit verifies recorded metadata and consistency, not independent
attestation of the Mac runtime or cached model bytes. Raw resource samples
and original labels are not in the ZIPs: CPU/RSS counter deltas and peaks
cannot be reconstructed from raw samples, and label-dependent metrics can
only be checked for report consistency here. Earlier audits compared the
corresponding logs to their summaries. The final audit compared pair-4 logs.
The previous local test results were 841 tracked tests passed (one existing
warning) and 16 external driver tests passed; the audit does not rerun inference.

## Paired timing comparison

Wall time includes the runner and SQLite store, but excludes startup and warmup.
The exploratory criterion fixed before measurement was absolute variation <=5%
for **every** pair. Delta = 100 * (ON - OFF) / OFF.

| Pair | Order | OFF ms | ON ms | Delta % | Within 5% |
| --- | --- | ---: | ---: | ---: | --- |
| 1 | OFF / ON | 3615.332125 | 2462.377958 | -31.890685 | No |
| 2 | ON / OFF | 2784.026959 | 2558.668958 | -8.094677 | No |
| 3 | OFF / ON | 2482.775042 | 2577.549875 | +3.817294 | Yes |
| 4 | ON / OFF | 2365.038166 | 2420.307042 | +2.336913 | Yes |

Only two of four pairs satisfy the criterion. Median paired variation
-2.878882% (range -31.890685% to +3.817294%). This is a descriptive pilot,
not a causal estimate of monitor overhead or a significance test. All completed
pairs are retained. The final latency pass must use monitor OFF; the final
resource pass must use monitor ON, with distinct UUIDs and the same frozen
cohort, settings and case schedule except for resource treatment. Do not pool
latencies across the two treatments. Comparable declared configurations do
not establish identical thermal, power, background load or memory conditions.

## Measured process resources (ON)

CPU is the user + system counter delta across all threads. The aggregate RSS
is the maximum sum of role RSS across complete sampling rounds. MiB = bytes /
2^20. Startup parent and Wolf have different boundaries; Wolf observation
starts post-spawn, and neither their CPU nor peak RSS should be added as a
joint startup measurement. Warmup and trials have joint scope.

| Pair | Window | CPU s | Sampled peak RSS bytes | MiB | Complete / attempted | Elapsed s |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | startup_parent | 0.013097792 | 45350912 | 43.250000 | 42/42 | 2.181121 |
| 1 | startup_wolf | 1.590111062 | 1610956800 | 1536.328125 | 41/41 | 2.177245 |
| 1 | warmup | 0.019356504 | 1641168896 | 1565.140625 | 2/2 | 0.010049 |
| 1 | trials | 4.889693696 | 1642348544 | 1566.265625 | 47/47 | 2.462344 |
| 2 | startup_parent | 0.013728376 | 45432832 | 43.328125 | 48/48 | 2.524821 |
| 2 | startup_wolf | 1.717055150 | 1173864448 | 1119.484375 | 48/48 | 2.520507 |
| 2 | warmup | 0.022354184 | 724254720 | 690.703125 | 2/2 | 0.020893 |
| 2 | trials | 4.981139376 | 701939712 | 669.421875 | 49/49 | 2.558631 |
| 3 | startup_parent | 0.012391960 | 45252608 | 43.156250 | 38/38 | 1.994749 |
| 3 | startup_wolf | 1.617263612 | 1327857664 | 1266.343750 | 38/38 | 1.991248 |
| 3 | warmup | 0.023395704 | 1282441216 | 1223.031250 | 2/2 | 0.011983 |
| 3 | trials | 5.088483864 | 1284947968 | 1225.421875 | 49/49 | 2.577516 |
| 4 | startup_parent | 0.065046280 | 45629440 | 43.515625 | 101/101 | 5.370469 |
| 4 | startup_wolf | 1.711207071 | 1255620608 | 1197.453125 | 101/101 | 5.365543 |
| 4 | warmup | 0.022790688 | 1279393792 | 1220.125000 | 2/2 | 0.018552 |
| 4 | trials | 4.787693776 | 1284325376 | 1224.828125 | 46/46 | 2.420271 |

| Pair | Trials parent CPU s | Trials Wolf CPU s | Wolf share % |
| --- | ---: | ---: | ---: |
| 1 | 0.370793952 | 4.518899744 | 92.416827 |
| 2 | 0.386063088 | 4.595076288 | 92.249502 |
| 3 | 0.388592760 | 4.699891104 | 92.363290 |
| 4 | 0.382987600 | 4.404706176 | 92.000583 |

Trials CPU min/median/max: 4.787694 / 4.935417 / 5.088484 s.
Trials RSS min/median/max: 669.421875 / 1225.125000 / 1566.265625 MiB.
Wolf CPU share min/median/max: 92.000583% / 92.306396% / 92.416827%.
Wolf accounts for approximately 92% of measured trial CPU. RSS varies markedly;
no cause is established. Two warmup boundary samples per ON run are inadequate
for a reliable high-water mark. RSS can double-count shared pages, and role
reads are sequential rather than simultaneous. CPU across threads may exceed
wall time; parent includes sampler costs. No per-strategy resource attribution
from the interleaved comparison, no energy, GPU, monetary or token cost estimate.

## Latency and functional outcomes

Nearest-rank preflight latency p50/p95, ms, per run:

| Pair | Mode | Static p50 / p95 | Naive p50 / p95 | Robust p50 / p95 |
| --- | --- | --- | --- | --- |
| 1 | OFF | 9.812750 / 20.362750 | 0.347792 / 5.541167 | 9.570958 / 19.851292 |
| 1 | ON | 9.021916 / 14.047667 | 0.276375 / 5.103333 | 8.899667 / 13.441416 |
| 2 | ON | 8.864792 / 13.603709 | 0.281667 / 5.376792 | 9.012583 / 15.415625 |
| 2 | OFF | 9.087125 / 16.280500 | 0.296709 / 5.378875 | 9.103542 / 16.350166 |
| 3 | OFF | 8.818334 / 13.712458 | 0.275792 / 5.162125 | 8.801792 / 15.032542 |
| 3 | ON | 8.741292 / 18.434250 | 0.276458 / 5.810459 | 8.694208 / 16.620500 |
| 4 | ON | 8.811166 / 12.935958 | 0.285167 / 5.303083 | 8.725333 / 13.832917 |
| 4 | OFF | 8.675750 / 10.797458 | 0.285667 / 5.273292 | 8.722333 / 10.873917 |

Median of per-run percentiles (not pooled trial percentiles):

| Mode | Static p50 / p95 | Naive p50 / p95 | Robust p50 / p95 |
| --- | --- | --- | --- |
| OFF | 8.9527295 / 14.9964790 | 0.2911880 / 5.3260835 | 8.9526670 / 15.6913540 |
| ON | 8.8379790 / 13.8256880 | 0.2790625 / 5.3399375 | 8.8125000 / 14.6242710 |

The following counts are **per run**, identical in all eight:

| Metric | Static | Naive | Robust |
| --- | ---: | ---: | ---: |
| Recorded | 144 | 144 | 144 |
| Selected-check pass | 42 | 66 | 48 |
| Guard block | 102 | 78 | 96 |
| Policy block | 0 | 0 | 0 |
| Attempted guards | 216 | 84 | 144 |
| Mean attempted | 1.5 | 0.583333 | 1.0 |
| Selected guards | 288 | 90 | 168 |
| Policy route omissions / eligible | 0/78 | 78/78 | 0/78 |
| Oracle route omissions / eligible (provisional labels) | 0/126 | 90/126 | 12/126 |
| Oracle passed-execution omissions / eligible (provisional labels) | 0/24 | 48/48 | 6/30 |

H1 workload is descriptively supported on the pilot (33.33% fewer attempted
guards, Robust vs Static); H1 latency is not established (Robust p95 exceeds
Static in three of four OFF runs). H2 policy omissions are descriptively
supported in this pilot (Robust vs Naive), not a universal safety guarantee.
Residual oracle omissions remain; selected-check pass is not actual forwarding
or a successful attack. No end-to-end LLM or output safety evaluation is
performed. Repetitions are correlated observations, not independent semantic
cases. Candidate pairs are not validated attacks. These results must remain
separate from the future reviewed evaluation cohort.

## Final evaluation gates

Before any final run, follow the original protocol: collect at least two
usable independent judgments per included item, reconcile case and edge
labels and disagreements, record exposure and keep development families
separate; version and validate the new labeled dataset and digest-bound
review summary, freeze cohort/order/parameters and concrete repetition plan,
prepare and test a new driver pinned to the frozen commit and dataset.
The P125D2 driver deliberately pins the development pilot and measured commit;
do not bypass its checks or edit the historical driver/evidence. Retain the
provisional schema value and record review status separately. Preserve the
original pilot, and keep final latency OFF and resource ON passes separate.
No claim of a final validated benchmark until those gates are met. Any
comparative generative evaluation requires separate scope and approval.
