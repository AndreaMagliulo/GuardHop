# Phase 4B - Real guard adapters in the internal harness (draft milestone)

**Scope:** This is an engineering integration, not a validated prompt-injection defense or production gateway. Phase 4 remains IN PROGRESS pending independent evaluation, runtime/process timeout work, and peer review. No experiments are assigned to teammates while the full project is being developed.

## Implemented

- `WolfOnnxScorer.load(revision=<full SHA>, variant="fp32", threads=2)` explicitly downloads the pinned Wolf Defender Small v2 ONNX graph and tokenizer, loads a reusable **CPU-only** session, then evaluates text without silent truncation. Imports and default CI do not download weights or require optional ML packages. The pinned starting model SHA is `e311bc5648fa2c86ca637e6db819e68fc0bb5ccd` as observed on the Mac M5.
- `WolfInjectionGuard` implements `SecurityGuard` with a preloaded scorer. It scans the untrusted prompt and, when supplied, untrusted external document separately; a signal at the **diagnostic**, uncalibrated threshold blocks. Any bad score, missing runtime, inference error or too-long input returns `ERROR`; existing `GuardExecutor` blocks on all non-PASS verdicts.
- `PatternPrivacyGuard` implements a **limited, deterministic** second guard detecting email-like strings and explicit API-key assignments. The patterns are deliberately incomplete and can false-positive. This is not an independently evaluated PII detector.
- `build_phase4b_executor` creates only the two enabled guards for the **internal test harness**. A requested `content` guard is unavailable and must block, never silently pass.
- Local/offline tests cover injection/benign signal, error and non-finite scores, external document, missing guards, blocked execution, and simulated model-call ordering.

## Safety boundaries and non-goals

- `/simulate` remains route planning only. `/v1/chat` remains a mock. This branch does not enable a public endpoint, real LLM provider or output guard.
- `TrustedContext` must be assigned by the server integration from actual acquisition provenance. **Client text or request fields alone do not authenticate provenance.** This bridge does not yet exist.
- `asyncio.to_thread` prevents blocking the event loop but **does not terminate a blocking ONNX inference** if `GuardExecutor.wait_for()` expires. Requests fail closed, but the worker thread can continue running. A killable subprocess/worker boundary with health checks and memory limits is required before exposing the detector to untrusted traffic.
- The exact ONNX token limit is 2048. Long texts are **rejected**, not silently truncated; supported sliding windows/aggregation and maximum document policy are pending.
- The `0.5` threshold and softmax outputs are **uncalibrated**, not true risk probabilities. The Deepset source appeared in Wolf Defender training sources; **do not** report independent accuracy on it. Keep reserved publisher test sealed. Do not silently change source labels.
- The `privacy` regex guard is a meaningful executable baseline, not a universal privacy safeguard. A missing content guard or model adapter must not be represented as completed.
- Each commit has the three requested co-author trailers, which are attribution metadata, not proof of actual peer review.

## Completion gate for Phase 4

1. Independent feedback/review of the 40 train-only labels (can be performed after software is completed per updated user plan; label review is not evidence of independent accuracy).
2. Terminating hard deadlines for model inference (worker process rather than background thread), safe CPU/RAM behavior, long-input windowing with tests.
3. Reproducible validation using independent, legal-to-use data without model-training overlap, or explicitly report that independent efficacy is not verified.
4. Stable internal integration and fail-closed tests, including missing optional guards, error, timeout, and no model invocation after denial.
5. Peer review of stacked PR #24 (dataset), #25 (diagnostic/model), #26 (this adapter) followed by human-approved merges in order; no direct push to main.

**At closure only:** create the shared didactic Word document for Phase 4, detailed but accessible, separating architectural implementation from model quality/limitations. Then continue Phase 5. All hardware-specific group exercise guides are postponed until the complete project (Phases 4-7) and bug-fix pass.
