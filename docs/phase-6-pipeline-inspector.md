# Phase 6 - Historical Pipeline Inspector

## Scope

The Inspector extends the separate local historical dashboard application
introduced in `phase-6-dashboard-api.md`. It shows terminal observations of
one bound input-only comparison run, not the live gateway or a simulated
execution. It must not be used to authorize generation. The original
aggregate endpoint and its schema v1 response are unchanged.

A case catalog and one three-baseline comparison per planned case/repetition
are projected from the **same** validated `RunSnapshot` and `LabeledDataset`
as the overview. Source files are loaded once at application construction;
all three endpoints are unavailable if either projection fails. The application
retains only allowlisted serialized bytes, not the raw snapshot or dataset.
No router, Safety Floor decision, guard, LLM or network request is performed
by the inspector. Policy reference values come from the stored observation,
not from the current YAML configuration.

```
closed SQLite evidence + repository pilot v1
    -> validated bound historical snapshot
       -> Dashboard Read Model -> overview
       -> Pipeline Inspector -> case catalog / comparison per slot
```

The public `validate_bound_comparison_snapshot` and `comparison_guard_state`
helpers are the existing metrics validation and guard-state classification
made reusable. The metric definitions have not changed. The inspector
retains the 10,000 planned-trial bound of the historical reader and
pre-serializes one bounded payload for each case/repetition. This is a small
local run design, not an unbounded analytics service.

## HTTP contract

Start the separate dashboard as described in `phase-6-dashboard-api.md`.
The client never supplies a run UUID, dataset path, database path or strategy
selector. The source remains server-configured and fixed until restart.

| Method and path | Response |
| --- | --- |
| GET `/api/v1/dashboard/overview` | Existing aggregate schema v1 |
| GET `/api/v1/dashboard/cases` | Inspector schema v1, ordered case catalog |
| GET `/api/v1/dashboard/cases/{case_index}/repetitions/{repetition_index}` | Inspector schema v1, all three baseline observations for the same planned slot |

Case and repetition indices are **zero-based** and canonical ASCII decimal
strings, at most five digits. Invalid indices return 400
`dashboard_index_invalid` without reflecting the input. A syntactically
valid index outside the bound plan returns 404 `dashboard_slot_not_found`.
An in-plan slot without a stored row is not a 404: it is a valid comparison
containing a `missing` observation. No query string is accepted (400),
non-GET methods return 405, an untrusted Host returns 400, an unconfigured
source returns 404 `dashboard_disabled`, and an unavailable or invalid source
returns 503 `dashboard_source_unavailable`. The pre-existing local Host
allowlist, no-store and nosniff headers, disabled documentation routes, and
lack of permissive CORS remain in place.

## Projection semantics

The `run` object repeats the run UUID, dataset ID, input and annotation
fingerprints, configuration fingerprint, annotation status, declared
real/offline execution kind, workload, source (`historical_snapshot`), case
count and repetitions. The catalog exposes the ordered case index and
synthetic case ID, split, category, document presence, expected risk labels,
required guard labels and candidate variant root ID. These labels remain
provisional. No prompt, document, annotation rationale, trace ID, model
output, free-text error, score or filesystem path is serialized.

The detail response contains the same run identity, one catalog case,
repetition index and baseline rows in static/naive/robust order.

- `observation_state`: `recorded`, `incomplete`, or `missing`. Missing rows
  and incomplete markers do not invent duration, terminal status, selection,
  attempted guards, guard verdicts or adapter invocation. Those fields are
  null. A recorded incomplete reason is a bounded enum only.
- `status`, `reason_code`, `preflight_duration_ms`, `adapter_invoked`: exact
  stored comparison metadata for a recorded trial. A passed selection is
  not permission to forward to the LLM, and `operational_error` is distinct
  from a detector block.
- `selection`: null if no selection was observed. Otherwise contains the
  recorded proposal (null for Static), reference-required, selected and
  available guard lists, policy action (null for Static and Naive), and
  derived sorted differences `missing_reference_guards` and
  `missing_annotated_guards`. Empty lists represent known empty sets, not
  unknown data. The reference obligation is not a claim that the policy
  validated the Naive or Static route.
- `attempted_guards`: the exact recorded execution prefix, preserving order.
- `guard_states`: for recorded rows, three catalog entries (Injection,
  Privacy, Content). A real verdict has its measured duration and state
  `pass`, `block`, `error` or `timeout`. Otherwise state follows the same
  precedence as the detector metrics: `no_selection`, `unavailable`,
  `not_selected`, or `selected_not_attempted`, with null duration. In
  particular, an unavailable Content Guard is not a negative prediction;
  the pilot has no Content labels. The display catalog order does not
  establish execution order. No stage timestamps or router/policy durations
  are inferred. The UI can replay the recorded terminal ordering, but must
  identify it as historical replay, never live execution.

Keep the console bound to loopback as in the original API documentation;
this is not authenticated, multi-tenant, or suitable for a public proxy or
network deployment. Protect the independent review: the catalog contains
expected labels and should not be shared with reviewers before their review.
The underlying historical storage requirements (closed database, no writers
or sidecars, bounded file, trusted local filesystem) are unchanged.

## Verification

The dedicated tests exercise hand-counted recorded comparisons, empty
routes, missing/incomplete observations, selection failures, unavailable
checks, guard errors/timeouts, order, bound identity and malformed snapshots.
HTTP integration uses temporary SQLite databases, checks immutable startup
scope, malformed/out-of-range indices, sanitized source errors, disabled
configuration, method/Host restrictions and unchanged bytes. The original
aggregate and audit-store tests also remain relevant.

A separate real-evidence check may iterate the 24 x 6 comparison slots in
the P112 archive and compare all 432 baseline records against their SQLite
rows and the bound dataset without invoking any detector or LLM.
