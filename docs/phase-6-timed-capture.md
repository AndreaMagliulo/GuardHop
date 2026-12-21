# Phase 6 - Timed capture of guarded pipeline outcomes

## Scope

`evaluation.capture.capture_guarded_request()` is an internal evaluation
entrypoint. It delegates exactly once to the existing `run_guarded_request()`
and returns `(PipelineOutcome, AuditRecord)`. The original outcome and its
security decisions remain unchanged. No HTTP endpoint, provider selection,
policy, guard execution order, output check, or public response is changed.
The wrapper is not yet connected to the public gateway or a benchmark runner.

## Measurement and data contract

- Generate a UUID4 for each capture before starting the timer. This is an
  internal trace identifier, not the HTTP request ID or a run/case ID.
- Read `perf_counter_ns()` immediately before and after the awaited pipeline.
  Subtract the readings and convert nanoseconds to milliseconds. The duration
  covers the entire internal call (including asynchronous waits and failures
  returned as outcomes), not HTTP transport, runtime initialization, UUID
  creation, projection, serialization, storage or UI rendering. It does not
  imply nanosecond measurement accuracy. No per-stage latency is inferred;
  guard durations are the existing executor-reported observations.
- Project the actual outcome using `make_audit_record()`; preserve null versus
  empty routes, proposed/required/selected/attempted guards and their observed
  verdicts, including policy adjustment and short-circuit execution.
- Keep provider refusals, local input limits, output blocks, operational
  errors, timeouts, completed generation and successful preflight distinct.
  `adapter_invoked` means entry into the adapter, not proof of inference.
- Only `AuditRecord` is intended for future serialization and persistence.
  `PipelineOutcome` is internal and can contain approved text and diagnostics.
  Do not persist the tuple or the outcome, and do not log its representation.
  The capture has no file, database, network or logger side effects of its own.
- Unexpected exceptions, cancellation and invalid telemetry projection are
  propagated to the internal caller. Do not retry a potentially completed
  model call, invent a success record, or treat a missing record as a block.
  A future run controller must account for such incomplete observations
  separately. Production logging-failure behavior is not decided by this seam.

## Tests

`tests/test_phase6_timed_capture.py` exercises the actual pipeline, packaged
YAML policy, route validation and executor with controlled test components.
The heuristic router and pattern output checker are also exercised together
with fake inference. The deterministic clock check verifies the capture
boundary and call order. Timeout fault cases inject `TimeoutError`; they do
not measure deadlines or real model performance. Other cases check policy
blocking, context mismatch, router/guard/adapter/checker failures, preflight,
missing checker, fresh UUIDs, metadata-only projection, cancellation and
invalid observation. No provider or detector model is downloaded or called.

Run from the repository root:

```sh
env -u GUARDHOP_PROVIDER -u GEMINI_API_KEY python -m pytest -q \
  tests/test_phase6_audit_record.py tests/test_phase6_timed_capture.py
```

## Next

Establish run/case/repetition and configuration identity, safe persistence,
strategy comparison and independent oracle labels before collecting benchmark
results. Use terminal records for the future Security Observability Console
or explicitly labelled replay; this capture is not a live event stream.
No experimental performance or security claim follows from these tests.
