# GuardHop

**Adversarially Robust AI Security Gateway** — Software Architecture and Pattern Design (SAPD), academic year 2026/27.

GuardHop is a university project about a specific question: **if a gateway dynamically chooses which security checks to run before an LLM request, can an attacker manipulate that choice and obtain a weaker security path?**

We want to compare three architectures:

- **Static:** always selects all available guards.
- **Naive adaptive:** the router selects guards without a separate enforcement step.
- **Robust adaptive:** the router proposes a route, but an independent policy component adds mandatory checks and prevents invalid routes.

The aim is to study the security/latency trade-off and the robustness of the *routing decision*, not to claim a new prompt-injection detector.

## Current status

**Early architecture prototype — simulation only.** The included router is a deliberately simple keyword heuristic. The endpoint calculates proposed and final routes; it **does not execute security detectors, call an LLM, or provide real protection**. It is intended to test interfaces and the routing-policy boundary before integrating actual Hugging Face guards and an optional Gemini API adapter.

## Architecture (initial proposal)

```text
Client -> FastAPI Gateway -> Risk/Route Proposal -> Policy/Route Validator
                                                       |
                                                       v
                                           Selected Security Guards
                                                       |
                                                       v
                                                 LLM Adapter
                                                       |
                                                       v
                                                Output Validation
```

Policy enforcement must be outside the router. Trusted metadata (such as the fact that a document is external) is established by the gateway integration, never accepted from text claiming to be trusted.

The later system will log both the proposed route and the route actually executed. On an unavailable mandatory guard, the production design must block or use a safe fallback instead of silently continuing.

## Try the simulation

Python 3.11+:

```bash
python -m pip install -e ".[dev]"
uvicorn guardhop.api:app --reload
```

Or with Docker (localhost only):

```bash
docker compose up --build
```

Open http://127.0.0.1:8000/docs or try:

```bash
curl -s -X POST http://127.0.0.1:8000/simulate \
  -H "Content-Type: application/json" \
  -d '{"prompt":"Summarize this document","external_document":"External text used for a routing test.","mode":"robust"}'
```

Change `mode` to `naive` or `static` and compare `proposed_guards` against `selected_guards`. **This is a routing simulation, not a test of actual prompt-injection prevention.**

Run the tests:

```bash
python -m pytest
```

## Repository guide

- `src/guardhop/`: initial FastAPI app, mock router and policy composition.
- `tests/`: automated checks for route selection and validation.
- `docs/architecture.md`: responsibilities, component interactions and quality trade-offs.
- `docs/threat-model.md`: attacker capabilities, trust boundaries and non-goals.
- `docs/evaluation.md`: baseline comparison and evaluation plan.
- `docs/related-work.md`: state-of-the-art starting points.
- `docs/decisions/`: Architecture Decision Records (ADRs).
- `CONTRIBUTING.md`: team workflow and review conventions.

## Scope for the first iteration

One gateway, one router, 2–3 security controls, one LLM adapter, controlled benign/adversarial test cases, and three comparable baselines. No fine-tuning, autonomous remediation or production deployment.

The project remains subject to the group's architecture review and the course tutor's feedback. Related research already addresses guardrail routing, adaptive cascades and router attacks; we do **not** claim those ideas individually are novel.

**Security note:** Do not send sensitive data or real secrets to the prototype. Never commit API keys; keep future Gemini/Hugging Face credentials in local environment variables or repository secrets.
