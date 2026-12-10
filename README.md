# GuardHop

**An experimental security gateway for LLM applications.**

Software Architecture and Pattern Design (SAPD) | Politecnico di Bari | A.Y. 2026/27

GuardHop studies how a gateway can choose security checks for an LLM request without letting the router skip required checks. It is a university research prototype, not a production security product.

## How it works

GuardHop is a modular Python application built with FastAPI. It separates the router, the policy, the security checks and the LLM adapters.

```text
Request -> Router -> Safety Floor -> Input checks
                                        |
                              Only if allowed
                                        v
                                LLM -> Output check -> Response
```

The router suggests checks. The Safety Floor validates the suggestion against the server's security rules. A failed or missing required check blocks the request. This flow applies to the explicitly configured protected runtime, not the default simulator.

The experiment compares three strategies:

| Strategy | How it works |
| --- | --- |
| Static Full | Select all available checks. |
| Naive Adaptive | Follow the router's suggestion. |
| Robust Adaptive | Check the suggestion against the required security rules. |

## Try the gateway

The default gateway works without an API key, model download or measurement database. It plans routes and returns mock responses. It does not execute real guards or call an LLM in this mode.

Use a checkout that includes the implementation described here. While the repository is private, access requires permission.

### With Docker

Clone the repository, open its root directory and start Docker:

```bash
git clone https://github.com/AndreaMagliulo/guardhop.git
cd guardhop
docker compose up --build -d
```

Open <http://127.0.0.1:8000/docs> to try the API. Stop the gateway with `docker compose down`.

### With Python

Use Python 3.11 or newer in a virtual environment. From the repository root, run:

```bash
python -m pip install -e ".[dev]"
python -m uvicorn guardhop.main:app --host 127.0.0.1 --port 8000
```

For this default mock launch, make sure `GUARDHOP_PROVIDER` is unset or set to `mock`. Do not load provider credentials. Stop the server with Ctrl+C.

### Compare routing plans

Send this JSON to `POST /simulate` in the API docs:

```json
{
  "prompt": "Summarize this document",
  "external_document": "Example text from an external source.",
  "mode": "robust"
}
```

Try `static`, `naive` and `robust`. Compare the proposed and selected checks. These are routing plans, not proof that an attack was blocked.

## Experimental results

The final input-only experiment used real injection and privacy guards on 43 reviewed synthetic cases, with three strategies and six repetitions in each of two passes. It recorded 1,548 trial slots.

| Result from the monitor-free pass | Static | Naive | Robust |
| --- | ---: | ---: | ---: |
| Checks attempted | 390 | 114 | 240 |
| Trials missing a required policy check (of 174 eligible trials) | 0 | 174 | 0 |
| Preflight p50 (ms) | 10.68 | 0.36 | 10.10 |
| Preflight p95 (ms) | 20.37 | 0.88 | 18.56 |

Robust attempted 38.46% fewer checks than Static. Its preflight latency was 5.40% lower at p50 and 8.89% lower at p95. Naive was faster but missed required checks. A policy omission is not proof of a successful attack.

These results describe the reviewed cohort, not an independent holdout or end-to-end LLM evaluation. CPU and memory were measured in a separate monitored pass for the whole workload, not for individual strategies.

Read the [evaluation protocol](docs/phase-6-final-evaluation-protocol.md) and [full results](docs/phase-6-reviewed-cohort-results.md) for the method, exact values and limits.

## Historical dashboard and guided demo

The console has four views: Overview, Performance, Pipeline Inspector and Guided Demo. It reads recorded experiments; it does not run new guards or call an LLM.

**The historical demo needs approved copies of the original evidence files.** They are not included in Git or the Docker image. A fresh clone alone can run the gateway, but not this historical demo. Follow the [Docker demo guide](docs/phase-7-docker-demo.md) before starting it.

With the evidence in place and Docker running:

```bash
docker compose -p guardhop-phase7-demo -f compose.demo.yaml up --build --wait
```

Open <http://127.0.0.1:8001/demo>. Stop it with `docker compose -p guardhop-phase7-demo -f compose.demo.yaml down`.

No provider API key is needed. The console is local-only and reads the evidence through read-only mounts. Its Docker launch was tested on Apple Silicon. See the [dashboard guide](docs/phase-7-dashboard-evidence.md) for the Python launch and data checks.

## Protected runtime and limits

The optional protected runtime uses Wolf ONNX for injection checks, a pattern-based privacy guard, an LLM adapter and a limited pattern-based output checker. Qwen3 through Ollama is the primary generation backend; Gemini is an explicitly selected alternative, not a fallback. Follow the [runtime guide](docs/phase-5-protected-runtime.md) before enabling a provider.

- `/simulate` only plans routes. `/v1/chat` is mock by default; `/v1/security/preflight` runs input checks only with a configured security runtime.
- The content guard is not installed. If a route requires it, the request is blocked.
- The server checks whether a document is present; it does not authenticate where the document came from.
- The detector threshold and privacy/output patterns have not been independently validated.
- The default Docker and CI smoke tests do not run a real LLM or the Wolf detector. The protected runtime and console are not intended for public deployment.

The [documentation index](docs/README.md) explains the architecture, evaluation and historical development records. Review and integration of the final milestones are separate from implementation.

## Tests and contributions

Use the default mock configuration and run the offline suite:

```bash
python -m pytest -q
```

GitHub Actions checks Python 3.11, Python 3.12 and the default Docker gateway. See [Contributing](CONTRIBUTING.md) for the workflow and security rules.

## Team

GuardHop is a collaborative SAPD project developed by [AndreaMagliulo](https://github.com/AndreaMagliulo), [ale-L1](https://github.com/ale-L1), [Lara848](https://github.com/Lara848) and [giovannig003](https://github.com/giovannig003). The team contributed to design, development and review, including the review of synthetic evaluation cases and pairs.

Please use synthetic test data. Never commit API keys, personal information or private evidence.
