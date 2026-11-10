# Phase 4B - Real guard adapters in the internal harness (draft milestone)

**Scope:** This is an engineering integration, not a validated prompt-injection defense or production gateway. Phase 4 remains IN PROGRESS pending independent evaluation, runtime/process timeout work, and peer review. No experiments are assigned to teammates while the full project is being developed.

## Implemented

- `WolfOnnxScorer.load(revision=<full SHA>, variant="fp32", threads=2)` explicitly downloads the pinned Wolf Defender Small v2 ONNX graph and tokenizer, loads a reusable **CPU-only** session, then evaluates text without silent truncation. For inputs longer than 2048 tokens, a compatible fast tokenizer must yield overlapping 2048-token windows (64-token overlap) with a verifiable mapping. The scorer runs **every** window (up to a configured 32-window cap) and retains the largest uncalibrated injection score; unsupported overflow behavior fails closed. Imports and default CI do not download weights or require optional ML packages. The pinned starting model SHA is `e311bc5648fa2c86ca637e6db819e68fc0bb5ccd` as observed on the Mac M5.
- `WolfInjectionGuard` implements `SecurityGuard` with a preloaded scorer. It scans the untrusted prompt and, when supplied, untrusted external document separately; a signal at the **diagnostic**, uncalibrated threshold blocks. Any bad score, missing runtime, inference error or too-long input returns `ERROR`; existing `GuardExecutor` blocks on all non-PASS verdicts.
- `PatternPrivacyGuard` implements a **limited, deterministic** second guard detecting email-like strings and explicit API-key assignments. The patterns are deliberately incomplete and can false-positive. This is not an independently evaluated PII detector.
- `build_phase4b_executor` creates only the two enabled guards for the **internal test harness**. A requested `content` guard is unavailable and must block, never silently pass.
- `IsolatedWolfScorer` is the **preferred opt-in CPU runtime boundary**: a reusable `multiprocessing.spawn` worker loads one pinned ONNX model, sends metadata-only scores through a pipe, enforces an explicit inference deadline, and terminates/kills the child after a hard timeout. The worker must be created at trusted startup and closed explicitly; a timed-out worker cannot be silently reused.
- Local/offline tests cover injection/benign signal, error and non-finite scores, external document, missing guards, blocked execution, process spawn, worker failure and hard timeout (mock worker; no HF download).

## Safety boundaries and non-goals

- `/simulate` remains route planning only. `/v1/chat` remains a mock. This branch does not enable a public endpoint, real LLM provider or output guard.
- `TrustedContext` must be assigned by the server integration from actual acquisition provenance. **Client text or request fields alone do not authenticate provenance.** This bridge does not yet exist.
- The synchronous `WolfOnnxScorer` alone does not provide hard termination. The opt-in `IsolatedWolfScorer` introduces an explicit killable child process and per-call hard deadline, but the real ONNX worker has **not yet been tested end-to-end on Mac/Windows**, and worker lifecycle/resource limits, backpressure and supervision are not yet production-hardened. `asyncio.to_thread` can still run momentarily after caller cancellation, though the isolated scorer eventually kills the child on its own configured timeout. Keep the subprocess inference deadline strictly below `GuardExecutor` timeout.
- The ONNX per-window token limit is 2048. A conservative **fast-tokenizer overflow** path processes windows with 64-token overlap, capped at 32 windows. It fails closed when the overflow mapping is missing or a document exceeds the cap. This procedure and the max-score aggregation are **not equivalent to the producer's normalized Smooth-Max scoring**; actual pinned tokenizer/model runtime tests and load/latency limits remain pending.
- The `0.5` threshold and softmax outputs are **uncalibrated**, not true risk probabilities. The Deepset source appeared in Wolf Defender training sources; **do not** report independent accuracy on it. Keep reserved publisher test sealed. Do not silently change source labels.
- The `privacy` regex guard is a meaningful executable baseline, not a universal privacy safeguard. A missing content guard or model adapter must not be represented as completed.
- Each commit has the three requested co-author trailers, which are attribution metadata, not proof of actual peer review.

## Completion gate for Phase 4

1. Independent feedback/review of the 40 train-only labels (can be performed after software is completed per updated user plan; label review is not evidence of independent accuracy).
2. Verify the killable process boundary and fast-tokenizer overlapping windows with **actual** pinned ONNX inference on Mac/Windows, confirm 32-window resource limits and explicit shutdown under memory pressure. Fake-worker/tokenizer tests alone are not runtime validation.
3. Reproducible validation using independent, legal-to-use data without model-training overlap, or explicitly report that independent efficacy is not verified.
4. Stable internal integration and fail-closed tests, including missing optional guards, error, timeout, and no model invocation after denial.
5. Peer review of stacked PR #24 (dataset), #25 (diagnostic/model), #26 (this adapter) followed by human-approved merges in order; no direct push to main.

**At closure only:** create the shared didactic Word document for Phase 4, detailed but accessible, separating architectural implementation from model quality/limitations. Then continue Phase 5. All hardware-specific group exercise guides are postponed until the complete project (Phases 4-7) and bug-fix pass.

## Mac M5 checkpoint — real pinned Wolf under GuardExecutor

The offline CI exercises contract behavior with fakes. To additionally exercise
**actual cached/downloaded ONNX weights** on the Mac M5, run from the repo root:

```zsh
git pull --ff-only
python -m pytest -q
python -m guardhop.evaluation.phase4b_runtime_smoke
git status --short
```

This uses an importable `python -m` entrypoint because the
`multiprocessing.spawn` child cannot safely start from a standard-input
heredoc. It starts a pinned CPU-only Wolf worker, executes five small **synthetic
cases** through the real internal router, policy, privacy guard, injection guard
and executor, then closes the worker. It saves a **metadata-only** JSON manifest
under gitignored
`local-results/measurements/phase4b/isolated-wolf-real-smoke/manifest.json`.
The manifest is intentionally protected from accidental overwrite; choose
a new `--out-dir` inside `local-results/` for a repeat run.

Passing contract invariants means mandatory injection checks were actually
attempted for external-document cases, a synthetic email pattern blocked,
the missing content guard failed closed, and **no LLM was invoked**. It does
not imply that Wolf correctly detected the synthetic injection case, nor
does it measure independent accuracy. Report the model verdicts as observations.

The **optional** `--include-long` case is separate and is not part of the
first checkpoint. It exercises the fast-tokenizer overflowing-window path
with a repeated synthetic note (not the publisher's sealed test data).
Real tokenizer and ONNX behavior on Mac remain unverified until the user's
terminal output is inspected; CI does not download weights.

The internal harness constructs `TrustedContext` for synthetic cases only:
it does not prove that a public HTTP integration authenticates provenance.
The HTTP endpoints remain simulation/mock.
