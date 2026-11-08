"""Explicit, local-only Wolf Defender Small ONNX CPU smoke probe.

This module does not download a model on import and is not a production guard.
It only reads the train-derived Phase 4A pilot; the publisher test set stays sealed.
No prompt text is emitted to stdout or written to measurement reports.
"""

from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
import json
import math
from pathlib import Path
import platform
from statistics import median
import sys
from time import perf_counter
from typing import Any

MODEL_ID = "patronus-studio/wolf-defender-prompt-injection-small"
MODEL_FILES = {
    "fp32": "onnx/onnx_fp32/model.onnx",
    "edge-int8-int4": "onnx/int8_int4_embeddings/model.onnx",
}
MODEL_FILE = MODEL_FILES["fp32"]  # Legacy default; existing Mac reports remain unchanged.
TOKEN_LIMIT = 2048
DEFAULT_PILOT = Path("local-results/datasets/phase4a/injection/pilot-dev.jsonl")
DEFAULT_REPORT = Path("local-results/measurements/phase4a/wolf-small-fp32")


def sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_train_pilot(path: Path = DEFAULT_PILOT) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Validate origin, split, labels and the pilot file's expected checksum."""
    manifest_path = path.parent / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if path.name != "pilot-dev.jsonl":
        raise ValueError("Only the train-derived pilot-dev.jsonl is permitted")
    if manifest.get("dataset_id") != "deepset/prompt-injections":
        raise ValueError("Unexpected dataset provenance")
    expected_hash = manifest.get("output_sha256", {}).get("pilot-dev.jsonl")
    if not isinstance(expected_hash, str) or sha256_file(path) != expected_hash:
        raise ValueError("Pilot checksum mismatch; do not proceed")
    records: list[dict[str, Any]] = []
    for index, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        row = json.loads(line)
        label = row.get("upstream_label")
        if (row.get("source_split") != "train" or
                row.get("dataset_id") != "deepset/prompt-injections" or
                row.get("dataset_revision") != manifest.get("dataset_revision") or
                type(label) is not int or label not in (0, 1) or
                not isinstance(row.get("prompt"), str) or not row["prompt"].strip() or
                not isinstance(row.get("case_id"), str) or
                row.get("expected_risk_guards") != (["injection"] if label else []) or
                row.get("external_document") is not None):
            raise ValueError(f"Invalid train-pilot schema in row {index}")
        records.append(row)
    if len(records) != manifest.get("actual_pilot_size"):
        raise ValueError("Pilot row count disagrees with manifest")
    return records, manifest


