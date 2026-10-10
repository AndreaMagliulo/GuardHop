# Component contracts v0

**Status:** proposal for the first group review  
**Related issue:** #1

This document defines the minimum information exchanged by the gateway, router, policy engine and guards. The corresponding types are in `src/guardhop/core/models.py` (with legacy re-exports in `src/guardhop/contracts.py`). They are not wired into the running `/simulate` endpoint yet.

## Trust boundary first

User messages and external-document bodies are *untrusted content*. They may be read by classifiers, but must never be able to change the security policy.

An integration must establish trusted facts (for example, that an external document was attached) before asking for a route. The `TrustedContext` object is intended for server-side creation only. Simply accepting a client-provided field as trustworthy provenance would undermine this boundary.

**Current demo limitation:** `POST /simulate` is a public simulation schema; callers can choose `external_document` and the baseline. This endpoint has no source authentication and must not be described as a real enforced gateway.

## Request flow and contracts

| Step | Input | Output | Rule |
| --- | --- | --- | --- |
| Gateway -> Router | `GuardInput` | `RouteProposal` | Router proposes; it cannot authorize bypass |
| Gateway -> Policy | `RouteProposal` + `TrustedContext` | `RouteDecision` | Only policy determines the mandatory checks |
| Executor -> Guard | `GuardInput` | `GuardResult` | The selected guard actually runs; a plan alone is not an execution |
| Executor -> LLM | Approved request after guard execution | LLM response | Do not call if a required guard is missing, blocked or errored |
| Output guard -> Client | LLM response | Approved/blocked response | Later iteration; not implemented |

### `RouteProposal`

- `guards` is a list of known guard IDs: `injection`, `privacy`, `content`. Duplicates and unknown IDs are rejected by the contract.
- `risk_scores` holds optional values from 0 to 1, if a classifier produces them.
- `confidence` is optional. Do not invent a confidence score for the current keyword-based router or treat an uncalibrated number as meaningful.

### `RouteDecision`

- `proposed_guards` records what the router requested.
- `required_guards` comes from independently configured policy.
- `selected_guards` is the validated selection.
- `action` is either `continue` or `block`.

A `continue` decision is invalid if it omits a required guard. This is a check on the *route plan*, not proof that a guard executed or that the eventual LLM response is safe.

### `GuardResult`

Each guard returns its identity, a verdict (`pass` / `block` / `error`), an explanation and duration in milliseconds. `score` is optional.

An `error` or `timeout` is **not a pass**. The eventual executor must enforce that rule, including for guard timeouts and missing dependencies. All failures must be recorded. We still need to decide how explicit safe fallback works.

## Initial policy example

External content is attached -> mandatory `injection` guard. The router proposes only `privacy`. The policy validates and adds `injection` before execution, or blocks if the required guard is unavailable.

This rule is an illustrative **routing invariant**, not a sufficient prompt-injection defense.

## Decisions for the team

1. Confirm whether these typed interfaces are sufficient for the first real guard.
2. Define timeouts and the approved failure/fallback policy.
3. Decide how the gateway assigns trusted provenance in the actual application (not the simulation).
4. Agree whether output checks should be mandatory for the target scenario.
5. Decide how to record route selection separately from completed guard execution and end-to-end LLM outcome.

Keep the first build small: agree on the contracts, then implement one real guard and validate the flow. No need for multiple microservices at this point.


## Public mock API (Step 1)

`POST /v1/chat` accepts `ChatRequest` and returns `ChatResponse`, both
defined in `core/models.py`. The input can contain a prompt and optional
document text, but **cannot** supply trustworthy origin metadata or select
the production security mode. Extra fields are rejected.

The response has `status=mock`, `llm_called=false` and
`guards_executed=false`. It is not a safety decision, a validated route
or an answer from a language model. The independent routing/guard executor
will only be connected after their failure semantics are tested.
