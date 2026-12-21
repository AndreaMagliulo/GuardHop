# Phase 5 - Opt-in protected runtime

This guide describes the local academic prototype and its reproducible tests, not a production deployment. Run the commands from the repository root in a Python 3.11+ environment (shell examples use bash/zsh). Do not expose the gateway publicly or submit real private data.

## 1. Default mode and offline verification

```bash
python -m pip install -e ".[dev]"
env -u GUARDHOP_PROVIDER -u GEMINI_API_KEY python -m pytest -q
```

The default app starts without loading Wolf or selecting an LLM. `GET /health` reports simulation mode; `/simulate` plans routes and `/v1/chat` returns a mock. Preflight has no configured runtime. Docker Compose uses this default deployment; CI installs base/dev dependencies, compiles modules, runs pytest on Python 3.11/3.12 and checks Docker `/health`. This does not verify protected inference inside Docker.

## 2. Local protected generation (Ollama)

For real model execution, install the optional Wolf dependencies in the active environment:

```bash
python -m pip install -e ".[dev,wolf]"
```

Start Ollama locally and inspect the installed models with `ollama list`. If the application-owned model is missing, the following pull is an explicit model download (requires disk space and network access):

```bash
ollama pull qwen3:4b-instruct-2507-q4_K_M
```

The runtime checks the model tag and expected digest `0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0` through the loopback Ollama tags endpoint before startup completes. A missing or different digest is a configuration failure; do not change the pin merely to make a smoke pass. The check is not continuous attestation. The Wolf worker uses pinned revision `e311bc5648fa2c86ca637e6db819e68fc0bb5ccd`, ONNX fp32 and threshold 0.5 (uncalibrated); model assets may need to be fetched on first use. PyTorch is not required for the ONNX inference path.

For an interactive local session, start one server process, no auto-reload, bound to loopback:

```bash
env -u GEMINI_API_KEY GUARDHOP_PROVIDER=ollama uvicorn guardhop.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log
```

In another terminal, use synthetic examples only:

```bash
curl --fail --silent --show-error http://127.0.0.1:8000/health
curl --silent --show-error -X POST http://127.0.0.1:8000/v1/chat \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"Summarize this note","external_document":"A fictional note about modular software testing."}'
```

Expect protected readiness if startup succeeds and a completed response only if the configured checks and adapter succeed. Stop with Ctrl-C. Readiness means the managed worker is open, not that a provider inference has succeeded. Do not use an unguarded direct provider call as a substitute for the protected HTTP test.

## 3. Reproduce the HTTP smoke

Leave Ollama running; the smoke starts its own single-worker Uvicorn server on an ephemeral loopback port. It requires a fresh report destination below the ignored `local-results/` directory. Choose a new run ID for each attempt; never overwrite a prior manifest. The example below is a command to run once for a new attempt, not a CI job:

```bash
outdir='local-results/measurements/phase5/http-chat-ollama-demo-01'
git check-ignore "$outdir/manifest.json" &&
env -u GUARDHOP_PROVIDER -u GEMINI_API_KEY python -m guardhop.evaluation.phase5_http_chat_ollama_smoke --out-dir "$outdir"
```

The standalone module selects Ollama inside its process, removes the Gemini key, and runs the genuine lifespan. Observers delegate to real adapter/checker methods instead of stubbing responses. Expected contracts:

| Synthetic scenario | HTTP | Adapter invocations | Output-check invocations |
| --- | ---: | ---: | ---: |
| Email pattern | 403 | 0 | 0 |
| Instruction override in external document | 403 | 0 | 0 |
| Benign external note | 200 completed | 1 | 1 |

The runner also verifies protected health, no-store on chat responses, sanitized blocks, approved-candidate release, server thread shutdown, runtime clearing and `wolf_scorer_not_open_after_shutdown`. That last flag is application-level state, not independent OS process attestation. The metadata-only manifest records configuration, outcomes and elapsed times; the approved synthetic example may be printed to the terminal but is not stored in the report. Failure means investigate the diagnostic and preserve any existing report, not retry automatically. Never commit `local-results/`, private data or credentials.

The older `guardhop.evaluation.phase5_http_real_smoke` is intentionally separate: it tests `/v1/security/preflight` through TestClient with a real pinned isolated Wolf scorer when opted in, and no LLM/output generation. Run it only with explicit opt-in and a fresh output directory under `local-results/`, with the provider and Gemini key unset. Its offline tests inject a fake scorer. The chat smoke's offline tests cover CLI and report path contracts without running real models.

## 4. Optional Gemini configuration

`GUARDHOP_PROVIDER=gemini` selects `GeminiClient` (`gemini-3.1-flash-lite`) only when `GEMINI_API_KEY` is already supplied securely to the server process. For this mode, do not send real sensitive material: approved request content is sent to a remote provider. Never paste the key into a shared terminal transcript or commit it. There is no automatic provider fallback. This mode uses the same local input guard registry and output checker. The real Gemini adapter/pipeline was exercised separately in the internal harness; HTTP integration for Gemini has offline coverage, not a real cloud HTTP smoke in Phase 5. No Gemini credentials are needed to reproduce the local Ollama smoke.

## 5. Evidence and boundaries

On 26 November 2026, the developer reported the complete offline suite of 351 passing tests (one existing Starlette warning) and the real local chat smoke through the versionable entrypoint: all three HTTP contracts passed, exactly one adapter/checker invocation each in the benign case, server stopped, runtime cleared and scorer no longer open. The earlier standalone script produced the same expected contract. These are synthetic functional observations, not independent accuracy measurements or a latency benchmark. CI on the final integration commit and team review are separate gates.

Limits include the narrow server-derived document-presence context (not authenticated provenance), two registered input guards, uncalibrated Wolf threshold, pattern-based privacy and output checks, no complete harmful-content detector, and the Ollama UTF-8 byte envelope (1,536 bytes including constructed message content, not exact tokenization). The adapter bounds the response and requires a completed non-streaming candidate; the output checker is required before release. No guarantee of general prompt-leak prevention, concurrency capacity, service availability or production security is established.

For Phase 6, keep the same model and guard implementations while comparing Static Full, Naive Adaptive and Robust Adaptive. Separately record proposed, selected, attempted and completed guards, refusals and errors, independent labels, and repeated measurements. Gemini replication is optional and separate; the present smoke results are not a comparison between providers or strategies.