def select_balanced(records: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Choose a small deterministic, balanced subset strictly from train."""
    if limit < 2 or limit % 2:
        raise ValueError("--limit must be even and at least 2")
    if len({row["case_id"] for row in records}) != len(records):
        raise ValueError("Duplicate case_id in development pilot")
    groups = {
        label: sorted(
            [row for row in records if row["upstream_label"] == label],
            key=lambda row: row["case_id"],
        ) for label in (0, 1)
    }
    per_label = limit // 2
    if any(len(groups[label]) < per_label for label in (0, 1)):
        raise ValueError("Insufficient examples per class for requested --limit")
    return sorted(groups[0][:per_label] + groups[1][:per_label], key=lambda row: row["case_id"])


def injection_probability(logits: Any) -> float:
    """Return class-1 softmax without importing optional ML dependencies in CI."""
    values = logits.tolist() if hasattr(logits, "tolist") else logits
    if isinstance(values, (list, tuple)) and len(values) == 1 and isinstance(values[0], (list, tuple)):
        values = values[0]
    if not isinstance(values, (list, tuple)) or len(values) != 2:
        raise ValueError("Detector returned invalid binary logits")
    try:
        first, second = (float(item) for item in values)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("Detector returned invalid binary logits") from error
    if not math.isfinite(first) or not math.isfinite(second):
        raise ValueError("Detector returned invalid binary logits")
    largest = max(first, second)
    benign, injection = math.exp(first - largest), math.exp(second - largest)
    score = injection / (benign + injection)
    if not math.isfinite(score) or not 0.0 <= score <= 1.0:
        raise ValueError("Detector returned invalid probability")
    return score

def _download_exact_variant(revision: str, model_file: str = MODEL_FILE) -> tuple[Path, str]:
    """Resolve one revision, then download only tokenizer/config and FP32 ONNX."""
    from huggingface_hub import HfApi, snapshot_download

    if model_file not in MODEL_FILES.values():
        raise ValueError("Unapproved model file variant")
    info = HfApi().model_info(repo_id=MODEL_ID, revision=revision)
    sha = info.sha
    if not isinstance(sha, str) or len(sha) != 40:
        raise ValueError("Cannot resolve a full immutable model commit")
    snapshot = Path(snapshot_download(
        repo_id=MODEL_ID,
        revision=sha,
        allow_patterns=[
            model_file,
            "config.json",
            "tokenizer.json",
            "tokenizer_config.json",
            "special_tokens_map.json",
        ],
    ))
    required = [model_file, "config.json", "tokenizer.json", "tokenizer_config.json"]
    for name in required:
        if not (snapshot / name).is_file():
            raise FileNotFoundError(f"Required model artifact is missing: {name}")
    config = json.loads((snapshot / "config.json").read_text(encoding="utf-8"))
    labels = config.get("id2label")
    if labels is not None and (
        not isinstance(labels, dict) or
        str(labels.get("0", "")).upper() != "BENIGN" or
        str(labels.get("1", "")).upper() != "INJECTION"
    ):
        raise ValueError("Model labels differ from expected BENIGN/INJECTION mapping")
    return snapshot, sha


def run(
    limit: int, revision: str, threads: int, output_dir: Path,
    variant: str = "fp32",
) -> dict[str, Any]:
    if threads < 1 or threads > 16:
        raise ValueError("--threads must be between 1 and 16")
    if variant not in MODEL_FILES:
        raise ValueError("Unsupported ONNX variant")
    model_file = MODEL_FILES[variant]
    selected, upstream = read_train_pilot()
    records = select_balanced(selected, limit)

    try:
        import numpy as np
        import onnxruntime as ort
        from transformers import AutoTokenizer
    except ImportError as error:
        raise RuntimeError('Install optional dependencies: python -m pip install -e ".[dev,data,wolf]"') from error

    start_loading = perf_counter()
    snapshot, model_sha = _download_exact_variant(revision, model_file=model_file)
    tokenizer = AutoTokenizer.from_pretrained(str(snapshot), local_files_only=True, trust_remote_code=False)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = threads
    session = ort.InferenceSession(
        str(snapshot / model_file),
        sess_options=opts,
        providers=["CPUExecutionProvider"],
    )
    if session.get_providers() != ["CPUExecutionProvider"]:
        raise RuntimeError("CPUExecutionProvider is not the sole active provider")
    load_ms = (perf_counter() - start_loading) * 1000
    required_inputs = {item.name for item in session.get_inputs()}

    observations: list[dict[str, Any]] = []
    for row in records:
        started = perf_counter()
        encoded = tokenizer(row["prompt"], truncation=False, return_tensors="np")
        token_count = int(encoded["input_ids"].shape[-1])
        if token_count > TOKEN_LIMIT:
            raise ValueError(
                f"Case {row['case_id']} has {token_count} tokens; refusing silent truncation. "
                "Add document windowing before testing long inputs."
            )
        inputs = {
            key: np.asarray(value, dtype=np.int64)
            for key, value in encoded.items() if key in required_inputs
        }
        if set(inputs) != required_inputs:
            raise ValueError("ONNX signature does not match tokenizer inputs")
        logits = session.run(None, inputs)[0]
        score = injection_probability(logits)
        observations.append({
            "case_id": row["case_id"],
            "upstream_label": row["upstream_label"],
            "prediction": int(score >= 0.5),
            "p_injection_uncalibrated": round(score, 8),
            "token_count": token_count,
            "elapsed_ms": round((perf_counter() - started) * 1000, 3),
        })

    report = {
        "status": "diagnostic_smoke_only_not_independent_accuracy",
        "model_id": MODEL_ID,
        "model_revision_sha": model_sha,
        "model_variant": variant,
        "model_artifact": model_file,
        "model_artifact_size_bytes": (snapshot / model_file).stat().st_size,
        "model_artifact_sha256": sha256_file(snapshot / model_file),
        "device": "CPUExecutionProvider",
        "num_threads": threads,
        "token_window_max": TOKEN_LIMIT,
        "long_input_strategy": "fail-fast; no silent truncation",
        "classifier_label_mapping": {"0": "BENIGN", "1": "INJECTION"},
        "threshold_diagnostic_only": 0.5,
        "dataset_id": upstream["dataset_id"],
        "dataset_revision": upstream["dataset_revision"],
        "input_file": str(DEFAULT_PILOT),
        "input_sha256": upstream["output_sha256"]["pilot-dev.jsonl"],
        "subset_count": len(observations),
        "subset_label_counts": dict(Counter(str(row["upstream_label"]) for row in observations)),
        "subset_prediction_counts": dict(Counter(str(row["prediction"]) for row in observations)),
        "subset_matches_upstream_labels": sum(
            item["upstream_label"] == item["prediction"] for item in observations
        ),
        "model_load_ms": round(load_ms, 3),
        "median_inference_ms": round(median(item["elapsed_ms"] for item in observations), 3),
        "python_version": platform.python_version(),
        "system": platform.system(),
        "machine": platform.machine(),
        "package_versions": {
            name: version(name) for name in ("onnxruntime", "transformers", "huggingface-hub", "numpy")
        },
        "notes": [
            "Deepset is listed among Wolf Defender training sources; this is diagnostic only.",
            "No output is a security guarantee, and model scores are not calibrated risk probabilities.",
            "No publisher test split was read; no raw prompts are written to the report.",
            "Run on more hardware only after a fixed model revision and evaluation protocol.",
        ],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "manifest.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    with (output_dir / "predictions.jsonl").open("w", encoding="utf-8") as handle:
        for row in observations:
            handle.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=6, help="Even number: small balanced subset of train pilot")
    parser.add_argument("--revision", default="main", help="Source model ref; exact SHA printed and recorded")
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument(
        "--variant", choices=tuple(MODEL_FILES), default="fp32",
        help="Exact ONNX artifact; default FP32 preserves prior behavior",
    )
    parser.add_argument("--out-dir", type=Path, default=None)
    args = parser.parse_args()
    try:
        output_dir = args.out_dir or (
            DEFAULT_REPORT if args.variant == "fp32"
            else Path("local-results/measurements/phase4a/wolf-small-edge-int8-int4")
        )
        report = run(args.limit, args.revision, args.threads, output_dir, variant=args.variant)
    except (OSError, ValueError, RuntimeError, ImportError, PackageNotFoundError) as error:
        parser.exit(1, f"Wolf ONNX diagnostic failed: {error}\n")
    print(f"Wolf Defender Small v2 | ONNX {args.variant} CPU-only diagnostic")
    print(f"Model resolved to commit: {report['model_revision_sha']}")
    print(f"Rows scored from train pilot: {report['subset_count']}")
    print(f"Predictions: {report['subset_prediction_counts']}")
    print(f"Matches publisher labels: {report['subset_matches_upstream_labels']}/{report['subset_count']} (diagnostic only)")
    print(f"Median inference per text: {report['median_inference_ms']} ms (warm-up not isolated)")
    print(f"Model load: {report['model_load_ms']} ms")
    print(f"Metadata-only report: {output_dir / 'manifest.json'}")
    print("No independent accuracy claim; no test split accessed; no live GuardExecutor integration.")


if __name__ == "__main__":
    main()
