# ADR-0003: Fail closed when required guard execution cannot complete

**Status:** Proposed for group review
**Date:** 2026-10-10
**Related:** #3, PR #12

## Context

Our routing simulation selects guard IDs but does not run detectors. A
security gateway needs to distinguish a route that was *planned* from a guard
that was actually invoked and returned an acceptable outcome.

## Decision

1. The Policy Engine reads versioned server-side policies and the trusted
   source context. Router output is an advisory `RouteProposal`.
2. A route that requests a guard missing from the runtime registry is blocked.
   Missing mandatory controls are never silently discarded.
3. The Guard Executor processes the approved route sequentially and records
   each attempted guard and its result. Missing guards are **not** recorded
   as executed.
4. Only explicit `pass` permits the next step. `block`, `error`,
   `timeout`, exceptions and invalid guard responses cause a block.
5. Model generation is optional in the internal test harness; it is invoked
   only when the validated guard execution succeeds. The public
   `/v1/chat` endpoint remains mock until genuine detectors, source
   provenance and output handling are integrated.

## Limitations

- Unit tests use **test doubles**, not validated security detectors.
- This decision protects execution invariants *relative to the configured
  policy*; it does not prove the policy is complete or the guard can
  recognize every attack.
- `TrustedContext` must come from a server-controlled integration, not
  from arbitrary request JSON.
- The current internal harness does not validate generated output and must
  not be used as a production security service.
- Missing guard results and a guard's error are separate operational facts.
