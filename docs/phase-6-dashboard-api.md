# Phase 6 - Historical dashboard HTTP boundary

## Scope and ownership

The Phase 6 console is a separate, opt-in local FastAPI application. The
protected chat gateway and `/simulate` are unchanged. This first endpoint
serves a single server-configured, historical input-only comparison run; it
is not live telemetry, a generation service, an experiment launcher, or a
public baseline selector. No new dependencies are needed.

```
closed, trusted SQLite evidence + repository pilot v1
    -> SQLiteAuditStore(read_only=True).snapshot(run UUID)
    -> build_dashboard_read_model(snapshot, dataset)
    -> strict JSON serialization at app construction
    -> GET /api/v1/dashboard/overview
```

The existing store and metrics engine retain ownership of schema validation,
trial identity, dataset binding and metric definitions. The HTTP boundary
keeps only the versioned, explicitly allowlisted projection as serialized
bytes. It does not expose database rows, trace IDs, prompts, documents,
annotation rationales, file paths, model output or free-text errors. It never
runs guards, the router or the provider to produce the payload. Restarting
with a different closed run is an explicit operator action, not an HTTP
request. Restarting the app is also required to refresh the snapshot.

## Local operator configuration

Run from the repository root, with the project environment active. Use an
existing, closed database under the ignored `local-results/` directory, with
all writers stopped and no pending journal, WAL or SHM files. For the original
P112 exploratory run on the Mac (the operator must already possess these files):

```sh
export GUARDHOP_DASHBOARD_DB=local-results/measurements/phase6/edca7f96-0959-4242-a1f2-4d0b7772390e/audit.sqlite3
export GUARDHOP_DASHBOARD_RUN_ID=edca7f96-0959-4242-a1f2-4d0b7772390e
python -m uvicorn guardhop.evaluation.dashboard_api:create_dashboard_app \
  --factory --host 127.0.0.1 --port 8001 --no-access-log
```

From another local terminal:

```sh
curl --fail --silent --show-error \
  http://127.0.0.1:8001/api/v1/dashboard/overview
```

The dataset is fixed to `data/phase6/routing_pilot_v1.json` in this slice.
The run ID must be a canonical UUID. Both environment variables must be set
explicitly. Do not copy the command's run UUID into source defaults. The
historical source, data and working directory are trusted local operator
inputs; do not make a public file upload/import feature from this boundary.
There is no network inference, model initialization or database creation.
Stop the console with Ctrl-C when finished.

## HTTP contract

| Condition | Response |
| --- | --- |
| Configured, valid bound comparison snapshot | 200, Read Model schema v1 |
| Both settings absent | 404, `dashboard_disabled` |
| Incomplete configuration, missing/unsafe source, invalid UUID, binding or metadata | 503, `dashboard_source_unavailable` |
| Any query string on the overview endpoint | 400, `dashboard_query_not_supported` |
| Non-GET on the overview endpoint | 405 |
| Host outside localhost / 127.0.0.1 | 400 |

A valid partial or empty *recorded* run is a valid projection: missing and
incomplete counts remain explicit and undefined rates remain null. A failed
source load is not an empty valid run. Every response sets `Cache-Control:
no-store` and `X-Content-Type-Options: nosniff`. OpenAPI and documentation
routes are disabled. No cross-origin read permission is enabled. Run identity
and declared real/offline provenance, provisional annotations and historical
scope remain visible. A passed preflight is not authorization to call an LLM.
Completeness is not a security or system-health guarantee.

## Historical storage mode and limits

`SQLiteAuditStore(path, read_only=True)` does not initialize a database or
create directories. It retains existing path checks (below `local-results/`,
`.sqlite3`, no traversal, symlinks, non-regular or hard-linked files), and
requires an existing database no larger than 64 MiB with no sidecars. It
opens SQLite with `mode=ro&immutable=1`, `query_only=ON` and
`trusted_schema=OFF`, validates the existing application/schema markers and
reads the run with the existing parameterized snapshot implementation.
Expected count must be at most 10,000 planned trials before scanning the
observations. The reader rejects excess rows and existing identity/workload
mismatches. All write methods reject in historical mode. Default writer
behavior and schema version are unchanged.

Immutable mode avoids lock and sidecar creation; it is **only** appropriate
for closed, quiescent evidence. The absence of sidecars does not prove that
no process can open the database. The operator must stop writers before
loading it; this is not a live reader or a sandbox against local filesystem
races. Restart after selecting another run. Metadata validation and size
limits are not a full SQLite integrity audit, cryptographic attestation,
user authentication, or protection against a malicious local administrator.
The historical snapshot is loaded once, not re-read on every HTTP request.

## Security and deployment constraints

The explicit loopback bind and local Host allowlist are required for this
academic, single-user console. Host validation is not authentication; do
not bind to `0.0.0.0`, expose via a proxy/tunnel, deploy publicly or reuse as
a multi-tenant API. No CORS permissive policy, file downloads, user-supplied
paths/UUIDs, strategy changes, or live pipeline invocation. Use same-origin
frontend integration later. All startup source failures are sanitized at
the HTTP boundary: no raw exception text or paths; invalid sources require
operator correction and a restart rather than retries or fabricated data.
The aggregate dataset ID and hashes are declared local metadata, not
attestation. The fixed pilot is provisional and not an independent holdout.

## Verification

The HTTP tests use actual temporary SQLite databases and TestClient, with
hand-counted assertions for a partial run and checks for disabled/invalid
configuration, missing or tampered sources, changed annotation binding,
source selection attempts, method and Host restrictions, immutable readback,
sidecars, filesystem/path restrictions, plan and file bounds, old unbound
manifests, and absence of cross-origin permission. The existing Read Model
and Audit Store tests protect the prior behavior. The P112 archive can also
be read through this boundary without executing the archived driver or any
new inference. This remains a historical, read-only presentation layer.
