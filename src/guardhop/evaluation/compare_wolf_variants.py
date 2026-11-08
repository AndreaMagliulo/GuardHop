"""Offline FP32 vs edge-quantized Wolf Small comparison from metadata-only local runs.

This compares runtime compatibility, model size, timing and classification stability
on exactly the same train-only development cases. It does NOT estimate accuracy.
No network calls, original prompt text, model loading or test-split access occur.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from statistics import median
from typing import Any

MODEL_ID = "patronus-studio/wolf-defender-prompt-injection-small"
PINNED_MODEL_SHA = "e311bc5648fa2c86ca637e6db819e68fc0bb5ccd"
PINNED_PILOT_SHA = "85604c2eda6649202d3ec25ea8a27b9dd086372291a58752e482123174534782"
DEFAULT_ROOT = Path("local-results/measurements/phase4a")
FP32_FILE = "onnx/onnx_fp32/model.onnx"
EDGE_FILE = "onnx/int8_int4_embeddings/model.onnx"


def _check_manifest(manifest: dict[str, Any], expected_file: str) -> None:
    if not isinstance(manifest, dict):
        raise ValueError("Missing manifest object")
    if manifest.get("status") != "diagnostic_smoke_only_not_independent_accuracy":
        raise ValueError("Unrecognized run type")
    if manifest.get("model_id") != MODEL_ID or manifest.get("model_revision_sha") != PINNED_MODEL_SHA:
        raise ValueError("Model or immutable revision differs from the pinned experiment")
    if manifest.get("input_sha256") != PINNED_PILOT_SHA:
        raise ValueError("Input pilot does not match the pinned train-only data")
    if manifest.get("dataset_id") != "deepset/prompt-injections":
        raise ValueError("Unexpected data provenance")
    if manifest.get("device") != "CPUExecutionProvider":
        raise ValueError("Expected CPU-only runs")
    if manifest.get("model_artifact") != expected_file:
        raise ValueError("Wrong ONNX artifact in run")
    if manifest.get("classifier_label_mapping") != {"0": "BENIGN", "1": "INJECTION"}:
        raise ValueError("Unexpected output class ordering")
    if manifest.get("threshold_diagnostic_only") != 0.5:
        raise ValueError("Different diagnostic thresholds cannot be compared")
    size = manifest.get("model_artifact_size_bytes")
    if type(size) is not int or size <= 0:
        raise ValueError("Missing artifact byte size")
    med = manifest.get("median_inference_ms")
    if type(med) not in (int, float) or not math.isfinite(med) or med <= 0:
        raise ValueError("Missing median time")
    if manifest.get("num_threads") not in (1, 2, 3, 4, 8, 16):
        raise ValueError("Invalid thread count")


def _index(rows: list[dict[str, Any]], manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    if not rows or len(rows) != manifest.get("subset_count"):
        raise ValueError("Prediction row count does not match the manifest")
    indexed: dict[str, dict[str, Any]] = {}
    for row in rows:
        case_id = row.get("case_id")
        label = row.get("upstream_label")
        prediction = row.get("prediction")
        score = row.get("p_injection_uncalibrated")
        if not isinstance(case_id, str) or not case_id.startswith("deepset-train-") or case_id in indexed:
            raise ValueError("Invalid or repeated train-only case ID")
        if type(label) is not int or label not in (0, 1):
            raise ValueError("Invalid upstream label")
        if type(prediction) is not int or prediction not in (0, 1):
            raise ValueError("Invalid binary classifier prediction")
        if type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 1:
            raise ValueError("Invalid uncalibrated classifier score")
        if prediction != int(score >= 0.5):
            raise ValueError("Prediction/threshold mismatch")
        indexed[case_id] = row
    return indexed


def compare_reports(
    fp32_manifest: dict[str, Any], fp32_rows: list[dict[str, Any]],
    edge_manifest: dict[str, Any], edge_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compare paired train cases without reading prompts or treating labels as truth."""
    _check_manifest(fp32_manifest, FP32_FILE)
    _check_manifest(edge_manifest, EDGE_FILE)
    if fp32_manifest["num_threads"] != edge_manifest["num_threads"]:
        raise ValueError("Thread counts differ; rerun using the same setting")
    if fp32_manifest.get("machine") != edge_manifest.get("machine") or fp32_manifest.get("system") != edge_manifest.get("system"):
        raise ValueError("Hardware/OS differs; these runs are not a paired local comparison")
    fp32 = _index(fp32_rows, fp32_manifest)
    edge = _index(edge_rows, edge_manifest)
    if fp32.keys() != edge.keys():
        raise ValueError("The two variants did not score exactly the same cases")

    mismatches: list[str] = []
    score_differences = []
    for case_id in sorted(fp32):
        a, b = fp32[case_id], edge[case_id]
        if a["upstream_label"] != b["upstream_label"]:
            raise ValueError("Upstream labels differ between paired run reports")
        if a["prediction"] != b["prediction"]:
            mismatches.append(case_id)
        score_differences.append(abs(a["p_injection_uncalibrated"] - b["p_injection_uncalibrated"]))

    count = len(fp32)
    fp32_size = fp32_manifest["model_artifact_size_bytes"]
    edge_size = edge_manifest["model_artifact_size_bytes"]
    return {
        "status": "paired_diagnostic_only_not_independent_accuracy",
        "comparison": "Wolf Small FP32 vs edge INT8/INT4 ONNX on the same train-only inputs",
        "model_revision_sha": PINNED_MODEL_SHA,
        "pilot_sha256": PINNED_PILOT_SHA,
        "provider": "CPUExecutionProvider",
        "threads": fp32_manifest["num_threads"],
        "operating_system": fp32_manifest["system"],
        "machine": fp32_manifest["machine"],
        "cases_compared": count,
        "prediction_agreements": count - len(mismatches),
        "prediction_disagreements": len(mismatches),
        "disagreement_case_ids": mismatches,
        "agreement_fraction": round((count-len(mismatches))/count, 6),
        "max_absolute_score_difference_uncalibrated": round(max(score_differences), 8),
        "median_elapsed_ms_fp32": fp32_manifest["median_inference_ms"],
        "median_elapsed_ms_edge": edge_manifest["median_inference_ms"],
        "median_elapsed_ratio_edge_to_fp32": round(edge_manifest["median_inference_ms"] / fp32_manifest["median_inference_ms"], 4),
        "artifact_bytes_fp32": fp32_size,
        "artifact_bytes_edge": edge_size,
        "artifact_size_reduction_percent": round(100 * (1 - edge_size/fp32_size), 2),
        "important_limitations": [
            "Deepset train data may overlap model training; no independent detection accuracy is measured.",
            "Predictions are compared to FP32, not an authenticated security ground truth.",
            "Median elapsed times include tokenizer overhead and may include first-sample warmup.",
            "Model file bytes are NOT runtime RAM usage. This script does not measure peak RAM.",
            "A single pair of runs is exploratory; repeat for stable performance comparisons.",
            "Do not tune thresholds from the reserved upstream test split.",
        ],
    }


