# Phase 6 - Audit record, initial contract

`guardhop.evaluation.trace.make_audit_record()` projects an internal
`PipelineOutcome` into a versioned, immutable `AuditRecord`. This is a
metadata-only terminal observation. It is not a logger, live event stream,
new policy engine, baseline selector, or HTTP response contract.

## Record semantics (schema version 1)

| Field | Meaning |
| --- | --- |
| `trace_id` | UUID supplied by the internal caller for correlation. |
| `pipeline_duration_ms` | Elapsed pipeline time measured by that caller (finite, nonnegative); not HTTP latency. |
| `pipeline_status`, `reason_code`, `category` | Observed outcome and normalized terminal classification. |
| `proposed_guards` | Router proposal, in observed order, or null if unavailable. |
| `required_guards`, `selected_guards`, `policy_action` | Decision observations, or null if no decision exists. |
| `attempted_guards` | Ordered guard invocation attempts. |
| `guard_results` | Observed guard identifiers, verdicts and reported durations; no free-text diagnostics. |
| `adapter_invoked` | Existing `llm_called` flag; not proof of network transport or model inference. |
| `output_checker_verdict` | Normalized checker result when a known terminal reason establishes it; otherwise null. |

An empty observed route differs from an unavailable route (null). An attempted
guard is not necessarily a passing or completed detector inference. A guard
that is selected but not attempted after a short circuit must not be assigned
an invented verdict or duration. Policy blocks, input guard blocks, provider
refusals, input limits, output blocks, timeouts and operational errors remain
separate. A guard BLOCK is a detector verdict, not independent evidence that
an attack existed. Preflight readiness is not a completed model response.
Unknown outcome reason strings become `unknown_outcome` / `unclassified`.

## Data handling and next steps

The projection copies only explicitly listed metadata. It excludes prompts,
documents, candidate and released model output, free-text guard reasons, risk
scores and raw exception details. It performs no IO and changes no gateway
behavior. The caller must handle record validation failures; persistence and
failure semantics for the future logging boundary are not implemented here.
The record describes the supplied trusted outcome; schema validation is not
proof that a trace was honestly collected.

Next slices will establish timed collection, independent run/case IDs, baseline
and configuration identity, safe persistence, and metrics computed from
independently labeled examples. Record observed stage timings and token/resource
usage only when instrumented. Keep simulation, offline doubles and real
execution evidence distinct at the run level. No live UI events, HTTP request
validation errors, token counts, provider-specific timeout attribution, or
persistent logs are claimed by this initial slice. A dashboard can later read
terminal records or explicitly replay them; it must not invent live steps.
