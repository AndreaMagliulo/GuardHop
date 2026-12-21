# Phase 7 - Bind the observatory to the reviewed cohort

The existing Design 02 console is a read-only viewer of a closed comparison
run. Phase 7 extends the viewer to the final, separately reviewed synthetic
cohort, without changing the historical experiment or the protected gateway.

## Source selection

The operator still configures `GUARDHOP_DASHBOARD_DB` and
`GUARDHOP_DASHBOARD_RUN_ID` before starting the local dashboard. The validated
manifest binding selects one of two repository-relative dataset files:

| Dataset ID | File under `data/phase6/` |
| --- | --- |
| `guardhop-routing-pilot-v1` | `routing_pilot_v1.json` |
| `guardhop-reviewed-extension-v1` | `routing_reviewed_extension_v1.json` |

Unbound runs, unknown identifiers, missing files and mismatched input or label
fingerprints remain unavailable. There is no fallback to another dataset and
no client-controlled file or run selection. Existing projection validation
checks the binding, ordered case identifiers and digests before rendering.
The dashboard retains its local-only, metadata-only, immutable SQLite read
boundary. No API contract, metric, guard, policy or dataset is changed.

## Open the final latency evidence

From the repository root in the existing Python environment, use the closed
OFF run from P127B (the monitor-free pass is authoritative for latency):

```sh
export GUARDHOP_DASHBOARD_RUN_ID=fe67734a-045a-4571-876c-6e6bffd0495c
export GUARDHOP_DASHBOARD_DB="local-results/measurements/phase6/$GUARDHOP_DASHBOARD_RUN_ID/audit.sqlite3"
python -m uvicorn guardhop.evaluation.dashboard_api:create_dashboard_app --factory --host 127.0.0.1 --port 8001
```

Open `http://127.0.0.1:8001/`, `/performance` and `/inspector`. The final
run has 43 distinct cases, six repetitions and 774 recorded slots. These
are historical observations; opening a page starts neither a guard nor an
LLM call. A selected-check pass is not proof of safe forwarding. The
separate ON run `87d0cb2b-4a98-4093-9696-e4786296b661` contains the resource
measurement; P130B presents that separate evidence as described below. Do not mix the
latencies from the two runs or attribute aggregate CPU/RSS to one strategy.

Keep the original databases closed and unchanged under ignored
`local-results/`. Do not expose the unauthenticated console beyond loopback.
If the required evidence is absent or invalid, stop and restore it from the
verified archive instead of creating mock results or repeating the benchmark.

## Performance reading guide and audited resource pair (P130B)

The Performance view exposes selected and attempted totals, policy omission
rates with denominators, and preflight p50/p95. Relative attempted workload
is computed only for complete, comparable runs with nonzero Static workload
and no recorded operational/guard errors or timeouts. It is not a CPU saving.
An early block may prevent a selected guard from being reached.

For this university demo, `evaluation/final_evidence.py` recognizes only the
exact audited P127B pair in the existing local directory convention:

- `local-results/measurements/phase6/<run UUID>/audit.sqlite3` for both passes;
- `local-results/measurements/phase6/87d0cb2b-4a98-4093-9696-e4786296b661/resources.json`.

Keep these files from `GuardHop_P127B_Final_Evidence.zip` (SHA-256
`f182c463d996b534882db2b2bf1b9fa3b562c987633c7025f4593bf2362f1d23`).
The normal bound projection is built first. The exact current database pin
and declared manifest identity determine its verified monitor label. The
companion database and ON sidecar must also match the audited byte pins before
resources are displayed. Unknown or invalid evidence leaves the generic
historical console usable; the monitor state or resource panel remains
unavailable rather than assuming zeros or another run's measurements.
No new environment variable, client-controlled path, JSON API field, dependency,
model call, benchmark, or write to historical evidence is introduced.

The resources panel covers the ON trials window only (parent and dedicated
Wolf worker, user + system CPU seconds and sampled aggregate peak RSS in MiB).
It shows complete samples and Wolf's share of aggregate CPU. It does not
sum startup windows, attribute resources per strategy, or infer energy/cost.
This intentionally narrow adapter to the audited evidence is not a general
resource-sidecar ingestion API, nor proof of tamper resistance against a
concurrent hostile local writer. Keep both database files closed and trusted.
For an unrelated run the normal historical metrics still work without an
asserted monitor mode. Use the OFF run above for primary latency comparisons.

## Guided historical demo (P130C)

Open `/demo` in the same local console. The scenario menu uses the first case
in dataset order for each available category, and repetition 1 (zero-based
index 0). The fixed menu order is benign, direct injection, indirect
injection, privacy, multiple risks; categories absent from the dataset are
not offered. There is no selection by verdict or latency. The final cohort
contains benign `extension-x01`, indirect injection `extension-x02`, privacy
`extension-x04`, and multiple risks `extension-x16` as those first cases.
A benign case can still require Injection when an external document is
present. Compare human annotations with the independent reference policy
rather than inferring required checks from the category name.

The five navigable stages explain the same historical slot across Static,
Naive and Robust: input metadata, router proposal, reference policy and final
selection, attempted order and recorded guard states, terminal preflight
outcome. They are explanatory views, not a reconstruction of event times.
An absent proposal, empty selection, missing or incomplete observation and
not-attempted guard are distinct. A block can stop later checks. A preflight
pass (even without omissions) is not proof of safe forwarding. The full
Inspector remains available for the exact case and repetition.

The demo uses the existing validated metadata-only projection, GET links,
server-rendered HTML and the Design 02 stylesheet. Raw prompt, external
document and annotation rationale are not rendered. Only allowlisted category
and canonical step indices 0 through 4 are accepted; unavailable categories
never silently fall back. The normal historical configuration, CSP, host
filtering and immutable SQLite boundary remain unchanged. The demo starts
no model, guard, benchmark or LLM and writes no historical files. Use the
verified OFF run above for primary latency evidence. If source evidence is
unavailable, no fabricated demo is presented. A live demo, if desired,
requires a separate contract and must not be mixed with historical replay.

## Native stage navigation and motion (P130D)

Scenario, stage and Previous/Next links retain the allowlisted GET query and
add a browser-only fragment pointing to the focusable stage navigation.
This keeps the selected stage and its context visible after a page load;
keyboard users can continue from the stage navigation rather than the top
of the document. The active stage has both a visible shape cue and
`aria-current="step"`. The stage is named by its heading. Browser titles
identify the view and, for the replay, the current stage. Unavailable
sources and invalid selections do not claim a stage.

A short 120 ms transform transition gives pointer press feedback only on
the replay controls. It is disabled for keyboard-visible focus, reduced
motion and touch-only pointers. The data, graphs and stage contents do
not animate or imply event timing. No JavaScript, dependency, CSP change,
API change or new inference is needed. The layout wraps on small screens;
at 360 CSS pixels or narrower the stages stack vertically. Comparison
tables may retain their own horizontal scroll region. This is a focused
usability improvement, not a claim of full WCAG conformance.
