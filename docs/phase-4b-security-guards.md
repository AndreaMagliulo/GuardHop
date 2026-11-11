# Phase 4B - Real guard adapters in the internal harness (integrated milestone)

**Current status (2026-11-11): Phase 4 software milestone COMPLETED and merged into `main`.** This is an internal engineering integration, not a validated prompt-injection defense or production gateway. Independent detector efficacy and comparative benchmarks belong to Phase 6. No experiments are assigned to teammates while the full project is being developed.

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
- The synchronous `WolfOnnxScorer` alone does not provide hard termination. The opt-in `IsolatedWolfScorer` introduces an explicit killable child process and per-call hard deadline, and the real ONNX worker **has been smoke-tested end-to-end on the Mac M5** using five/six synthetic scenarios (including a long external note). Windows remains untested, and worker lifecycle/resource limits, backpressure and supervision are not production-hardened. `asyncio.to_thread` can still run momentarily after caller cancellation, though the isolated scorer eventually kills the child on its own configured timeout. Keep the subprocess inference deadline strictly below `GuardExecutor` timeout.
- The ONNX per-window token limit is 2048. A conservative **fast-tokenizer overflow** path processes windows with 64-token overlap, capped at 32 windows. It fails closed when the overflow mapping is missing or a document exceeds the cap. This procedure and the max-score aggregation are **not equivalent to the producer's normalized Smooth-Max scoring**; a Mac synthetic diagnostic measured 2763 tokens and two ONNX windows, while general load/latency limits and peak RAM remain unmeasured.
- The `0.5` threshold and softmax outputs are **uncalibrated**, not true risk probabilities. The Deepset source appeared in Wolf Defender training sources; **do not** report independent accuracy on it. Keep reserved publisher test sealed. Do not silently change source labels.
- The `privacy` regex guard is a meaningful executable baseline, not a universal privacy safeguard. A missing content guard or model adapter must not be represented as completed.
- Each commit has the three requested co-author trailers, which are attribution metadata, not proof of actual peer review.

## Phase 4 software-release gate versus later experiments

**Scope interpretation, pending human review:** The integrated GuardHop MVP
specification calls for a full pipeline with at least one real control first,
then **at least two distinct controls** for route comparisons. A third
`content` category is conditional on time and resources. Phase 4 implements
the components and proves internal engineering invariants; **it does not
establish independent security efficacy or public gateway protection**.

**Phase 4 software closure criteria and retained evidence:**

1. Keep pinned and reproducible model/data provenance, local-only reports,
   and the reserved publisher test untouched for any tuning.
2. Verify both real `injection` and privacy-pattern controls through the
   internal policy/executor path, including missing controls, malformed
   results, inconsistent trusted-context metadata, timeouts, long text,
   invalid tokenizer windows, and never calling a model after denial.
3. Confirm GitHub Actions Python 3.11 / Python 3.12 / Docker are green on
   the final head; verify the final phase branch on the Mac with a clean
   working tree. Preserve exact reported commit IDs and test evidence.
4. Document the limited email/API-key recognizer, the **uncalibrated Wolf
   threshold**, source/model training overlap, the direct-prompt/no-required
   guard policy rule, optional unimplemented `content` guard and limitations
   of artificial forced-timeout versus an in-flight ONNX termination.
5. Review stacked DRAFT PR **#24 → #25 → #26** for code, contracts,
   architecture and documentation. Request **Andrea's explicit approval**
   before any merge; no automatic or direct push to `main`.
6. **Only after approved integration:** produce the detailed,
   accessible theory/study Word document, marked with the final SHA and
   accurate implementation boundaries; then start Phase 5.

**Explicitly deferred; do not use as evidence of Phase 4 software failure
or claim that these activities have been performed:**

- The 40-case independent blind human-label review was prepared, **not
  completed**. Human reviewer tasks are postponed until after the whole
  project and bug-fix pass by team decision; preserve original local CSVs.
- A model-independent detection benchmark, calibration and comparative
  Static/Naive/Robust metrics belong to the planned Phase 6 evaluation.
  Publisher Deepset labels are not an independent accuracy test for Wolf.
- Real Windows cross-hardware benchmarking is postponed with the team's
  exercises, not a completed compatibility claim.
- Trusted acquisition/provenance integration, real LLM/output validation
  and any public protected API are Phase 5 tasks; `/simulate` remains a
  planner and `/v1/chat` remains a mock.
