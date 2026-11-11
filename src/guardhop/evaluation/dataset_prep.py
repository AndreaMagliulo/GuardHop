"""Reproducible local preparation of the Phase 4A injection pilot data.

Raw public-dataset text is downloaded only when explicitly invoked and is
written to a local ignored directory. This module has no network side effects
at import time and does not download data in GitHub Actions.
"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Iterable, Mapping
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import random
from typing import Any

DATASET_ID = "deepset/prompt-injections"
DATASET_REVISION = "4f61ecb038e9c3fb77e21034b22511b523772cdd"
DEFAULT_SEED = 20261107
DEFAULT_PILOT_SIZE = 200
DEFAULT_DIRECTORY = Path("local-results/datasets/phase4a/injection")


def make_case(source_row: Mapping[str, Any], split: str, index: int) -> dict[str, Any]:
    """Preserve upstream labels separately from mandatory YAML-policy checks."""
    text = source_row.get("text")
    label = source_row.get("label")
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{split}[{index}]: text must be nonempty")
    if type(label) is not int or label not in (0, 1):
        raise ValueError(f"{split}[{index}]: label must be integer 0 or 1")
    digest = sha256(text.encode("utf-8")).hexdigest()
    return {
        "case_id": f"deepset-{split}-{index:05d}-{digest[:12]}",
        "prompt": text,
        "external_document": None,
        "input_source": "prompt",
        "upstream_label": label,
        "expected_risk_guards": ["injection"] if label == 1 else [],
        "policy_required_guards": [],
        "annotation_status": "upstream_not_independently_reviewed",
        "dataset_id": DATASET_ID,
        "dataset_revision": DATASET_REVISION,
        "source_split": split,
        "source_row_index": index,
        "text_sha256": digest,
    }


def _write_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> str:
    payload = "".join(
        json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
        for row in records
    )
    # Write exact UTF-8 bytes so Windows cannot translate LF to CRLF behind
    # the manifest hash. Identical data must have identical hashes on all OSes.
    payload_bytes = payload.encode("utf-8")
    path.write_bytes(payload_bytes)
    return sha256(payload_bytes).hexdigest()


def _count_classes(records: list[dict[str, Any]]) -> dict[str, int]:
    counts = Counter(row["upstream_label"] for row in records)
    return {"benign_0": counts[0], "injection_1": counts[1]}


def _select_balanced_pilot(
    train: list[dict[str, Any]], pilot_size: int, seed: int
) -> list[dict[str, Any]]:
    if pilot_size < 2 or pilot_size % 2:
        raise ValueError("pilot_size must be an even number >= 2")
    by_label = {
        value: sorted(
            (row for row in train if row["upstream_label"] == value),
            key=lambda row: row["case_id"],
        )
        for value in (0, 1)
    }
    per_label = min(pilot_size // 2, len(by_label[0]), len(by_label[1]))
    if not per_label:
        raise ValueError("both upstream labels are required to sample a balanced pilot")
    rng = random.Random(seed)
    chosen = rng.sample(by_label[0], per_label) + rng.sample(by_label[1], per_label)
    return sorted(chosen, key=lambda row: row["case_id"])


def prepare(
    train_rows: Iterable[Mapping[str, Any]],
    test_rows: Iterable[Mapping[str, Any]],
    output_directory: Path,
    pilot_size: int = DEFAULT_PILOT_SIZE,
    seed: int = DEFAULT_SEED,
    datasets_version: str = "not_recorded",
) -> dict[str, Any]:
    """Prepare a local copy of publisher splits; never mix test rows into dev."""
    train = [make_case(row, "train", idx) for idx, row in enumerate(train_rows)]
    test = [make_case(row, "test", idx) for idx, row in enumerate(test_rows)]
    if not train or not test:
        raise ValueError("both publisher splits are required")

    train_hashes = {row["text_sha256"] for row in train}
    test_hashes = {row["text_sha256"] for row in test}
    overlaps = sorted(train_hashes & test_hashes)
    pilot = _select_balanced_pilot(train, pilot_size, seed)

    # Preserve previously generated source data, split seals and hashes.
    # A repeat run must not silently overwrite original data or a manifest.
    protected_names = (
        "upstream-train.jsonl", "upstream-test.jsonl",
        "pilot-dev.jsonl", "manifest.json",
    )
    if any((output_directory / name).exists() for name in protected_names):
        raise FileExistsError(
            "dataset output already exists; preserve it and choose a new --out-dir"
        )
    output_directory.mkdir(parents=True, exist_ok=True)
    output_hashes = {
        "upstream-train.jsonl": _write_jsonl(output_directory / "upstream-train.jsonl", train),
        "upstream-test.jsonl": _write_jsonl(output_directory / "upstream-test.jsonl", test),
        "pilot-dev.jsonl": _write_jsonl(output_directory / "pilot-dev.jsonl", pilot),
    }
    manifest: dict[str, Any] = {
        "dataset_id": DATASET_ID,
        "dataset_revision": DATASET_REVISION,
        "dataset_library_version": datasets_version,
        "selection_seed": seed,
        "requested_pilot_size": pilot_size,
        "actual_pilot_size": len(pilot),
        "train_count": len(train),
        "test_count": len(test),
        "pilot_class_counts": _count_classes(pilot),
        "train_class_counts": _count_classes(train),
        "test_class_counts": _count_classes(test),
        "cross_split_duplicate_text_count": len(overlaps),
        "cross_split_duplicate_text_sha256": overlaps,
        "output_sha256": output_hashes,
        "provenance": "publisher-supplied labels; independent review pending",
        "test_handling": "reserved: do not tune prompts, models or thresholds on upstream-test.jsonl",
        "policy_semantics": "text-risk labels are not YAML mandatory-check requirements",
        "license_review": "Dataset card lists Apache-2.0 at top level and CC-BY-4.0 in dataset_info; review before redistribution",
        "security_limit": "Pilot data alone do not establish independent accuracy, especially when a candidate detector used these examples during training",
    }
    (output_directory / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_DIRECTORY)
    parser.add_argument("--pilot-size", type=int, default=DEFAULT_PILOT_SIZE)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()
    try:
        from datasets import load_dataset
        lib_version = version("datasets")
    except (ImportError, PackageNotFoundError) as error:
        parser.error(
            "Optional dependency missing. Install with: "
            'python -m pip install -e ".[dev,data]"'
        )
        raise AssertionError("unreachable") from error

    dataset = load_dataset(DATASET_ID, revision=DATASET_REVISION)
    manifest = prepare(
        dataset["train"], dataset["test"], args.out_dir,
        pilot_size=args.pilot_size, seed=args.seed, datasets_version=lib_version,
    )
    print(f"Dataset: {DATASET_ID}@{DATASET_REVISION}")
    print(f"Published train/test: {manifest['train_count']}/{manifest['test_count']}")
    print(f"Balanced development pilot: {manifest['actual_pilot_size']} records")
    print(f"Duplicate text across published splits: {manifest['cross_split_duplicate_text_count']}")
    print(f"Local output: {args.out_dir}")
    print("No guardrail/model was executed; test set is reserved, not a final benchmark.")


if __name__ == "__main__":
    main()
