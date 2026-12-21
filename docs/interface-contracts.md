# Component contracts - Phase 5 implementation snapshot

**Status:** descriptive prototype contracts; team review/integration pending

**Related issue:** #1

This document defines the minimum information exchanged by the gateway, router, policy engine and guards. The corresponding types are in `src/guardhop/core/models.py` (with legacy re-exports in `src/guardhop/contracts.py`). The protected runtime uses these contracts; `/simulate` remains a route-planning API, not a guard-execution path.

## Trust boundary first

User messages and external-document bodies are *untrusted content*. They may be read by classifiers, but must never be able to change the security policy.

The HTTP gateway calls `prepare_guarded_input` to build `GuardInput` and `TrustedContext.has_external_document` from validated document presence. Both text fields remain untrusted. The caller cannot supply internal trust fields; this conservative presence check is not authentication of document origin.

**Current demo limitation:** `POST /simulate` is a public simulation schema; callers can choose `external_document` and the baseline. This endpoint has no source authentication and must not be described as a real enforced gateway.

## Request flow and contracts

| Step | Input | Output | Rule |
| --- | --- | --- | --- |
| Gateway -> Router | `GuardInput` | `RouteProposal` | Router proposes; it cannot authorize bypass |
| Gateway -> Policy | `RouteProposal` + `TrustedContext` | `RouteDecision` | Only policy determines the mandatory checks |
| Executor -> Guard | `GuardInput` | `GuardResult` | The selected guard actually runs; a plan alone is not an execution |
| Orchestrator -> LLM adapter | Approved request after guard execution | Candidate text | Do not call if a selected guard is missing or has not passed, or if the output checker is absent |
| Orchestrator -> OutputChecker | Candidate text | `GuardVerdict` | Only explicit PASS permits release to the client |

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

Each guard returns its identity, a verdict (`pass` / `block` / `error` / `timeout`), an explanation and duration in milliseconds. `score` is optional.

An `error` or `timeout` is **not a pass**. The executor blocks on non-PASS verdicts, invalid responses, exceptions and missing selected guards. Attempted guards and completed results are recorded separately in internal outcomes; durable structured audit is future work. No automatic fallback is configured.

## Initial policy example

External content is attached -> mandatory `injection` guard. The router proposes only `privacy`. The policy validates and adds `injection` before execution, or blocks if the required guard is unavailable.

This rule is an illustrative **routing invariant**, not a sufficient prompt-injection defense.

## Internal outcome and interfaces

`LLMClient.generate(prompt, external_document)` returns candidate text or raises a provider exception; `OutputChecker.check(output)` returns `GuardVerdict`. `PipelineOutcome` carries `status` (`blocked`, `ready_for_model`, `completed`), `reason`, the optional proposal and decision, attempted guards, guard results, `llm_called` and optional approved model output. `llm_called` means the application invoked its adapter, not that a provider necessarily performed inference (for example, Ollama can reject the byte envelope locally). The pipeline does not return a rejected candidate.

## HTTP contracts

`ChatRequest` accepts a nonblank `prompt` (1-10,000 characters) and optional nonblank `external_document` (1-20,000 characters). Extra fields are forbidden: no caller-controlled provider, route mode, trusted context or guard list. The provider's own budget can be smaller than these schema limits.

| Endpoint | Configuration | Success |
| --- | --- | --- |
| `GET /health` | Default | `{"status":"ok","mode":"simulation"}` |
| `GET /health` | Ready managed runtime | `{"status":"ok","mode":"protected","provider":"ollama"}` (or `gemini`); readiness does not verify generation |
| `POST /simulate` | Any | Routing plan only; no guards or LLM |
| `POST /v1/security/preflight` | Configured input runtime | `{"status":"ready_for_model"}`; never calls the LLM |
| `POST /v1/chat` | Default | `ChatResponse` with UUID, `status=mock`, explicit mock message, `guards_executed=false`, `llm_called=false` |
| `POST /v1/chat` | Ready managed runtime | `ProtectedChatResponse` with UUID, `status=completed`, approved message, provider, `guards_executed` and `llm_called=true` |

`guards_executed` in a completed protected response is `bool(outcome.guard_results)`: a permitted empty input route can return false. It does not assert coverage of all risks or independent detection accuracy. `llm_called` on that response denotes adapter invocation; successful completion additionally requires output-check PASS.

### Failure mapping

For handled `/v1/chat` failures, the response body contains a fixed `detail` and no raw prompt, rejected candidate or provider diagnostics. Successful and handled failure responses use `Cache-Control: no-store`. Validation failures on chat and preflight return HTTP 422 `invalid_request` with no-store. This is not a general logging, caching or transport-security guarantee.

| HTTP | Chat detail | Meaning |
| --- | --- | --- |
| 403 | `security_chat_blocked` | Guard block, policy block or missing selected guard |
| 403 | `llm_provider_refusal` | Explicit provider refusal, not an input guard verdict |
| 403 | `output_check_blocked` | Candidate rejected by GuardHop output checker |
| 413 | `llm_input_too_large` | Provider adapter rejects its input budget |
| 503 | `llm_unavailable` | Provider failure or invalid response |
| 503 | `security_runtime_unavailable` | Configured runtime missing, wrong type or not ready |
| 503 | `security_chat_unavailable` | Other guard/router/policy/checker operational failures or unexpected outcome |
| 422 | `invalid_request` | Request validation failed |

Preflight separately returns 503 `security_runtime_not_configured` when no runtime is configured, 503 `security_runtime_unavailable` when its managed runtime is not ready, 503 `security_preflight_unavailable` for classified operational failures, and 403 `security_preflight_blocked` for other non-ready outcomes. It does not authorize an unrelated subsequent LLM call.

## Open work

The current contracts enforce the configured input policy and output-check order; they do not authenticate document provenance, prove detector accuracy, implement every guard or expose a full audit trace via HTTP. Phase 6 should define the independent labels, actual-execution records, baseline strategies and outcome taxonomy before the final benchmark. See the [runtime guide](phase-5-protected-runtime.md) and [architecture](architecture.md).
