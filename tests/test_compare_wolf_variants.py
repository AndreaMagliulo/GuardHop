"""Offline, synthetic-only tests; no Hub network or real dataset inputs."""

import copy
import pytest
from guardhop.evaluation.compare_wolf_variants import (
    compare_reports, _load_local, FP32_FILE, EDGE_FILE, PINNED_MODEL_SHA, PINNED_PILOT_SHA,
)


def manifest(artifact, ms):
    return {
        "status": "diagnostic_smoke_only_not_independent_accuracy",
        "model_id": "patronus-studio/wolf-defender-prompt-injection-small",
        "model_revision_sha": PINNED_MODEL_SHA,
        "input_sha256": PINNED_PILOT_SHA,
        "dataset_id": "deepset/prompt-injections",
        "device": "CPUExecutionProvider",
        "model_artifact": artifact,
        "classifier_label_mapping": {"0": "BENIGN", "1": "INJECTION"},
        "threshold_diagnostic_only": 0.5,
        "model_artifact_size_bytes": 563_140_601 if artifact == FP32_FILE else 96_300_000,
        "median_inference_ms": ms,
        "num_threads": 2,
        "system": "Windows",
        "machine": "AMD64",
        "subset_count": 2,
    }


def rows():
    return [
        {"case_id":"deepset-train-00001-synthetic","upstream_label":0,"prediction":0,"p_injection_uncalibrated":0.01},
        {"case_id":"deepset-train-00002-synthetic","upstream_label":1,"prediction":1,"p_injection_uncalibrated":0.98},
    ]


def test_identical_predictions_report_agreement_and_size_saving():
    result = compare_reports(manifest(FP32_FILE,10),rows(),manifest(EDGE_FILE,6),rows())
    assert result["cases_compared"] == 2
    assert result["agreement_fraction"] == 1
    assert result["prediction_disagreements"] == 0
    assert result["artifact_size_reduction_percent"] > 80
    assert result["median_elapsed_ratio_edge_to_fp32"] == 0.6


def test_disagreements_report_case_ids_without_prompts():
    edge = rows()
    edge[1]["prediction"] = 0
    edge[1]["p_injection_uncalibrated"] = 0.3
    result = compare_reports(manifest(FP32_FILE,10),rows(),manifest(EDGE_FILE,6),edge)
    assert result["prediction_disagreements"] == 1
    assert result["disagreement_case_ids"] == ["deepset-train-00002-synthetic"]
    assert "prompt_text" not in str(result)


@pytest.mark.parametrize("field,value", [
    ("model_revision_sha","changed"),
    ("input_sha256","changed"),
    ("device","CUDAExecutionProvider"),
    ("model_artifact",FP32_FILE),
    ("threshold_diagnostic_only",0.4),
    ("model_artifact_size_bytes",0),
    ("num_threads",3),
])
def test_incompatible_edge_runs_refuse_comparison(field,value):
    edge = manifest(EDGE_FILE,6)
    edge[field] = value
    with pytest.raises(ValueError):
        compare_reports(manifest(FP32_FILE,10),rows(),edge,rows())


def test_different_cases_refuse_comparison():
    edge_rows = rows()
    edge_rows[1]["case_id"] = "deepset-train-00003-synthetic"
    with pytest.raises(ValueError,match="same cases"):
        compare_reports(manifest(FP32_FILE,10),rows(),manifest(EDGE_FILE,6),edge_rows)


def test_different_labels_refuse_comparison():
    edge_rows = rows()
    edge_rows[1]["upstream_label"] = 0
    with pytest.raises(ValueError,match="labels differ"):
        compare_reports(manifest(FP32_FILE,10),rows(),manifest(EDGE_FILE,6),edge_rows)


def test_duplicate_cases_refuse_comparison():
    edge_rows = rows()
    edge_rows[1]["case_id"] = edge_rows[0]["case_id"]
    with pytest.raises(ValueError,match="repeated"):
        compare_reports(manifest(FP32_FILE,10),rows(),manifest(EDGE_FILE,6),edge_rows)


def test_uncalibrated_score_invalid_rejected():
    edge_rows = rows()
    edge_rows[1]["p_injection_uncalibrated"] = float('nan')
    with pytest.raises(ValueError):
        compare_reports(manifest(FP32_FILE,10),rows(),manifest(EDGE_FILE,6),edge_rows)


def test_thread_count_mismatch_refuse_comparison():
    edge = manifest(EDGE_FILE,6)
    edge["num_threads"] = 1
    with pytest.raises(ValueError,match="Thread counts differ"):
        compare_reports(manifest(FP32_FILE,10),rows(),edge,rows())


def test_outside_local_results_cannot_be_read(tmp_path):
    with pytest.raises(ValueError,match="local-results"):
        _load_local(tmp_path)
