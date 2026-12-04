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
measurement; the resource sidecar is not yet a console view. Do not mix the
latencies from the two runs or attribute aggregate CPU/RSS to one strategy.

Keep the original databases closed and unchanged under ignored
`local-results/`. Do not expose the unauthenticated console beyond loopback.
If the required evidence is absent or invalid, stop and restore it from the
verified archive instead of creating mock results or repeating the benchmark.
