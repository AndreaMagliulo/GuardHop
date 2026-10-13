# Architecture v0 — proposal for team review

## Goal

Study the choice and enforcement of security-control routes in front of an LLM. The router's output is a *proposal*; an independent policy component decides whether that route satisfies mandatory requirements.

## Main building blocks

| Component | Responsibility | Trust assumption |
|---|---|---|
| Gateway API / Input adapter | Accept requests and distinguish user instructions from external documents | Provenance must come from the gateway, not from text supplied by an attacker |
| Risk profiler / Router | Propose relevant security controls | Output is fallible and potentially adversarially influenced |
| Policy engine / Route validator | Apply required-control invariants and safe fallback | Trusted configuration, not editable through prompts |
| Guard registry / Executor | Resolve guard IDs and execute selected checks | Missing or failed mandatory checks must not be silently skipped |
| LLM adapter | Send approved requests to one target model (candidate: Gemini) | Provider safety filters are distinct from gateway protection |
| Output check | Inspect replies before returning them | Must be explicitly implemented and measured |
| Audit/evaluation | Record proposed route, enforced route, executed guards, outcomes, costs | Logs must distinguish *planned* from *executed* |

## Logical request flow

```text
Client
  -> Gateway (assign trusted provenance)
  -> Router (proposed guard IDs)
  -> Policy validator (mandatory guards + failure policy)
  -> Guard executor (not implemented yet)
  -> LLM adapter (not implemented yet)
  -> Output validation (not implemented yet)
  -> Client
```

### Initial policy example

For a request containing an `external_document`, the integration marks it as untrusted content and requires the `injection` guard. The router may propose more checks; it cannot remove that requirement in robust mode.

**Important limitation:** the current prototype only *selects* routes; it does not run the guards. Consequently the policy enforces a routing invariant, **not a security guarantee**.

### Failure behavior intended for the real runtime

A missing mandatory guard, invalid guard ID, provider failure or timeout must block processing or trigger a reviewed safe fallback. This will be tested when guard execution is implemented.

## Architecture and SAPD

- **Patterns/styles:** API gateway / client-server boundary; modular components with explicit interfaces; a configurable pipeline of guards; external policy enforcement.
- **Quality attributes:** security (mandatory invariants), modifiability (replaceable guards), latency (selective execution), observability (route trace), availability (fallback policy).
- **Trade-off:** a full static pipeline has predictable coverage but higher overhead; adaptive routing saves checks but adds an attackable decision point.
- **MAPE-K mapping (conceptual, not yet implemented):** Monitor requests/telemetry; Analyze risk; Plan guard selection; Execute validated route; Knowledge contains policy/control catalog and evaluations.

## Decisions still open

1. Guard interface (input/output fields, scoring, timeouts).
2. Which Hugging Face detectors are feasible and how to validate them independently.
3. Gemini API versus local LLM for the end-to-end demo.
4. Policy semantics for external content, secrets and mandatory output checks.
5. How to separate attacker routing success from end-to-end model response safety.

See `docs/decisions/0001-modular-prototype.md` and `docs/threat-model.md`.


## Proposed source tree (work in progress)

The repository is being reorganized under `src/guardhop/` into `core/`, `router/`, `safety_floor/`, `guards/`, `llm/`, `output_check/` and `evaluation/`. These are **modules inside one application**, not independently deployed microservices.

The route validator belongs to `safety_floor/` rather than `router/`: the router's proposal must not be authoritative. The real execution engine, risk classifier and LLM integration are not implemented by this reorganization.

Old `api.py`, `models.py` and `policy.py` imports are kept temporarily for compatibility; new code should use `main.py` and the packages above.

See `docs/development-workflow.md` for ownership and integration steps.

## Interface proposal for the first implementation

The typed interface proposal is in [component contracts](interface-contracts.md) and [ADR-0002](decisions/0002-policy-authority.md). It separates the router's suggested `RouteProposal`, server-assigned `TrustedContext`, policy-approved `RouteDecision` and actual `GuardResult`.

```mermaid
flowchart TD
    A[Gateway and trusted source metadata] --> B[Security router]
    A --> C[Policy engine]
    B -->|Proposed route| C
    C -->|Validated selection or block| D[Guard executor - planned]
    D -->|Only if all required guards pass| E[LLM adapter - planned]
    E --> F[Output check - planned]
```

The current `/simulate` endpoint **does not** implement `GuardResult` execution. Its caller-controlled document field demonstrates a rule based on field presence but does not authenticate document origin. Provenance enforcement belongs in the future gateway integration.


## Safety Floor policy configuration (proposed)

The policy file is `src/guardhop/safety_floor/security_policies.yaml`, kept
under version control and parsed with `yaml.safe_load`. A Pydantic schema
validates its version, guard names and required fields; invalid policies do
not silently turn into an empty list of required checks.

The first rule requires `injection` whenever the trusted integration
marks a document as external. For `/simulate`, only the *presence of the
caller-supplied document field* is checked: source provenance is not yet
authenticated. The file replaces the earlier demonstration `rules.json`,
so there is only one active policy configuration.

This change does **not** execute the selected injection guard or make the
simulator safe for production. Missing guard instances, failures and timeouts
must be handled in the later Guard Executor milestone.
