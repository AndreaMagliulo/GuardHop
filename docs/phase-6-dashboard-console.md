# Phase 6 - Historical security observability console

## Architecture

The local dashboard is served by the same separate FastAPI factory as the
historical JSON API, not the protected LLM gateway. Design study 02 replaces
the initial JavaScript-driven P121 shell with three server-rendered views:

| GET path | Presentation parameters |
| --- | --- |
| `/` | `detector=injection` (default) or `privacy` |
| `/performance` | None |
| `/inspector` | `case` and `repetition`, zero-based indices (default 0) |
| `/console/styles.css` | Fixed packaged stylesheet |

`console_view.py` renders the existing immutable overview, catalog and
comparison JSON projections into the packaged HTML shell. It owns formatting,
view composition and SVG presentation, not security decisions, data access,
metric definitions or experiment execution. `index.html` holds shared semantic
navigation and document structure; `styles.css` centralizes design tokens,
components and responsive rules. Dynamic strings use HTML escaping and
allowlisted enum labels; numeric chart coordinates use validated numeric data.
There are no scripts, inline event handlers, inline CSS, frontend builds,
CDNs, remote fonts or new runtime dependencies. The previous `app.js` asset is
removed. No generic static mount exists. No filesystem paths or arbitrary
source selectors are accepted from the browser.

All views use the original server-selected immutable historical projections.
The three JSON API routes retain their original contracts, query rejection,
status codes and metadata-only outputs. No change to SQLite schema, dataset,
Metrics Engine, Safety Floor or protected gateway.

HTML view queries are bounded (256 bytes), accept only the documented keys
once each, and require canonical ASCII indices of at most five digits. Invalid
view selections return 400, an out-of-plan comparison returns 404, and a
presentation error returns a generic 503. The exact `utm_source=chatgpt.com`
parameter is ignored on HTML views for links opened from ChatGPT; no other
tracking value is accepted. Missing or invalid source configuration produces
an explicit no-evidence page (200), never fabricated data. The JSON endpoints
continue to return 404/503 as appropriate. CSS and HTML use the existing
no-store/nosniff headers, no-referrer, same-origin CORP and a restrictive CSP:
script/connect none, same-origin styles and form navigation, no frames or base.
The app remains unauthenticated, operator-local and loopback-only; do not
expose it through a public proxy, tunnel or deployment.

## Design and interpretation

Design study 02 (accepted for trial by the user) uses a neutral light workspace
and Avenir Next if installed, with system fallback. Titles 28 px, sections 17
px, body 14 px, compact labels and tabular numeric metrics. Colors are reserved
for semantic states and series; the header is compact, navigation is explicit,
and secondary evidence details are native disclosures. The decision matrix is
not a time axis and does not invent an execution sequence. It preserves all
guard states, including not selected, unavailable, selected not attempted,
missing and incomplete. Recorded attempted order is in the details. A passed
preflight with missing annotated or policy controls is amber and explicitly
qualified; a zero-selected route is not presented as safe. Content guard state
remains available in the details even when the guard is unavailable throughout
the selected comparison. Policy obligations and provisional annotation
requirements remain distinct. No animation claims live execution.

- Overview: completeness, case/repetition/pair counts, scatter of measured
  median latency versus annotated selection omission, exact rate counts,
  selected and attempted workload, positive detector coverage, detector
  filter, conditional confusion matrix/precision/recall/FPR, outcomes and
  distinct annotation/policy rates. Positive trials without a binary verdict
  are neither false negatives nor detections; the breakdown remains available.
- Performance: separate workload means with their different eligible sample
  counts, measured p50/p95, missing/incomplete and operational errors, and
  candidate pair coverage, selection omissions and block-to-pass. No throughput,
  monetary cost or unmeasured inference latency.
- Inspector: native GET form for case/repetition, aligned strategy lanes,
  recorded guard states and per-observation preflight duration, disclosures for
  selected/attempted order, reason codes and omissions. No input, output, trace
  ID, raw diagnostics or arbitrary paths.

The snapshot and provisional labels are explicitly marked on each populated
view. Real/offline provenance is declared metadata, not cryptographic proof.
Repetitions are not independent cases; candidate equivalence is provisional.
Passing checks is not attack success or authorization to invoke an LLM.

## Local run

From the repository root, activate the project's Python environment. Set the
same server-side source environment as the historical Dashboard API:

```sh
export GUARDHOP_DASHBOARD_DB='local-results/measurements/phase6/<run-id>/audit.sqlite3'
export GUARDHOP_DASHBOARD_RUN_ID='<run-id>'
env -u GUARDHOP_PROVIDER -u GEMINI_API_KEY python -m uvicorn \
  guardhop.evaluation.dashboard_api:create_dashboard_app --factory \
  --host 127.0.0.1 --port 8001 --no-access-log
```

Open `http://127.0.0.1:8001/`. Choose the navigation links, change the detector
and submit Apply, choose a case/repetition and submit Inspect. Native HTML
controls work even when JavaScript is disabled. Stop the foreground server
with Ctrl-C. Restart when selecting another closed historical source. No model
or provider is required. The source database should remain closed and unchanged.

## Validation

The HTTP suite covers source states, fixed assets, restrictive security headers,
query bounds, navigation, native form controls, detector filtering, guard states,
missing/incomplete observations, independent workload denominators and evidence
immutability. Retain the existing API/read-model/Inspector/Audit Store tests.
A browser visual/keyboard/zoom check remains necessary; no accessibility
conformance or visual approval is implied by successful HTTP tests.