- The third `content` detector is **optional in the documented initial
  MVP**, not implicitly implemented. A route asking for it blocks.
- Full production process supervision, peak-RAM measurement and direct
  proof of killing an **already-running** ONNX inference are not established
  by the 1-microsecond forced timeout; maintain this as an explicit limit.

**Post-integration release verification (2026-11-11):** Andrea explicitly
authorized the assistant to review and merge without a separate teammate
approval. The assistant submitted `COMMENT` technical reviews (not independent
peer approvals), then merged PR #24 (`047bb48`), PR #25 (`9cde947`),
and PR #26 (`9c32fb7`) via merge commits, preserving their existing
`Co-authored-by` trailers. The PR branches were retargeted to `main` in
sequence; after integration, the **Git tree of `main` was identical to
Phase 4B head `472e434`**. Final `main` SHA:
`9c32fb71d8420d70a12538e4aaccd7e23ecb7afd`. GitHub Actions
`#43064190014` completed successfully on that SHA: **238 passed,
1 warning** on Python 3.11 and 3.12, plus **Docker API smoke PASS**.
The prior Mac M5 run was **238 passed, 1 warning** and clean at
`472e434`; no new Mac run on the merged SHA was required to infer
file-level equivalence. Formal teammate review was **waived by Andrea**,
not fabricated. This closes the SOFTWARE milestone only: the public
HTTP/LLM/output pipeline (Phase 5), independent efficacy evaluation
(Phase 6), real Windows hardware checks and human label review remain
separate, outstanding work.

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
Later Mac terminal output verified real tokenizer and ONNX behavior for specific synthetic cases. These are historical reproduction instructions, not a request to rerun completed experiments. CI does not download weights.

The internal harness constructs `TrustedContext` for synthetic cases only:
it does not prove that a public HTTP integration authenticates provenance.
The HTTP endpoints remain simulation/mock.

## Mac M5 follow-up: real tokenizer mapping and forced worker deadline

