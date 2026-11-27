# ADR-0004: Explicit managed runtime and provider selection

**Status:** Implemented in the Phase 5 prototype; proposed for group review (not a recorded group or course-contact approval).

**Date:** 2026-11-26

**Related:** PR #28; ADR-0001, ADR-0002, ADR-0003

## Context

Real input guards and LLM adapters require model resources, provider configuration and a reliable failure boundary. The existing simulator and offline tests must remain usable without downloading models or contacting a provider. The research comparison concerns the routing and execution strategy, not simultaneous changes to the generative backend.

## Decision described by the implementation

- Keep simulation/mock as the default. Select a provider explicitly on the server through `GUARDHOP_PROVIDER`; no caller-selected provider or implicit cloud fallback.
- Own the runtime in FastAPI's lifespan: initialize before serving, verify the pinned local Ollama model at startup when selected, assemble one isolated Wolf scorer, router, input executor, adapter and output checker, then clear state and close the scorer on shutdown.
- Derive document presence on the server. Keep the implemented order: router proposal, independent policy validation, selected input guard execution, optional model, mandatory output checking before release. This differs from physically running mandatory guards before risk assessment in the initial group proposal; mandatory controls are still imposed and must pass before generation. The ordering rationale and trade-off are subject to group review.
- Use `LLMClient` adapters to isolate provider protocol details; local Qwen3/Ollama is the primary experimental backend and Gemini is an explicit optional alternative. Keep the future baseline strategy comparison separate and hold the generative backend fixed in the primary experiment.
- Fail closed on unavailable required/selected checks and invalid runtime or pipeline outcomes. Do not release rejected or unvalidated candidates. Distinguish provider refusals from GuardHop security decisions and operational failures.

## Alternatives and consequences

Lazy per-request model setup would avoid startup cost but complicate lifecycle and failure isolation; unconditional startup would burden default CI and mock use; automatic cloud fallback would change data exposure and experimental conditions. The explicit managed lifecycle instead adds startup prerequisites, resource ownership and potential availability loss when a worker fails. The single-worker local configuration has been exercised; concurrency capacity and protected Docker deployment remain unverified. Startup digest checking is not continuous model attestation, and closing the scorer's application state is not independent OS process attestation. The policy remains narrow, the detectors are not independently validated, and the system does not authenticate actual document origin.

## Evidence and review gate

Offline runtime/HTTP tests and real synthetic loopback smoke with local Qwen3 support the implemented functional path. The smoke is not a benchmark or production security proof. See [the Phase 5 runtime guide](../phase-5-protected-runtime.md) for reproduction and limits. Review the ordering and provider/data-exposure decision with the group; evaluate comparable strategies and guard effectiveness in Phase 6. Do not treat this record as approval of merge or deployment.
