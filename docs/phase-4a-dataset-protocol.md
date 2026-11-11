# Phase 4A — Prompt-injection data preparation protocol

**Status:** proposed, local-data preparation and offline tests only. No detector has been integrated or benchmarked by this change.

## Purpose and scope

Prepare a small, reproducible input set to evaluate candidate **prompt-injection** controls in GuardHop, starting with published `deepset/prompt-injections` examples. Do not use network-intrusion data such as CSE-CIC-IDS2018 for LLM prompt-injection detection: these measure different inputs and threats. The local dataset is an initial *pilot*, not an independent security or adversarial-robustness benchmark.

## Source 1 — Initial pilot (confirmed upstream facts)

- Dataset: https://huggingface.co/datasets/deepset/prompt-injections
- Pinned dataset repository revision: `4f61ecb038e9c3fb77e21034b22511b523772cdd`
- Published format: `text` (string), `label` (integer, 0 benign and 1 injection).
- Publisher splits: `train` (546 examples) and `test` (116 examples). Keep these split boundaries intact.
- Metadata caveat: the dataset repository displays `apache-2.0` as the main license but also includes `cc-by-4.0` under nested `dataset_info`; review attribution/redistribution obligations before sharing raw examples. No source examples are committed to GuardHop.
- Leakage caveat: candidate guardrail models may have trained on deepset examples. **Scores on this data do not imply generalization or independent test accuracy.** Keep the publisher test split sealed until detector selection and threshold selection have been frozen; if model training overlap cannot be ruled out, label scores diagnostic, not independent.

## Who runs the steps

Start on the Mac M5. Python 3.12 and Docker have already passed initial smoke tests on the Mac. Once a PR is ready for review, the same setup can be reproduced on Lara, Giovanni, Alessandra and Andrea's desktop. Do not download the raw data to all five computers until there is a reason to run the dataset tests there.

### Exact macOS (zsh) commands

From the already cloned `guardhop` directory, use the PR branch until this work is merged:

```zsh
git fetch origin
git switch feat/phase4a-injection-data
# On first setup only: python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev,data]"
python -m pytest -q
python -m guardhop.evaluation.dataset_prep
cat local-results/datasets/phase4a/injection/manifest.json
```

### Exact Windows (PowerShell) commands

```powershell
git fetch origin
git switch feat/phase4a-injection-data
# On first setup only: py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev,data]"
python -m pytest -q
python -m guardhop.evaluation.dataset_prep
Get-Content local-results/datasets/phase4a/injection/manifest.json
```

If PowerShell does not allow activation scripts, use `.\.venv\Scripts\python.exe` instead of `python` and do not weaken system-wide execution policy for this project. No API key is required for this public dataset. An initial download requires Internet access; offline CI tests do not download datasets.

## Exact output and handling

The tool downloads pinned upstream splits into the local Hugging Face cache and writes the following **ignored** files under `local-results/datasets/phase4a/injection/`:

| Local file | Meaning | May use for tuning? |
| --- | --- | --- |
| `upstream-train.jsonl` | Full original train rows, converted into GuardHop schema | Yes, only for development |
| `pilot-dev.jsonl` | Deterministic, stratified subset from `train` only, target 200 rows (up to 100/class) | Yes, for software smoke checks and initial inspection |
| `upstream-test.jsonl` | Original publisher test split, untouched; check only the count and integrity | **No**, reserve until design/threshold choices are frozen |
| `manifest.json` | Dataset ID/revision, library version, row counts, labels, random seed, SHA-256 file hashes and exact cross-split duplicate count | Yes, metadata only |

**Preserve existing datasets:** Re-running this preparator in the same
output directory is intentionally **refused** when any of the three JSONL
files or `manifest.json` already exists. This prevents accidental
overwriting of pinned local inputs, the sealed test split and manifest
hashes. If a new copy is genuinely needed, explicitly select a new
directory under ignored `local-results/` and preserve the earlier copy.
Do not delete or rewrite Andrea's already prepared files. The team
experiment runbooks below are historical context only; shared
hardware-based exercises are deferred until all project phases and bug
fixes are complete.