The first two local Mac M5 integration smokes reported
`runtime_contract_smoke_pass`, including the 6-case synthetic long-document
run (user's terminal evidence, 2026-11-11). This confirms the internal
route was executed, **not** how many 2048-token windows actually ran.

The next optional diagnostic is:

```zsh
git pull --ff-only
python -m pytest -q
python -m guardhop.evaluation.phase4b_runtime_limits
```

`phase4b_runtime_limits` deliberately uses the **same public/synthetic long
note text** as the six-case runtime smoke. It obtains a pinned fast tokenizer,
measures the untruncated token count, counts native overlapping ONNX windows
(`max_length=2048`, `stride=64`) and checks that all nonempty token offset
spans appear in at least one overflow window. This is a tokenizer **coverage
diagnostic**, not a security efficacy experiment.

In a fresh pinned ONNX child process, it then sends one long note with an
**artificial 1-microsecond inference deadline** and verifies that the
`IsolatedWolfScorer` closes its worker. The goal is to test process
termination after a forced deadline, *not* to measure ordinary latency or
guarantee that the worker had begun inference before termination. The tool
does not involve the public API, a real LLM or any dataset. An optional
post-startup process RSS snapshot uses `psutil` only if installed; that
snapshot is **not peak RAM**. All results are metadata-only under ignored
`local-results/measurements/phase4b/isolated-wolf-boundaries-01/`, and an
existing manifest cannot be overwritten.

Do not mark either experiment as passing before inspecting actual Mac output.
If native offsets or the forced deadline fail, preserve the local report,
investigate the implementation and do not advance Phase 4.

## Phase 4B routing/guard alignment and bounded scope

Security review of the internal pipeline found an observable **under-routing**
case: `PatternPrivacyGuard` would block an email-like literal but
`RuleBasedRiskProfiler` only suggested `privacy` for text describing
an "email address". A direct prompt containing a literal address without
those words could therefore bypass the otherwise registered privacy guard.

The routing hints now include an `email_literal` pattern. A regression
executes the full internal router → configured policy → PrivacyGuard path
on such a direct prompt and proves that the downstream fake LLM is not
invoked. This improves consistency for this one syntactic class: regex
coverage is incomplete and `privacy` still is **not mandatory for all
inputs**. No claim of universal PII screening or of calibrated risk is made.

Per the integrated GuardHop MVP specification, two different concrete
controls suffice for the first architectural prototype; the third
`content` category is optional within the available resources, so a
missing content guard remains an intentionally fail-closed condition, not
a fictitious implementation. The server-side mandatory rule continues to
apply to external documents only. Changing it for all direct prompts
would be a separate **architecture/policy decision** that changes the
Static/Naive/Robust baseline trade-off, not a silent bug fix. This is
explicitly not a public production protection claim.

## Internal trusted-source consistency hardening

Security review identified an integration hazard: the gateway's trusted
`has_external_document` flag could disagree with the actual
`GuardInput.external_document` field. If an external note were present
but the flag mistakenly said `False`, a low-signal router could propose
no injection guard and the independent policy would not add one.

`run_guarded_request` now **fails closed before the router or any guard**
when `TrustedContext.has_external_document` disagrees with document-field
presence in either direction, reporting only the fixed reason
`trusted_context_content_mismatch`. Parameterized offline tests prove
that the router, guard and fake LLM are never called on those inconsistent
inputs.

**Boundary:** This check detects wiring errors, it does not establish
the provenance of a source document. A trusted acquisition integration
is still required later; `/simulate` remains a caller-controlled demo and
`/v1/chat` remains a mock. The policy for a direct prompt without an
external document still does not require injection, by the existing
narrowly-scoped research rule. Such no-guard routes are not security
assurances and remain an explicit architecture decision before a
public runtime.

## Mac M5 observed boundary result and mandatory per-input coverage enforcement

On 2026-11-11, Andrea reported `phase4b_runtime_limits` at commit
`efd668e`: `runtime_boundary_verification_pass`, **2763 tokens, 2
overlapping windows**, all nonempty tokenizer offsets covered, forced
1-microsecond deadline triggered, worker no longer alive after timeout or
close, and child startup RSS snapshot **1211.2 MiB (NOT peak memory)**.
Local `pytest` was **222 passed, 1 Starlette deprecation warning**.
These are user-supplied Mac terminal results; the assistant did not inspect
the local manifest. The forced micro-deadline may trigger before actual
native ONNX inference starts; it is not an in-flight execution kill proof.

Review identified a gap: `overflow_to_sample_mapping=[0,...]` confirms
window provenance, but **does not prove that all original text spans were
preserved**. The actual `WolfOnnxScorer.__call__` now demands complete
native fast-tokenizer offset-span coverage for **every** input exceeding
2048 tokens and refuses to invoke ONNX if source offsets, window offsets,
shapes or coverage are absent/invalid. Validations occur in memory; no
prompt text or offsets are written to output. New unit tests simulate
skipped unique spans and malformed/missing maps. A subsequent Mac long-document smoke at `6c4aaa3` reported
`runtime_contract_smoke_pass` after the hardened per-input coverage
check, for one synthetic long note. It does NOT prove semantic detector
recall or coverage for arbitrary documents.

## Final review: aligning literal credentials with privacy execution

The Phase 4B code review identified a second concrete router/guard mismatch.
`PatternPrivacyGuard` already blocked an explicit assignment such as
`access_token=abcDEF12345` or `secret_key=abcDEF12345`, but the heuristic
router did not necessarily select `privacy` when those words appeared
without spaces or other keyword signals. Thus the registered guard could
be skipped on a direct prompt.

`guardhop.core.privacy_patterns` now holds the two **shared**, intentionally
narrow literal patterns (email syntax and credential assignment syntax).
The advisory router uses the same patterns to select `privacy` that the
real `PatternPrivacyGuard` uses for its verdict. This is an architectural
alignment, not a rule requiring privacy screening of every prompt. Tests
exercise the whole internal router/policy/privacy-guard chain and require
a block before any fake LLM call. Syntax outside these explicit patterns
can still evade detection; do not describe this as comprehensive PII
prevention or a production security guarantee.

As rechecked on 2026-11-11, the stacked branch histories have diverged:
PR #25 is 21 commits ahead and 5 behind PR #24; PR #26 is 38 ahead
and 3 behind PR #25. These are Git ancestry counts, not evidence of
runtime failures. Preserve the intended integration order #24 -> #25 ->
#26, inspect the exact diffs and mergeability after each approved
integration, and never force-update a branch or discard commits.
Green CI is not formal team approval.
