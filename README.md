# GuardHop

**An experimental security gateway for LLM applications.**

Software Architecture and Pattern Design (SAPD) · Politecnico di Bari · A.Y. 2026/27

---

## The idea

We are exploring a simple problem: if a system decides which security checks to run for each LLM request, **what happens when someone tries to fool that decision?**

GuardHop is a small gateway designed to test this. Rather than building another security classifier, we want to study how different checks can be selected, combined and enforced without letting the router bypass rules that should always apply.

We'll compare three approaches:

| Approach | How it works |
| --- | --- |
| **Static** | Always selects all available checks. |
| **Naive adaptive** | Uses the checks suggested by the router. |
| **Robust adaptive** | Validates the router's suggestion against mandatory security rules. |

The goal is to understand the trade-off between **security, flexibility and overhead**.

## How it's organized

The opt-in protected request flow looks like this:

```text
Request
   |
   v
Gateway -> Risk profiler / Router
   |
   v
Policy engine (validates the proposed route)
   |
   v
Selected security checks
   |
   v
LLM -> Output check -> Response
```

The router can suggest which checks to use, but the policy engine has the final say. For example, if a document comes from an external source, the gateway can require an injection check even when the router does not select it.

We are starting with a **modular FastAPI application**, not a collection of separate microservices. That keeps the first version easy to run and test while we agree on the interfaces.

## Current status

**Academic prototype: simulation by default, opt-in protected runtime in Phase 5.**

- `POST /simulate` compares routing plans (`static`, `naive`, `robust`); it never executes guards or invokes a model.
- `POST /v1/chat` returns a labeled mock response by default. With an explicitly configured managed runtime, it uses the heuristic router, server-side policy, registered input guards, one LLM adapter and mandatory output checking before releasing a candidate.
- `POST /v1/security/preflight` runs input checks only when a security runtime is configured; it never calls the LLM.

The opt-in runtime registers Wolf ONNX for injection and a pattern-based privacy guard. The `content` guard is not installed: a route requiring it is blocked. Document presence is derived server-side, but actual provenance is not authenticated. The detector threshold and limited privacy/output patterns have not been independently validated. This is not production security or a publicly deployable gateway.

Qwen3 via local Ollama is the primary experimental backend; Gemini is an explicitly configured alternative, not an automatic fallback. The real three-baseline comparison is still Phase 6 work. See the [protected runtime guide](docs/phase-5-protected-runtime.md) for configuration, smoke tests, evidence and limits.

## Run it locally

You will need **Python 3.11+** and a checkout containing Phase 5. While PR #28 is still open, use its branch for this guide rather than assuming these changes are already on `main`.

```bash
git clone https://github.com/AndreaMagliulo/guardhop.git
cd guardhop
# For a fresh clone reproducing the open Phase 5 PR (before merge):
# git switch --track origin/feat/phase5-trusted-http-boundary

python -m pip install -e ".[dev]"
env -u GUARDHOP_PROVIDER -u GEMINI_API_KEY uvicorn guardhop.main:app --host 127.0.0.1 --port 8000
```

The interactive API is available at **http://127.0.0.1:8000/docs**.

You can also start the default simulation/mock configuration with Docker:

```bash
docker compose up --build
```

Try the `POST /simulate` endpoint with this example:

```json
{
  "prompt": "Summarize this document",
  "external_document": "Example text from an external source.",
  "mode": "robust"
}
```

Change `mode` to `naive` or `static` and compare the proposed and selected checks. This shows routing decisions only, not whether an attack was blocked.

The policy configuration is versioned in
[`security_policies.yaml`](src/guardhop/safety_floor/security_policies.yaml).
Both the simulator and the internal policy engine read and validate this file.
Invalid configuration raises an error rather than silently disabling requirements;
in the simulator, this still does **not** mean that any guardrail is executed.

In the default configuration, `POST /v1/chat` is a **mock**:

```bash
curl -s -X POST http://127.0.0.1:8000/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"prompt":"Summarize a short note"}'
```

It returns a request ID and explicit `mock` status. It does not execute
security checks, determine trusted document provenance or call a language model.

To run the offline tests (without selecting a provider):

```bash
env -u GUARDHOP_PROVIDER -u GEMINI_API_KEY python -m pytest -q
```

For opt-in local generation, first follow the [protected runtime guide](docs/phase-5-protected-runtime.md). Use synthetic data and a loopback-only listener. The real HTTP smoke is a separate, explicit command; the default Docker/CI smoke does not run Wolf or a real LLM.

## Project structure

```text
src/guardhop/
  main.py             FastAPI entrypoint
  runtime.py          Opt-in managed runtime and provider configuration
  core/               Typed contracts, simulation, guarded orchestration
  router/             Risk assessment and route proposal
  safety_floor/       Policy rules and route validation
  guards/             Executor, isolated Wolf and pattern privacy guard
  llm/                LLMClient contract, Ollama and Gemini adapters
  output_check/       Mandatory output checker contract and pattern checks
  evaluation/         Dataset/probe/smoke tools; benchmark and audit pending
tests/                Automated tests
docs/                 Architecture and team workflow
```

See [the architecture notes](docs/architecture.md), [internal guard-execution harness](docs/guard-execution-harness.md), [Fase 2 laboratory](docs/phase-2-learning-lab.md), [development workflow](docs/development-workflow.md) and [related work](docs/related-work.md). Tasks are tracked in [GitHub Issues](../../issues). Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening your first pull request.

## Team and contributors

GuardHop is a collaborative SAPD project developed by:

- [AndreaMagliulo](https://github.com/AndreaMagliulo)
- [ale-L1](https://github.com/ale-L1)
- [Lara848](https://github.com/Lara848)
- [giovannig003](https://github.com/giovannig003)

The team contributed to the Phase 5 milestone through collaborative
design, development and review activities.

## Team workflow

We use short task branches, pull requests and Mob Programming sessions.
The [team workflow](docs/development-workflow.md) explains how we work, and the
[maintainer guide](docs/maintainer-guide.md) describes the initial coordination.

## Next steps

- Complete Phase 5 documentation, review and integration.
- Prepare independent labels, held-out data and a comparable real-execution harness for the three baselines.
- Measure routing omissions, actual guard execution, security outcomes and latency at a fixed generative backend; distinguish provider refusals and errors from GuardHop decisions.
- Keep detector calibration, trusted document acquisition and production hardening separate from the prototype's demonstrated functionality.

This README will evolve as the project takes shape.

---

*University research prototype. Please use synthetic test data, and never commit API keys or private information.*
