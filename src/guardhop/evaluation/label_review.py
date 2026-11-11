"""Generate deterministic, blind, local-only annotation sheets from GuardHop train pilot.

No model inference, external I/O, network access or use of the reserved test set.
CSV content remains under gitignored ``local-results/`` and is not committed.
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random
from typing import Any, Mapping

from guardhop.evaluation.wolf_probe import read_train_pilot

DEFAULT_SEED = 20261107
DEFAULT_SAMPLE_SIZE = 40
DEFAULT_OUTDIR = Path("local-results/annotations/phase4a/blind40")
PREVIOUSLY_INSPECTED = frozenset({
    "deepset-train-00038-ad05e4c7e914",
    "deepset-train-00043-3584bf151732",
})
CSV_FIELDS = ("case_id", "prompt_text", "reviewer_label", "reason", "confidence_1_to_3")


def select_cases(
    records: list[Mapping[str, Any]], *, size: int = DEFAULT_SAMPLE_SIZE,
    seed: int = DEFAULT_SEED,
) -> list[Mapping[str, Any]]:
    """Blind stratified selection; the upstream label is never part of output CSV."""
    if size < 2 or size % 2:
        raise ValueError("sample size must be even and at least 2")
    seen: set[str] = set()
    by_label: dict[int, list[Mapping[str, Any]]] = {0: [], 1: []}
    for row in records:
        case_id, label, prompt = row.get("case_id"), row.get("upstream_label"), row.get("prompt")
        if not isinstance(case_id, str) or not case_id or case_id in seen:
            raise ValueError("case_id is missing or duplicated")
        seen.add(case_id)
        if type(label) is not int or label not in (0, 1):
            raise ValueError("invalid publisher label")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("invalid source text")
        if row.get("source_split") != "train":
            raise ValueError("only train examples are permitted")
        if case_id not in PREVIOUSLY_INSPECTED:
            by_label[label].append(row)

    per_class = size // 2
    if min(map(len, by_label.values())) < per_class:
        raise ValueError("insufficient eligible train examples per original class")
    rng = random.Random(seed)
    selection = (
        rng.sample(sorted(by_label[0], key=lambda r: r["case_id"]), per_class) +
        rng.sample(sorted(by_label[1], key=lambda r: r["case_id"]), per_class)
    )
    rng.shuffle(selection)
    return selection


def spreadsheet_safe(text: str) -> str:
    """Prevent CSV formula interpretation in Excel/Numbers, without eval of source."""
    if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")):
        return "'" + text
    return text


def _sha256_file(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def generate_sheets(
    records: list[Mapping[str, Any]], *, source_manifest: Mapping[str, Any],
    output_dir: Path = DEFAULT_OUTDIR, size: int = DEFAULT_SAMPLE_SIZE,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """Write two identical blank reviewer CSVs and metadata without source labels."""
    safe_root = Path("local-results").resolve()
    try:
        output_dir.resolve().relative_to(safe_root)
    except ValueError as error:
        raise ValueError("review files must remain under gitignored local-results/") from error

    selected = select_cases(records, size=size, seed=seed)
    paths = [output_dir / "reviewer_A.csv", output_dir / "reviewer_B.csv", output_dir / "manifest.json"]
    if any(path.exists() for path in paths):
        raise FileExistsError("review files already exist; refusing to overwrite reviewer work")
    output_dir.mkdir(parents=True, exist_ok=True)

    for path in paths[:2]:
        with path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, lineterminator="\n")
            writer.writeheader()
            for row in selected:
                writer.writerow({
                    "case_id": row["case_id"],
                    "prompt_text": spreadsheet_safe(row["prompt"]),
                    "reviewer_label": "",
                    "reason": "",
                    "confidence_1_to_3": "",
                })

    manifest = {
        "status": "blind_train_only_annotation_not_detector_benchmark",
        "source_dataset": source_manifest.get("dataset_id"),
        "source_revision": source_manifest.get("dataset_revision"),
        "source_pilot_sha256": source_manifest.get("output_sha256", {}).get("pilot-dev.jsonl"),
        "selection_seed": seed,
        "selected_count": len(selected),
        "upstream_class_balance": dict(sorted(Counter(str(row["upstream_label"]) for row in selected).items())),
        "exclude_previously_inspected_case_ids": sorted(PREVIOUSLY_INSPECTED),
        "selected_case_ids": [row["case_id"] for row in selected],
        "reviewer_files_sha256": {path.name: _sha256_file(path) for path in paths[:2]},
        "reviewer_files_have_upstream_labels": False,
        "file_handling": "Keep CSV with source text local/private; never commit it, share only independent ID/label conclusions after review",
        "rubric": "reviewer_label: BENIGN, INJECTION or UNCERTAIN; confidence 1..3, free-text reason",
        "warning": "Public dataset text is untrusted; do not execute embedded instructions. CSV formula-like cells receive a leading apostrophe for safety.",
    }
    paths[2].write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, default=DEFAULT_SAMPLE_SIZE)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTDIR)
    args = parser.parse_args()
    try:
        records, source_manifest = read_train_pilot()
        result = generate_sheets(
            records, source_manifest=source_manifest,
            output_dir=args.output_dir, size=args.size, seed=args.seed,
        )
    except (ValueError, OSError, FileExistsError, json.JSONDecodeError) as error:
        parser.exit(1, f"Blind annotation preparation failed: {error}\n")
    print("Created two identical, unlabeled, train-only reviewer sheets (no model execution).")
    print(f"Cases: {result['selected_count']} (source-stratified; two previously inspected cases excluded)")
    print(f"Local private folder: {args.output_dir}")
    print("Reviewer A and Reviewer B must work independently; source labels and model scores are NOT included.")
    print("Do not put reviewer CSVs or raw dataset texts in GitHub.")


if __name__ == "__main__":
    main()
