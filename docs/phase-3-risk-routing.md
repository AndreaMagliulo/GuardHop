# Phase 3 — Deterministic risk profiling and routing

**Status:** experimental routing prototype; passing CI demonstrates software behavior on synthetic tests, not production security. Independent peer review remains valuable and must not be claimed unless recorded.

## Purpose

Phase 3 builds on the existing Phase 2 routing and execution contracts. The new
`RuleBasedRiskProfiler` inspects both untrusted input fields, `prompt` and
`external_document`, and returns source-aware `RiskSignal` values with stable
rule identifiers. `HeuristicSecurityRouter` converts them to a multi-label
`RouteProposal` using the existing `SecurityRouter` Protocol.

This is not a security detector, a trained model or calibrated confidence
estimator. A missing match **does not** establish the absence of an attack.
No privacy, injection or content guard is provided or executed by the router.

## Component boundaries

```text
GuardInput (untrusted text fields)
  -> RuleBasedRiskProfiler.profile() -> RiskProfile (rule ID and input source)
  -> HeuristicSecurityRouter.propose() -> RouteProposal (advisory)
  -> ConfiguredPolicyEngine.decide() -> RouteDecision (authoritative)
  -> GuardExecutor.execute() (only in the internal test harness)
```

A policy based on `TrustedContext.has_external_document` still requires
`injection` for an external document even when the router does not propose
it. Neither text field can authenticate provenance. `TrustedContext` must
eventually be constructed by an application-controlled ingestion boundary.

## Existing API compatibility

- `propose_guards(prompt)` still works for historical prompt-only consumers.
- `POST /simulate` now feeds both text fields into the same synchronous
  heuristic proposer; Static still selects every guard, Naive trusts the
  suggestion, and Robust adds the policy-required guards.
- `POST /simulate` **never runs** a guard or an LLM; the result flags remain
  `guards_executed=false` and `llm_called=false`.
- `POST /v1/chat` is unchanged and remains a mock endpoint.
- `run_guarded_request()` still requires an explicitly supplied router,
  GuardExecutor and optional model client. In the tests, guards and models
  are test doubles. No real detector or provider is configured by default.

## Testing and quality attributes

- Determinism: repeated inputs return equal risk signals and routes.
- Explainability: each match records a rule ID and input field without
  exposing or duplicating the original text in the signal.
- Modifiability: the Protocol permits future router implementations without
  assigning policy authority to the router.
- Safety-floor invariant: a required guard may not be omitted from an
  approved route; missing available guards prevent progress in the harness.
- Testability: unit tests cover match families, multi-label deduplication,
  text-source tracking, compatibility and HTTP planning behavior.

No precision, recall, FPR, adversarial resilience, p95 latency or end-to-end
safety claim follows from the synthetic test suite. Those require labeled
ground truth, real detectors, trusted provenance and a separately reviewed
evaluation protocol. A routing heuristic can be fooled; the policy invariant
is a distinct, narrower property.

## Design decisions left open

1. Whether mandatory checks must *execute before* the risk profiler, or
   whether policy enforcement and execution before the LLM are sufficient.
2. Which genuine detector(s), resource budgets and datasets the team will
   select for the next milestone.
3. Which failure or uncertainty policy, if any, should supplement the
   existing fail-closed decision.

These questions should be resolved with an ADR and team review; do not
silently change the established Phase 2 fail-closed behavior.