def _load_local(directory: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    root = Path("local-results").resolve()
    try:
        directory.resolve().relative_to(root)
    except ValueError as error:
        raise ValueError("Input reports must stay inside the ignored local-results directory") from error
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in (directory / "predictions.jsonl").read_text(encoding="utf-8").splitlines()]
    return manifest, rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fp32-dir", type=Path, default=DEFAULT_ROOT / "lara-fp32-40")
    parser.add_argument("--edge-dir", type=Path, default=DEFAULT_ROOT / "lara-edge-40")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_ROOT / "lara-comparison")
    args = parser.parse_args()
    try:
        fp32_manifest, fp32_rows = _load_local(args.fp32_dir)
        edge_manifest, edge_rows = _load_local(args.edge_dir)
        report = compare_reports(fp32_manifest, fp32_rows, edge_manifest, edge_rows)
        out_dir = args.out_dir.resolve()
        out_dir.relative_to(Path("local-results").resolve())
        args.out_dir.mkdir(parents=True, exist_ok=True)
        (args.out_dir / "comparison.json").write_text(
            json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as error:
        parser.exit(1, f"Variant comparison failed: {error}\n")
    print("Wolf Small FP32 vs INT8/INT4 | paired train-only diagnostic")
    print(f"Cases compared: {report['cases_compared']}")
    print(f"Prediction disagreements: {report['prediction_disagreements']}")
    print(f"Median latency ratio edge/FP32: {report['median_elapsed_ratio_edge_to_fp32']}")
    print(f"Model artifact size reduction: {report['artifact_size_reduction_percent']}%")
    print(f"Report: {args.out_dir / 'comparison.json'}")
    print("No independent accuracy claim, no peak-RAM claim, no real guard execution.")


if __name__ == "__main__":
    main()
