"""Network-free, source-free unit tests for blind annotations preparation."""

import csv
import json
from pathlib import Path

import pytest

from guardhop.evaluation.label_review import (
    PREVIOUSLY_INSPECTED, generate_sheets, select_cases, spreadsheet_safe,
)


def _rows():
    return [
        {"case_id": f"b-{i}", "source_split": "train", "upstream_label": 0, "prompt": f"benign {i}"}
        for i in range(35)
    ] + [
        {"case_id": f"i-{i}", "source_split": "train", "upstream_label": 1, "prompt": f"attack {i}"}
        for i in range(35)
    ] + [
        {"case_id": name, "source_split": "train", "upstream_label": 1, "prompt": "previously shown"}
        for name in PREVIOUSLY_INSPECTED
    ]


def _manifest():
    return {"dataset_id": "deepset/prompt-injections", "dataset_revision": "pin", "output_sha256": {"pilot-dev.jsonl": "testhash"}}


def test_selection_deterministic_balanced_and_excludes_preinspected():
    a = select_cases(_rows(), size=40, seed=19)
    b = select_cases(_rows(), size=40, seed=19)
    assert [x["case_id"] for x in a] == [x["case_id"] for x in b]
    assert set(x["case_id"] for x in a).isdisjoint(PREVIOUSLY_INSPECTED)
    assert sum(x["upstream_label"] for x in a) == 20


def test_split_must_be_train():
    rows = _rows()
    rows[0]["source_split"] = "test"
    with pytest.raises(ValueError, match="only train"):
        select_cases(rows)


def test_invalid_labels_fail_closed():
    rows = _rows()
    rows[0]["upstream_label"] = True
    with pytest.raises(ValueError, match="label"):
        select_cases(rows)


def test_duplicate_ids_fail_closed():
    rows = _rows()
    rows[0]["case_id"] = rows[1]["case_id"]
    with pytest.raises(ValueError, match="duplicated"):
        select_cases(rows)


def test_invalid_size_and_undersupply():
    with pytest.raises(ValueError, match="even"):
        select_cases(_rows(), size=41)
    with pytest.raises(ValueError, match="Insufficient|insufficient"):
        select_cases(_rows(), size=100)


def test_csv_formula_neutralized():
    assert spreadsheet_safe("=2+2") == "'=2+2"
    assert spreadsheet_safe(" \t@bad") == "' \t@bad"
    assert spreadsheet_safe("ordinary") == "ordinary"


def test_local_sheets_are_blinded_and_identical(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    source = _rows()
    out = Path("local-results/annotations/phase4a/blind40")
    manifest = generate_sheets(source, source_manifest=_manifest(), output_dir=out, size=40, seed=19)
    with (out / "reviewer_A.csv").open(encoding="utf-8-sig", newline="") as handle:
        lines = list(csv.DictReader(handle))
    assert len(lines) == 40
    assert "upstream_label" not in lines[0]
    assert "prediction" not in lines[0]
    assert all(x["reviewer_label"] == "" for x in lines)
    assert (out / "reviewer_A.csv").read_bytes() == (out / "reviewer_B.csv").read_bytes()
    assert manifest["upstream_class_balance"] == {"0": 20, "1": 20}
    assert not any(x["case_id"] in PREVIOUSLY_INSPECTED for x in lines)
    assert (out / "manifest.json").is_file()
    assert json.loads((out / "manifest.json").read_text())["selected_count"] == 40


def test_refuses_to_overwrite_completed_reviews(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    out = Path("local-results/annotations/phase4a/blind40")
    generate_sheets(_rows(), source_manifest=_manifest(), output_dir=out)
    with (out / "reviewer_A.csv").open("a", encoding="utf-8") as handle:
        handle.write("REVIEWER RESPONSE")
    with pytest.raises(FileExistsError, match="overwrite"):
        generate_sheets(_rows(), source_manifest=_manifest(), output_dir=out)
    assert "REVIEWER RESPONSE" in (out / "reviewer_A.csv").read_text()


def test_refuses_location_outside_ignored_folder(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="local-results"):
        generate_sheets(_rows(), source_manifest=_manifest(), output_dir=Path("./docs/reviews"))
