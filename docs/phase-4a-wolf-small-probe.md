# Phase 4A: Wolf Defender Small v2 — local ONNX CPU probe

**Status:** a diagnostic probe on the **train-derived** dataset only. This is not a deployed `SecurityGuard`, not integrated into `/simulate` or `/v1/chat`, and does **not** establish production security or independent attack-detection accuracy.

## Decision and artifact

- Model: `patronus-studio/wolf-defender-prompt-injection-small` (Wolf Defender Small v2), license Apache-2.0; underlying mmBERT-small components also retain their upstream MIT notices.
- First runtime: **ONNX FP32** (`onnx/onnx_fp32/model.onnx`, about **563.14 MB on disk**) with `CPUExecutionProvider`. We prioritize numerical fidelity and cross-platform reproducibility over a highly quantized variant for the first smoke test. Runtime memory is additional to file size; evaluate on the 8-GB laptop only after checking the Mac.
- The **model repository** may exceed 2 GB because it hosts several artifacts. The code uses `snapshot_download(..., allow_patterns=[...])` to fetch only FP32 ONNX and tokenizer/config assets; no full set of models or PyTorch checkpoint is downloaded by this tool.
- An exact 40-character source model commit SHA is resolved via the Hub and recorded in the report; artifact SHA-256 is recorded locally as well. First smoke uses upstream `main` only for discovery; **pin the recorded immutable SHA for subsequent runs** and freeze it before any comparative measurements.
- No Torch, CUDA, MPS, commercial API or credentials are required for this CPU probe.

## Mac M5: execute one checkpoint at a time

The user previously ran `python -m guardhop.evaluation.dataset_prep` successfully and has `local-results/datasets/phase4a/injection/pilot-dev.jsonl` ready. Do **not** download or regenerate that dataset.

### Checkpoint 1 — Obtain and test the GitHub probe code

```zsh
git fetch origin
git switch --track origin/feat/phase4a-wolf-probe
source .venv/bin/activate
python -m pip install -e ".[dev,data,wolf]"
python -m pytest -q
git rev-parse --short HEAD
```

If the local branch was created earlier, use `git switch feat/phase4a-wolf-probe` instead. Expected: offline tests pass; no model downloaded by the install or test. Send terminal output before the next step.

### Checkpoint 2 — First 6 diagnostic examples (after checkpoint 1 succeeds)

```zsh
python -m guardhop.evaluation.wolf_probe --limit 6
python -m json.tool local-results/measurements/phase4a/wolf-small-fp32/manifest.json
git status --short
```

The initial invocation downloads **only** the chosen ONNX graph and tokenizer assets from Hugging Face. It will take longer than later calls because model files must be downloaded and the runtime initialized. No Hugging Face account or `HF_TOKEN` is necessary if public anonymous access works. The CPU runtime does not use Apple Metal acceleration. Do **not** copy raw downloaded data, user texts or model files into GitHub.

The script prints the model's immutable SHA and stores SHA-256 for the ONNX artifact. It uses a deterministic 3-benign/3-injection selection from the 200-row **train-derived** pilot. It explicitly refuses to silently truncate texts longer than 2,048 tokens. If such an input is encountered, this is an expected limitation to design for (windowing), not grounds for silently skipping it.

### Checkpoint 3 — Pilot diagnostic and integration, *not yet authorized to claim complete*

After the first result has been reviewed and the immutable model revision pinned, evaluate the full 200-row pilot only for **diagnostic** purposes; separately review source labels and candidate performance, long-document handling, CPU memory, runtime exceptions, timeouts and false positives. Integrate a `SecurityGuard` adapter only after the basic runtime behaves correctly. Build a separate independent cross-source evaluation for the final experiment.

## Scientific validity and logging

- Wolf Defender's model card explicitly lists **Deepset Prompt Injections** among its training sources. In particular, matching publisher labels is **not** independent security accuracy. Do not claim robust generalization or publish F1 from this source as independent evidence.
- The publisher test file `upstream-test.jsonl` is not accessed. The probe's input path is hard-coded to `pilot-dev.jsonl` and validates the upstream manifest SHA-256 and the `train` split.
- No raw prompt text is written to reports or stdout. Local `manifest.json` contains artifact hashes, model revision, versions, device and timing; local `predictions.jsonl` contains only case IDs, labels and uncalibrated scores. Both are under the existing gitignored `local-results/` directory.
- The 0.5 classification cutoff is strictly a diagnostic starting point; do not treat softmax scores as calibrated risk probabilities. Choose/freeze any operational threshold only with independent development data and policy review.
- Current code uses one ONNX window per input, **without silent truncation**. It does not support full-document attack scanning; implement tested windowing/aggregation separately before using long external documents.
- The executor has a 5-second timeout today, but asynchronous thread cancellation does not necessarily stop a backend ONNX operation. Validate true deadline and resource isolation before claiming fail-closed operational behavior for a loaded heavy detector.
- A model classifier alone does not know application authority or authenticated input provenance. The Safety Floor remains the authority for mandatory checks.

## Windows PowerShell (later, after Mac review)

```powershell
git fetch origin
git switch --track origin/feat/phase4a-wolf-probe
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev,data,wolf]"
python -m pytest -q
# Run the model probe only after the team pins the model commit and checks RAM.
```

### References

- Model card: https://huggingface.co/patronus-studio/wolf-defender-prompt-injection-small
- Model file tree: https://huggingface.co/patronus-studio/wolf-defender-prompt-injection-small/tree/main
- Pilot protocol: [`phase-4a-dataset-protocol.md`](phase-4a-dataset-protocol.md)
