"""Offline tests: no model downloads, no ONNX session and no HF authentication."""

from hashlib import sha256
import json

import pytest

from guardhop.evaluation.wolf_probe import (
    injection_probability, read_train_pilot, select_balanced,
)


def test_injection_probability_is_class_one_and_stable():
    assert injection_probability([0.0, 0.0]) == pytest.approx(0.5)
    assert injection_probability([3.0, 0.0]) < 0.05
    assert injection_probability([0.0, 3.0]) > 0.95
    assert injection_probability([[-10000.0, -9999.0]]) > 0.73


@pytest.mark.parametrize("logits", [
    [1.0], [1.0, 2.0, 3.0], [float("nan"), 1.0], [float("inf"), 0.0],
    [[1.0, 2.0], [3.0, 4.0]],
])
def test_invalid_logits_are_not_accepted(logits):
    with pytest.raises(ValueError, match="invalid"):
        injection_probability(logits)


def test_select_balanced_is_deterministic_and_rejects_unavailable_classes():
    rows = [
        {"case_id": f"case-b-{idx}", "upstream_label": 0}
        for idx in range(5)
    ] + [
        {"case_id": f"case-a-{idx}", "upstream_label": 1}
        for idx in range(5)
    ]
    first = select_balanced(rows[::-1], 6)
    second = select_balanced(rows, 6)
    assert first == second
    assert sum(row["upstream_label"] == 0 for row in first) == 3
    assert sum(row["upstream_label"] == 1 for row in first) == 3
    with pytest.raises(ValueError, match="Insufficient"):
        select_balanced(rows, 12)


def test_bad_sample_limit_fails_closed():
    for value in (0, 1, 3, -2):
        with pytest.raises(ValueError, match="even"):
            select_balanced([], value)


def test_pilot_read_checks_digest_and_publisher_split(tmp_path):
    pilot = tmp_path / "pilot-dev.jsonl"
    row = {
        "case_id": "deepset-train-001", "source_split": "train",
        "dataset_id": "deepset/prompt-injections", "dataset_revision": "example-revision",
        "prompt": "example text", "external_document": None,
        "upstream_label": 0, "expected_risk_guards": [],
    }
    payload = json.dumps(row) + "\n"
    pilot.write_text(payload, encoding="utf-8")
    manifest = {
        "dataset_id": "deepset/prompt-injections",
        "dataset_revision": "example-revision",
        "actual_pilot_size": 1,
        "output_sha256": {"pilot-dev.jsonl": sha256(payload.encode()).hexdigest()},
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert len(read_train_pilot(pilot)[0]) == 1
    with pytest.raises(ValueError, match="Only the train-derived"):
        read_train_pilot(tmp_path / "upstream-test.jsonl")
    row["source_split"] = "test"
    payload = json.dumps(row) + "\n"
    pilot.write_text(payload, encoding="utf-8")
    manifest["output_sha256"]["pilot-dev.jsonl"] = sha256(payload.encode()).hexdigest()
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid train-pilot"):
        read_train_pilot(pilot)
    pilot.write_text("modified contents\n", encoding="utf-8")
    with pytest.raises(ValueError, match="checksum mismatch"):
        read_train_pilot(pilot)


def test_duplicate_case_id_cannot_be_selected():
    rows = [
        {"case_id": "duplicated", "upstream_label": 0},
        {"case_id": "duplicated", "upstream_label": 1},
    ]
    with pytest.raises(ValueError, match="Duplicate"):
        select_balanced(rows, 2)



def test_small_edge_variants_are_explicitly_allowlisted():
    from guardhop.evaluation.wolf_probe import MODEL_FILES

    assert MODEL_FILES == {
        "fp32": "onnx/onnx_fp32/model.onnx",
        "edge-int8-int4": "onnx/int8_int4_embeddings/model.onnx",
    }


def test_legacy_fp32_path_does_not_change():
    from guardhop.evaluation.wolf_probe import MODEL_FILE, MODEL_FILES

    assert MODEL_FILE == MODEL_FILES["fp32"]
