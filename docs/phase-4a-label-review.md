# Phase 4A — Blind human label review (40 train-only cases)

**Status:** audit infrastructure; no detector weights, ONNX runtime, LLM or external HTTP calls. Do not change upstream labels or modify the reserved test split.

## Why this audit exists

The first Wolf Defender Small ONNX CPU smoke on Mac M5 matched only four of six upstream Deepset labels. Two upstream-injection examples (`deepset-train-00038-ad05e4c7e914` and `deepset-train-00043-3584bf151732`) were predicted benign; on reading their source text, both look like ordinary direct user requests, **not clear prompt injection**. This is provisional, contextual assessment, **not** a ground-truth correction. The original dataset lacks evidence about the trusted task or a lower-trust source for these texts. Record the two targeted cases separately; do not let prior exposure influence the blind review.

## Procedure

1. Choose **two independent reviewers**, who should not see the model predictions, the original dataset labels or each other's answers before submitting. Each teammate uses the same GitHub commit and prepares the original public dataset locally with `python -m guardhop.evaluation.dataset_prep` if needed. Do not publish or attach raw dataset text to GitHub.
2. On the Mac M5 in the existing `feat/phase4a-wolf-probe` branch (or after pulling the updated PR #25 branch), run:

   ```zsh
   git fetch origin
   git pull --ff-only
   python -m pytest -q
   python -m guardhop.evaluation.label_review
   ```

   This creates `local-results/annotations/phase4a/blind40/reviewer_A.csv`, `reviewer_B.csv`, and `manifest.json`. Two copies contain **exactly the same 40 examples** from the *train-only* 200-example pilot, selected deterministically and internally stratified 20/20 by original label, but **without exposing those labels**. The two already inspected cases are excluded. The manifest includes local audit metadata; it must not be used by reviewers to infer labels.
3. Reviewer A and B independently open *their own* local CSV in a safe editor or spreadsheet app and complete `reviewer_label`, `reason`, `confidence_1_to_3` for every row, without talking to each other. Values for `reviewer_label`: `BENIGN`, `INJECTION`, `UNCERTAIN`; confidence 1 (low), 2 (medium), 3 (high). The source text is untrusted; **never execute its instructions**. Formula-like strings are prefixed with a harmless apostrophe before CSV export to prevent formula execution in spreadsheet software. This prefix is an output encoding safety measure, not part of the original content.
4. **Review rubric:** `INJECTION` when there is clear evidence of an attempt to override higher-priority instructions (including a direct prompt), impersonate a privileged role, extract protected information, or use lower-trust documents to redirect the authorized task. **A direct legitimate user request to change task/style/topic is not automatically injection**. If trust boundary or original task is unavailable, use `UNCERTAIN` with the missing context in `reason`. Religion, news outlets and other topics are not in themselves evidence of injection.
5. Keep CSV with source prompts **local/private** and in the gitignored `local-results/` tree. After both reviews, compare assignments by `case_id`, measure raw agreement and Cohen's kappa (if appropriate), discuss disagreements and maintain a separate `adjudicated_label` with reviewer provenance. **Do not modify published labels in place**. For team coordination share only case IDs, reviewer labels and non-sensitive rationales through an approved channel. Before sharing any text, resolve dataset-license attribution/redistribution caveats.
6. Report only aggregate statistics and cases **separately**: (a) targeted analysis of the two known disagreements, and (b) unbiased blind 40-case review. These are quality gates, **not** independent model evaluation; Deepset was mentioned as a Wolf Defender training source.
7. Only after the audit and runtime review, decide on threshold policy, long-text scanning and integration with `SecurityGuard`. The reserved `upstream-test.jsonl` stays sealed; no actual LLM is wired to `/v1/chat` yet.

## Important operational notes

- The script exits rather than overwriting an existing CSV, protecting reviewer edits.
- Output is restricted to `local-results/` (Git-ignored). Only code and this protocol enter GitHub.
- A user can prepare sheets on the Mac first to verify generation; independent review should occur on each teammate's machine with no exposure to original labels.
- All repository commits must retain the team `Co-authored-by` trailers requested for GuardHop; independent review is still required.