Use `--pilot-size 200 --seed 20261107` (defaults). The tool may produce fewer than 200 pilot rows if either class has fewer than 100 training examples; the manifest reports both requested and actual counts. Do not silently duplicate data to reach 200. Do not alter upstream labels without independent review.

**Important separation:** `expected_risk_guards` describes the upstream prompt-injection risk label. `policy_required_guards` describes mandatory YAML-policy obligations. All deepset examples are prompt-only; a malicious prompt does **not** imply that the current external-document policy automatically requires the injection check. The dataset must never generate `TrustedContext` from text alone.

## Dataset quality gates before evaluating a detector

1. Confirm source revision and license metadata; retain source URL and runtime versions.
2. Verify sizes, class balance, and that pilot rows originate exclusively from `train`.
3. Record exact duplicate SHA-256 overlaps across upstream splits; remove or segregate leakage in any later benchmark, with changes documented rather than silently changing published splits.
4. Review representative benign/attack labels independently by at least two team members, and record disagreements; original labels may be inconsistent or culturally/contextually ambiguous.
5. Check multilingual/long-input behavior; these examples are not sufficient to evaluate long external documents or injection in retrieved content.
6. Do not use real credentials, customer information or private data. Never copy the raw downloaded JSONL, model weights or secrets into GitHub commits or PR comments.
7. Lock detector revision, preprocessing, prompt truncation/windowing, decision threshold and hardware **before** running held-out tests.

## Additional independent datasets (planned; not downloaded in this increment)

- **Second source:** https://huggingface.co/datasets/wambosec/prompt-injections (public MIT-labeled dataset; 5,766 examples in its card). LLM-generated samples can share templates or contamination with model training. Review label distribution and source overlap before treating it as an independent test.
- **Indirect prompt injection:** https://github.com/microsoft/BIPIA. The source repository was archived in September 2026 and different underlying task datasets have different licenses, even though repository code is MIT. BIPIA measures attacks inserted into external content; preserve its task context rather than naively turning attack payloads into generic prompts. Preparation and licensing require a separate review.
- **Privacy/PII:** separately generate synthetic examples and review them for leakage. They are **not** interchangeable with prompt-injection labels.
- **Content safety:** future extension only if time and resources allow.

The final GuardHop research dataset should distinguish independent *risk labels*, *application policy requirements*, *router proposals*, *approved route*, and *actually executed guards*. Include benign, injection, privacy, multiple-risk and adversarial variants; reserve separate held-out source groups for evaluation. Do not re-use a tuned benchmark as an unseen test set.

## Detector candidates to measure after data preparation

Candidates are **not selected or integrated** by this PR:

- `protectai/deberta-v3-base-prompt-injection-v2`: Apache-2.0; archived project; full model may be heavy for 8-GB laptops.
- `patronus-studio/wolf-defender-prompt-injection-small`: Apache-2.0, offers ONNX quantized variants for local CPU use, but its model card states it used curated Deepset Prompt Injections samples during training. That dataset is **diagnostic only** for this candidate.
- `meta-llama/Llama-Prompt-Guard-2-22M`: gated download and additional license restrictions; defer unless the team reviews and accepts the terms.

First compare a deterministic, explicitly weak rule baseline and one compact pre-trained detector with the same inputs. Measure confusion matrix, precision, recall, FPR, false negatives, CPU time, memory and import/runtime failures. Evaluate on Windows (8 GB), Apple Silicon and NVIDIA after selection. Never interpret a model's self-reported benchmark as GuardHop's measured result.

## First concrete deliverable

The dataset adapter, offline tests, per-source local manifest and this protocol should pass CI. Then, on Mac M5, run the explicit download once and share **only** manifest (row counts, class counts, SHA-256 and errors). After source quality review, the next PR can integrate an actual `SecurityGuard` adapter; `/simulate` and `/v1/chat` remain unchanged until later phases.
