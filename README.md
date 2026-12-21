# GuardHop

**Policy-governed adaptive security routing for LLM applications**

Politecnico di Bari | Software Architecture and Pattern Design | Academic Year 2026/2027

Alessandra Liddi, Andrea Magliulo, Giovanni Grimaldi, Lara Maggiulli

GuardHop is a university research prototype. It studies how to select security checks for LLM requests without allowing a router to skip mandatory controls. The application is a modular Python gateway with an HTTP client-server boundary.

See the [documentation index](docs/README.md) for architecture decisions, evaluation results and the Docker demo.

## Project structure

- `src/guardhop/`: application, security pipeline, provider adapters and evaluation console.
- `tests/`: automated tests, including earlier regression tests.
- `data/phase6/`: synthetic evaluation cases and frozen review metadata.
- `Dockerfile`, `compose.yaml` and `compose.demo.yaml`: local deployment.

This code package is based on the integrated project commit `f38f88ab96bca84b60cd3d193a915e5879219a5b`. The [full repository](https://github.com/AndreaMagliulo/guardhop) retains the development history, pull requests, CI workflows, architecture decisions and scientific documentation. Access to the private repository requires permission. For the original experiment and its complete pinned sources, use that commit rather than this reduced package.

## Run the default gateway

From the extracted package root, with Docker running:

```bash
docker compose up --build -d
```

Open <http://127.0.0.1:8000/docs> for the interactive API documentation. The default gateway simulates routes and returns mock chat responses. No API key, model download or historical evidence is required. Stop it with `docker compose down`.

Alternatively, use Python 3.11 or newer in a virtual environment:

```bash
python -m pip install -e ".[dev]"
python -m uvicorn guardhop.main:app --host 127.0.0.1 --port 8000
```

Keep `GUARDHOP_PROVIDER` unset or set to `mock`. Do not load provider credentials for the default launch.

Try `POST /simulate` with:

```json
{
  "prompt": "Summarize this document",
  "external_document": "A fictional note about software testing.",
  "mode": "robust"
}
```

Change the mode to `static` or `naive` to compare routing plans. Simulation does not execute guards or call an LLM.

## Protected runtime

The optional protected path follows this order:

```text
Request -> Router -> Safety Floor -> Input checks
                                        |
                                 Only if allowed
                                        v
                                LLM -> Output check -> Response
```

The router proposes checks, the policy adds mandatory checks, and the executor blocks if a selected check is missing or does not pass. The real input guards are Wolf ONNX for prompt injection and a limited pattern-based privacy guard. The output checker must approve the generated candidate before release.

Qwen3 through Ollama is the primary local generation provider. Gemini is an explicitly selected alternative, not an automatic fallback. See the [protected runtime guide](https://github.com/AndreaMagliulo/guardhop/blob/f38f88ab96bca84b60cd3d193a915e5879219a5b/docs/phase-5-protected-runtime.md) for model installation, pinned revisions and real smoke-test commands. The provider is configured on the server using `GUARDHOP_PROVIDER`; the obsolete `GUARDHOP_LLM_BACKEND` setting is not used. Do not send sensitive data or expose the prototype publicly.

## Experiment

The final input-only comparison used 43 reviewed synthetic cases, three strategies and six repetitions in each of two passes (1,548 recorded slots in total).

| Monitor OFF | Static Full | Naive Adaptive | Robust Adaptive |
| --- | ---: | ---: | ---: |
| Attempted checks | 390 | 114 | 240 |
| Policy omissions (of 174 eligible slots) | 0 | 174 | 0 |
| Preflight p50 (ms) | 10.68 | 0.36 | 10.10 |
| Preflight p95 (ms) | 20.37 | 0.88 | 18.56 |

Static selects all registered guards; Naive follows the router; Robust adds the independent mandatory policy. Robust attempted 38.46% fewer checks than Static. Preflight latency was 5.40% lower at p50 and 8.89% lower at p95. These are descriptive results for the reviewed cohort, not an independent holdout or an end-to-end LLM benchmark. A policy omission is not proof of a successful attack. CPU and memory were measured separately for the whole interleaved workload.

The [evaluation protocol](https://github.com/AndreaMagliulo/guardhop/blob/f38f88ab96bca84b60cd3d193a915e5879219a5b/docs/phase-6-final-evaluation-protocol.md) and [full results](https://github.com/AndreaMagliulo/guardhop/blob/f38f88ab96bca84b60cd3d193a915e5879219a5b/docs/phase-6-reviewed-cohort-results.md) describe the method and limitations. The frozen review JSON refers to documents kept at the original commit.

## Historical console

The console provides Overview, Performance, Pipeline Inspector and Guided Demo. It reads recorded experiments; it does not run detectors or generate text.

The historical console requires approved copies of the original closed run directories, which are **not included** in this code package or Docker image. Follow the [Docker demo guide](https://github.com/AndreaMagliulo/guardhop/blob/f38f88ab96bca84b60cd3d193a915e5879219a5b/docs/phase-7-docker-demo.md) and [evidence guide](https://github.com/AndreaMagliulo/guardhop/blob/f38f88ab96bca84b60cd3d193a915e5879219a5b/docs/phase-7-dashboard-evidence.md) to restore the original files below `local-results/measurements/phase6/`. Do not create mock results or overwrite evidence.

With the approved OFF and ON evidence present:

```bash
docker compose -p guardhop-phase7-demo -f compose.demo.yaml up --build --wait
```

Open <http://127.0.0.1:8001/demo>. Check Performance for the separate ON resource panel; the healthcheck verifies the OFF snapshot, not the companion ON files. Stop with `docker compose -p guardhop-phase7-demo -f compose.demo.yaml down`. The console uses a non-root image, read-only mounts and a loopback port. Its Docker launch was tested on Apple Silicon.

## Tests and limits

Run the offline suite in the default mock configuration:

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
```

The original integration commit passed GitHub Actions on Python 3.11 and 3.12 (889 passed, 6 skipped per version), and the default Docker health check. These are historical integration results; the reduced delivery tree needs its own test run. The Docker smoke does not verify protected inference.

The content guard is not installed. A route requiring it is blocked. Document presence is derived by the server, but actual origin is not authenticated. The detector threshold and privacy/output patterns have not been independently validated. A passed input-only check does not authorize an LLM call. This is a local academic prototype, not a production security product.

Use synthetic data. Never include API keys, personal information, raw review sheets, local model caches or private experiment databases in the submission.
