# Phase 4A — Lara / Windows 8 GB: Wolf Small edge variant study

## Scientific question

On the Dell XPS 9315 (Windows, Intel i7-1250U, 8 GB RAM), is the pinned Wolf Defender Small ONNX INT8/INT4 artifact technically viable on CPU, and what does it change in model-file footprint, latency and prediction agreement versus the pinned FP32 graph on the *same* 40 train-derived examples?

This is a **deployment feasibility and model-parity** experiment, not a ground-truth prompt-injection benchmark. The Deepset dataset may overlap Wolf Defender training. Neither a good agreement rate nor a small model file proves security, peak RAM savings or output quality. The real public GuardHop pipeline is still a mock; no SecurityGuard is integrated.

## Fixed design

- Git branch `feat/phase4a-wolf-probe`; record exact HEAD after pulling, and never merge from this study.
- Wolf model ID `patronus-studio/wolf-defender-prompt-injection-small` revision `e311bc5648fa2c86ca637e6db819e68fc0bb5ccd`.
- FP32: `onnx/onnx_fp32/model.onnx` (~563 MB).
- Edge: `onnx/int8_int4_embeddings/model.onnx` (~96 MB, upstream estimated; exact bytes taken from each downloaded graph).
- Keep `CPUExecutionProvider`, `--threads 2`, `--limit 40`, fixed input pilot and same local PC/environment.
- Do not use the publisher's `upstream-test.jsonl` for tuning.
- Avoid replacing existing raw review CSVs; report only aggregated, metadata-only experiment results.

## Run on PowerShell

First check clean Git state and available memory/disk; skip downloading if free RAM is insufficient, rather than forcing a weak machine. Run each command **only after the previous checkpoint succeeds**. Record full command outputs and tracebacks, but no input texts or tokens. Please refer to the tailored Lara Word guide (2026-11-08) for exact commands and a fillable decision sheet.

The new probe accepts `--variant fp32` (legacy default) or `--variant edge-int8-int4`. The edge path is in an allowlist, uses pinned model revision and downloads only selected ONNX graph + tokenizer/config. It records `model_variant` and model artifact bytes, but does NOT measure peak RAM.

The script `python -m guardhop.evaluation.compare_wolf_variants` reads two train-only reports and fails if model revision, dataset SHA, hardware, thread count, label mapping or case IDs disagree. It reports prediction disagreements by case ID, model-file size reduction and per-case median time ratio without copying raw prompt text.

For honest performance, repeat the two runs in separate `--out-dir` folders. Do not interpret single-run differences caused by caching, power saving or first-run warmup as statistically established speedups.

## Scientific handling

- Passing Pytest means *software sanity*, not classifier quality.
- FP32 vs edge agreement means *parity*, not correctness.
- If INT4 operators fail in ONNX Runtime, this is a concrete compatibility finding. Record exact runtime versions, error and checkpoint; do not force unsupported GPU providers.
- If model load causes memory pressure, stop and record rather than silently adjusting experimental conditions.
- Test suite remains non-networked; actual model load occurs only when the user explicitly invokes the CLI.
- The two previously disputed upstream labels (00038, 00043) are still not adjudicated. Their raw texts and the 40 blind review sheets must not be included in this PR.
