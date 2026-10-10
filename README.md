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

The planned request flow looks like this:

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

**Early prototype — routing simulation only.**

At the moment, the API can show which checks a simple mock router proposes and how the policy engine changes that selection. It does **not** run real guardrails, send requests to an LLM or provide actual security protection yet.

We plan to integrate existing security models (possibly through Hugging Face) and try a local LLM via Ollama or an external Gemini API adapter later. Those choices are not final.

## Run it locally

You will need **Python 3.11+**.

```bash
git clone https://github.com/AndreaMagliulo/guardhop.git
cd guardhop

python -m pip install -e ".[dev]"
uvicorn guardhop.main:app --reload
```

The interactive API is available at **http://127.0.0.1:8000/docs**.

You can also start it with Docker:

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

The Safety Floor demonstration rule is kept in
[`security_policies.yaml`](src/guardhop/safety_floor/security_policies.yaml).
The file is validated when the simulator processes a request; invalid
configurations cause an error rather than silently disabling a required check.
This is a **simulator rule**, not proof that a real security detector ran.

To run the tests:

```bash
python -m pytest
```

## Project structure

```text
src/guardhop/
  main.py             FastAPI entrypoint
  core/               Data models and simulation pipeline
  router/             Risk assessment and route proposal
  safety_floor/       Policy rules and route validation
  guards/             Planned detectors and execution
  llm/                Planned Ollama / Gemini adapter
  output_check/       Planned response checks
  evaluation/         Planned telemetry and benchmarks
tests/                Automated tests
docs/                 Architecture and team workflow
```

See [the architecture notes](docs/architecture.md), [development workflow](docs/development-workflow.md) and [related work](docs/related-work.md). Tasks are tracked in [GitHub Issues](../../issues). Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening your first pull request.

## Team workflow

We use short task branches, pull requests and Mob Programming sessions.
The [team workflow](docs/development-workflow.md) explains how we work, and the
[maintainer guide](docs/maintainer-guide.md) describes the initial coordination.

## Next steps

- Add a clearly marked mock `/v1/chat` API on top of the shared contracts.
- Integrate the first real security checks and define their failure behavior.
- Build a small, labeled set of normal and adversarial requests.
- Compare the three approaches using routing errors, security outcomes and latency.

This README will evolve as the project takes shape.

---

*University research prototype. Please use synthetic test data, and never commit API keys or private information.*
