# GuardHop

**An experimental security gateway for LLM applications.**

Software Architecture and Pattern Design (SAPD) · Politecnico di Bari · A.Y. 2026/27

---

## The idea

We are exploring a simple problem: if a system decides which security checks to run for each LLM request, **what happens when someone tries to fool that decision?**

GuardHop is a small gateway designed to test this. Rather than building another security classifier, we want to study how different checks can be selected, combined and enforced without letting the router bypass rules that should always apply.

The evaluation compares three approaches:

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

**Academic prototype: simulation by default, opt-in protected runtime, input-only evaluation and a historical demonstration console.**

- `POST /simulate` compares routing plans (`static`, `naive`, `robust`); it never executes guards or invokes a model.
- `POST /v1/chat` returns a labeled mock response by default. With an explicitly configured managed runtime, it uses the heuristic router, server-side policy, registered input guards, one LLM adapter and mandatory output checking before releasing a candidate.
- `POST /v1/security/preflight` runs input checks only when a security runtime is configured; it never calls the LLM.

The opt-in runtime registers Wolf ONNX for injection and a pattern-based privacy guard. The `content` guard is not installed: a route requiring it is blocked. Document presence is derived server-side, but actual provenance is not authenticated. The detector threshold and limited privacy/output patterns have not been independently validated. This is not production security or a publicly deployable gateway.

Qwen3 via local Ollama is the primary backend for opt-in generation; Gemini is an explicitly configured alternative, not an automatic fallback. See the [protected runtime guide](docs/phase-5-protected-runtime.md) for configuration, smoke tests, evidence and limits.

The Phase 6 input-only comparison used real Injection and Privacy guards on a separately reviewed synthetic cohort: 43 cases, three strategies and six repetitions in each of two passes (774 slots per pass). The Phase 7 console reads the historical observations without executing a detector or an LLM. These are implemented milestones, not a declaration that all review, CI and integration gates have been closed.

## Run it locally

You will need **Python 3.11+** and a checkout containing the relevant implementation. The gateway and historical console are separate entrypoints; the default gateway does not require the evaluation databases.

```bash
git clone https://github.com/AndreaMagliulo/guardhop.git
cd guardhop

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

## Evaluation and historical console

The [evaluation protocol](docs/phase-6-final-evaluation-protocol.md) and
[reviewed-cohort results](docs/phase-6-reviewed-cohort-results.md) describe the
frozen dataset, real input-only experiment, metrics and limitations. On this
cohort, Robust attempted 38.46% fewer checks than Static. Policy omissions
were 174/174 eligible Naive slots and 0/174 Robust slots. The primary OFF
pass also showed lower Robust preflight p50/p95 than Static. These are
**descriptive results**, not independent holdout or end-to-end LLM safety
claims. The ON pass measures whole-run CPU/RSS; it does not establish
per-strategy resource savings.

The separate historical console has four views: Overview, Performance,
Pipeline Inspector and Guided Demo. It replays recorded cases and decisions,
not live security checks. The [dashboard guide](docs/phase-7-dashboard-evidence.md)
explains the evidence, local Python launch and reading of the metrics.

For Docker, follow the [historical console guide](docs/phase-7-docker-demo.md)
first. It requires the approved, verified P127B evidence files in the exact
local directories described there. They are intentionally not in Git or the
Docker image. Keep the databases closed; use the approved archive and verify
its checksum rather than generating replacement data. With those inputs in
place, a free loopback port 8001 and Docker running:

```bash
docker compose -p guardhop-phase7-demo -f compose.demo.yaml up --build --wait
```

Open <http://127.0.0.1:8001/demo>. Stop the console with:

```bash
docker compose -p guardhop-phase7-demo -f compose.demo.yaml down
```

The console is local-only, with read-only evidence mounts; no provider API
key is required. The healthcheck confirms the configured complete OFF snapshot,
not the availability of every resource artifact. Before a presentation, also
check that Performance shows verified Monitor OFF latency and the separate ON
resource panel. Missing resource evidence is not zero CPU or RAM. Builds use
existing dependency ranges; the launch was validated on Apple Silicon, not
established as a byte-identical build on all platforms.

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
  evaluation/         Datasets, strategies, benchmark, audit, metrics and historical console
tests/                Automated tests
docs/                 Architecture and team workflow
```

See [the Phase 5 architecture snapshot](docs/architecture.md), [internal guard-execution harness](docs/guard-execution-harness.md), [Fase 2 laboratory](docs/phase-2-learning-lab.md), [development workflow](docs/development-workflow.md) and [related work](docs/related-work.md). Tasks are tracked in [GitHub Issues](../../issues). Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening your first pull request.

## Team and contributors

GuardHop is a collaborative SAPD project developed by:

- [AndreaMagliulo](https://github.com/AndreaMagliulo)
- [ale-L1](https://github.com/ale-L1)
- [Lara848](https://github.com/Lara848)
- [giovannig003](https://github.com/giovannig003)

The team contributed through collaborative design, development and review
activities, including the review of synthetic evaluation cases and pairs.

## Team workflow

We use short task branches, pull requests and Mob Programming sessions.
The [team workflow](docs/development-workflow.md) explains how we work, and the
[maintainer guide](docs/maintainer-guide.md) describes the initial coordination.

## Next steps

- Agree the scoped preflight conclusion with the team and complete the code review, GitHub Actions and teammate PR review before integration.
- Prepare the final report and presentation using the audited evidence and the local historical demo.
- A separate end-to-end generative comparison, independent holdout evaluation, detector calibration, authenticated document provenance and production hardening remain outside the demonstrated evaluation scope.

---

*University research prototype. Please use synthetic test data, and never commit API keys or private information.*
