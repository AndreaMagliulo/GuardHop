# GuardHop architecture - Phase 5 implementation snapshot

**Scope:** describes the Phase 5 prototype and identifies planned work; team review and integration are separate from this snapshot. Earlier phase reports and ADRs record the historical design. See the [runtime guide](phase-5-protected-runtime.md), [contracts](interface-contracts.md) and [threat model](threat-model.md).

## Goal and architectural style

Study security-control route selection in front of an LLM, not invent a new detector. The router proposes; an independent policy component enforces mandatory controls. GuardHop is a modular monolith in Python/FastAPI, with an HTTP client-server boundary. The internal pipeline is composed of modules with explicit contracts; the isolated Wolf process and the external/local generation service are runtime dependencies, not independently deployed GuardHop microservices.

## Main building blocks

| Component / location | Responsibility | Boundary or limitation |
| --- | --- | --- |
| `main.py`, `core/trusted_boundary.py` | Validate request; construct server-derived document-presence context | Prompt and document text are untrusted; source origin is not authenticated |
| `router/` | `HeuristicSecurityRouter` proposes guard IDs using rules | No calibrated confidence or authority to waive mandatory checks |
| `safety_floor/` | `ConfiguredPolicyEngine` validates proposal against versioned YAML and available guards | Server-side policy; missing selected controls block |
| `guards/` | `GuardExecutor` executes selected checks sequentially, recording attempted guards and verdicts | Wolf injection and pattern privacy registered in opt-in runtime; content unavailable |
| `llm/` | `LLMClient` contract; `OllamaClient` or `GeminiClient` | One server-selected backend; provider refusals/errors distinct from guardrail decisions |
| `output_check/` | `OutputChecker` contract; `PatternOutputChecker` | Limited email/credential and output-length/blank checks; not a general safety classifier |
| `runtime.py` | Owns configured provider, worker and guard/checker assembly during lifespan | Mock default; startup fails rather than silently falling back; readiness is not an inference probe |
| `evaluation/` | Dataset preparation, diagnostic probes and reproducible smoke tools | Full comparable benchmark and persistent structured audit are still planned |

Legacy imports `api.py`, `models.py` and `policy.py` are retained for compatibility; use `main.py` and the canonical packages in new code.

## Component-and-connector view (protected chat)

```mermaid
flowchart TD
    A[Client JSON] --> B[FastAPI / trusted boundary]
    B -->|Untrusted content| C[Heuristic router]
    B -->|Server-derived context| D[Independent policy]
    C -->|RouteProposal| D
    D -->|Validated RouteDecision| E[GuardExecutor]
    D -->|Block| X[Sanitized rejection]
    E -->|All selected guards pass| F[LLMClient adapter]
    E -->|Block or operational failure| X
    F -->|Candidate text| G[PatternOutputChecker]
    F -->|Refusal or failure| X
    G -->|PASS| H[ProtectedChatResponse]
    G -->|Block or operational failure| X
```

The protected endpoint uses `run_guarded_request()` with real registered components. The router is advisory; `RouteProposal`, `RouteDecision`, `attempted_guards`, and `GuardResult` describe different stages and cannot be equated. The orchestrator invokes the LLM only after successful input execution and only if an output checker is configured. It releases text only on an explicit output PASS. An empty selected route can legitimately occur under the narrow current policy; `guards_executed` describes whether input results exist, not a universal security guarantee.

`POST /simulate` is still a separate planning path and never runs detectors or a provider. The default `POST /v1/chat` remains mock, and configured `POST /v1/security/preflight` runs the input path without generation. A simulation mode supplied by a caller is not a protected-chat policy setting.

## Policy and failure semantics

The canonical policy `src/guardhop/safety_floor/security_policies.yaml` (v1) requires injection checking when a document is present. `prepare_guarded_input` derives this fact from the validated `external_document` field and the pipeline checks consistency. It is conservative classification of field presence, not provenance authentication or a complete policy for all prompt risks. Invalid policy configuration, failed selected checks, missing guards, timeouts or exceptions are not interpreted as success. There is no automatic alternate guard or cloud fallback. `content` remains a known contract identifier but is not in the configured runtime registry.

The protected HTTP boundary distinguishes security blocks, provider refusals, input-budget rejection and operational failures with generic error bodies; see [HTTP contracts](interface-contracts.md). These are enforceable routing/execution invariants relative to the configured policy and components, not evidence that all attacks are detected.

## Allocation and lifecycle

FastAPI's lifespan initializes `ManagedSecurityRuntime` only when `GUARDHOP_PROVIDER` explicitly selects a real provider. In the Ollama mode it checks the installed tag's expected digest at startup and creates an isolated Wolf scorer plus the local adapter. In Gemini mode the server must have an explicit API key; the provider is remote. `app.state` owns the initialized assembly; shutdown clears the runtime and closes the scorer. The verified real HTTP smoke uses a single worker and loopback-only Uvicorn; it observes `is_open=False` at shutdown, not an independent OS process attestation. The default Docker image and CI check the simulation/mock deployment, not protected Docker execution.

## Design rationale and quality trade-offs

- **Adapter:** `LLMClient` and concrete Ollama/Gemini clients isolate provider protocols from the orchestration. Provider choice is server-owned. This supports modifiability and comparison without changing the guard pipeline.
- **Pipeline:** explicit validation, ordered execution, generation, and output checking localize failures and prevent release before the output boundary. This is orchestration with short-circuit behavior; do not infer that every GoF pattern is implemented.
- **Strategy (experimental design):** Static Full, Naive Adaptive and Robust Adaptive are the planned interchangeable routing/execution strategies. The simulator already exposes three route-planning modes; a common real-execution comparison at fixed model and guard registry is still Phase 6 work. This is distinct from the LLM Adapter.
- **Security and reliability:** policy independence and fail-closed checks protect defined invariants, at the cost of potential blocking and lower availability. Wolf isolation bounds certain detector failures; this does not establish production reliability.
- **Performance:** selective checking may reduce overhead, but the independent policy and model startup/execution also cost time. Compare repeated runs under identical conditions, not individual smoke timings.
- **Testability and observability:** injectable interfaces support offline fault tests. Internal outcome objects preserve attempted guards and results; smoke manifests are local metadata only. A complete structured audit logger is not implemented.
- **MAPE-K:** conceptual mapping only (monitor requests/traces, analyze risk, plan routes, execute validated checks, knowledge in policy/catalog). There is no implemented closed-loop learning or automatic policy update.

## Decisions and open work

The original proposal depicted execution of mandatory guards before risk assessment. The implemented order is router proposal -> independent policy validation -> execution -> optional generation -> output check. The latter keeps policy authority separate from the router while enforcing mandatory controls before generation. The order is a design trade-off, not a claim of approval by course contacts; see [ADR-0004 (proposed)](decisions/0004-opt-in-managed-runtime.md), [ADR-0001](decisions/0001-modular-prototype.md), [ADR-0002](decisions/0002-policy-authority.md) and [ADR-0003](decisions/0003-execution-fail-closed.md).

Still open: independent detector evaluation and threshold calibration; provenance authentication; content guard scope; full baseline execution, labels and metrics; controlled fault injection and repeatable benchmarks; protected Docker feasibility and production hardening. The primary comparison holds Qwen3 constant; optional Gemini replication is a separate experiment. See [evaluation plan](evaluation.md).
