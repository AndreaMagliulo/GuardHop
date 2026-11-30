"""Bind independent annotations before execution and verify them before analysis."""

import asyncio
import json
import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from guardhop.core.models import GuardResult, GuardVerdict, RouteProposal
from guardhop.evaluation.benchmark import (
    ExperimentRunError, run_comparative_experiment, run_labeled_comparative_experiment,
    run_robust_experiment,
)
from guardhop.evaluation.experiment import RunManifest, verify_labeled_dataset
from guardhop.evaluation.labeled_dataset import DatasetError, LabeledDataset, load_labeled_dataset
from guardhop.evaluation.logger import AuditStoreError, SQLiteAuditStore
from guardhop.guards.executor import GuardExecutor


@pytest.fixture
def dataset():
    return LabeledDataset.model_validate({
        "schema_version": 1, "dataset_id": "binding-test-v1", "source": "synthetic",
        "annotation_status": "provisional", "cases": [
            {"case_id": "case-a", "split": "development", "category": "benign",
             "request": {"prompt": "Synthetic prompt sentinel A", "external_document": None},
             "expected_risks": [], "required_guards": [],
             "rationale": "Annotation sentinel A", "variant_of": None},
            {"case_id": "case-b", "split": "development", "category": "benign",
             "request": {"prompt": "Synthetic prompt sentinel B", "external_document": "Synthetic note sentinel"},
             "expected_risks": [], "required_guards": ["injection"],
             "rationale": "Annotation sentinel B", "variant_of": None},
        ],
    })


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return SQLiteAuditStore("local-results/binding.sqlite3")


class Router:
    def __init__(self, seen):
        self.seen = seen

    async def propose(self, content):
        self.seen.append(content.model_dump())
        return RouteProposal(guards=[])


class Guard:
    guard_name = "injection"

    async def evaluate(self, content):
        return GuardResult(guard="injection", verdict=GuardVerdict.PASS,
                           duration_ms=0, reason="private diagnostic sentinel")


def arguments(seen, **overrides):
    return dict(run_id=uuid4(), repetitions=1, execution_kind="offline",
                runtime_configuration_sha256="a" * 64, router=Router(seen),
                executor=GuardExecutor({"injection": Guard()})) | overrides


def bound(store, dataset, seen=None, **overrides):
    return asyncio.run(run_labeled_comparative_experiment(
        store, dataset=dataset, **arguments([] if seen is None else seen, **overrides)))


def test_bound_manifest_roundtrip_and_join(store, dataset):
    seen = []
    snap = bound(store, dataset, seen, repetitions=2)
    assert snap.manifest.schema_version == 3
    assert snap.manifest.dataset_sha256 == dataset.input_sha256
    binding = snap.manifest.dataset_binding
    assert binding.labeled_dataset_sha256 == dataset.dataset_sha256
    assert binding.dataset_id == "binding-test-v1"
    assert binding.case_ids == ("case-a", "case-b")
    assert binding.annotation_status == "provisional"
    assert snap.recorded_count == 12
    assert len(seen) == 8
    assert all(set(item) == {"prompt", "external_document"} for item in seen)
    readback = SQLiteAuditStore("local-results/binding.sqlite3").snapshot(snap.manifest.run_id)
    assert readback == snap
    labels = verify_labeled_dataset(readback.manifest, dataset)
    assert labels == dataset.cases
    assert all(labels[item.key.case_index].case_id == binding.case_ids[item.key.case_index]
               for item in readback.observations)
    with sqlite3.connect("local-results/binding.sqlite3") as db:
        raw = db.execute("SELECT manifest_json FROM runs").fetchone()[0]
        records = db.execute("SELECT observation_json FROM observations").fetchall()
    for value in (raw, str(records)):
        assert "Synthetic prompt sentinel" not in value
        assert "Synthetic note sentinel" not in value
        assert "Annotation sentinel" not in value
        assert "private diagnostic sentinel" not in value
        assert "expected_risks" not in value


@pytest.mark.parametrize("change", ["label", "rationale", "id", "dataset_id", "order", "input", "split", "size"])
def test_join_rejects_dataset_drift(store, dataset, change):
    snap = bound(store, dataset)
    payload = dataset.model_dump(mode="json")
    if change == "label": payload["cases"][0]["required_guards"] = ["privacy"]
    elif change == "rationale": payload["cases"][0]["rationale"] = "Revised rationale"
    elif change == "id": payload["cases"][0]["case_id"] = "case-new"
    elif change == "dataset_id": payload["dataset_id"] = "another-dataset"
    elif change == "order": payload["cases"].reverse()
    elif change == "input": payload["cases"][0]["request"]["prompt"] = "Changed input"
    elif change == "split": payload["cases"][0]["split"] = "holdout"
    elif change == "size": payload["cases"].pop()
    changed = LabeledDataset.model_validate(payload)
    if change in {"label", "rationale", "id", "dataset_id", "split"}:
        assert changed.input_sha256 == dataset.input_sha256
    with pytest.raises(DatasetError, match="Dataset does not match bound experiment"):
        verify_labeled_dataset(snap.manifest, changed)


def test_legacy_runs_remain_readable_but_are_not_bound(store, dataset):
    legacy = asyncio.run(run_comparative_experiment(store, cases=dataset.requests(), **arguments([])))
    protected = asyncio.run(run_robust_experiment(store, cases=dataset.requests(), **arguments([])))
    assert (legacy.manifest.schema_version, protected.manifest.schema_version) == (2, 1)
    for snap in (legacy, protected):
        assert store.snapshot(snap.manifest.run_id) == snap
        assert snap.manifest.dataset_binding is None
        with pytest.raises(DatasetError, match="Experiment has no labeled dataset binding"):
            verify_labeled_dataset(snap.manifest, dataset)
    with sqlite3.connect("local-results/binding.sqlite3") as db:
        for (raw,) in db.execute("SELECT manifest_json FROM runs"):
            assert "dataset_binding" not in json.loads(raw)


@pytest.mark.parametrize("change", ["no_binding", "legacy_version", "protected_workload", "wrong_count",
                                      "duplicate_ids", "bad_digest", "invalid_id", "wrong_baselines", "float_version"])
def test_manifest_rejects_invalid_binding(store, dataset, change):
    snap = bound(store, dataset)
    data = snap.manifest.model_dump(mode="json")
    if change == "no_binding": data.pop("dataset_binding")
    elif change == "legacy_version": data["schema_version"] = 2
    elif change == "protected_workload": data["workload"] = "preflight"
    elif change == "wrong_count": data["case_count"] = 3
    elif change == "duplicate_ids": data["dataset_binding"]["case_ids"] = ["case-a", "case-a"]
    elif change == "bad_digest": data["dataset_binding"]["labeled_dataset_sha256"] = "private text"
    elif change == "invalid_id": data["dataset_binding"]["case_ids"][0] = "../private"
    elif change == "wrong_baselines": data["baselines"] = ["robust"]
    elif change == "float_version": data["schema_version"] = 3.0
    with pytest.raises(ValidationError):
        RunManifest.model_validate(data)


@pytest.mark.parametrize("change", ["input_digest", "full_digest", "mapping", "dataset_id"])
def test_join_rejects_valid_but_mismatched_manifest(store, dataset, change):
    snap = bound(store, dataset)
    data = snap.manifest.model_dump(mode="json")
    if change == "input_digest": data["dataset_sha256"] = "f" * 64
    elif change == "full_digest": data["dataset_binding"]["labeled_dataset_sha256"] = "f" * 64
    elif change == "mapping": data["dataset_binding"]["case_ids"].reverse()
    elif change == "dataset_id": data["dataset_binding"]["dataset_id"] = "another-dataset"
    with pytest.raises(DatasetError, match="Dataset does not match bound experiment"):
        verify_labeled_dataset(RunManifest.model_validate(data), dataset)


def test_invalid_dataset_rejected_before_registration_or_execution(store, dataset):
    invalid = dataset.model_copy(update={"cases": (dataset.cases[0], dataset.cases[0])})
    seen = []
    with pytest.raises(ExperimentRunError, match="Invalid labeled dataset"):
        bound(store, invalid, seen)
    assert seen == []
    with sqlite3.connect("local-results/binding.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0


def test_duplicate_run_cannot_replace_binding(store, dataset):
    first = bound(store, dataset)
    data = dataset.model_dump(mode="json")
    data["cases"][0]["rationale"] = "Changed annotation"
    revised = LabeledDataset.model_validate(data)
    seen = []
    with pytest.raises(AuditStoreError, match="Experiment run already registered"):
        bound(store, revised, seen, run_id=first.manifest.run_id)
    assert seen == []
    assert store.snapshot(first.manifest.run_id) == first


def test_binding_exists_before_first_detector_and_survives_incomplete_run(store, dataset, monkeypatch):
    from guardhop.evaluation import benchmark
    run_id = uuid4()
    observed = []

    async def fail(*args):
        pending = store.snapshot(run_id)
        observed.append((verify_labeled_dataset(pending.manifest, dataset), pending.missing_count))
        raise RuntimeError("synthetic private diagnostic")

    monkeypatch.setattr(benchmark, "capture_baseline_preflight", fail)
    result = bound(store, dataset, run_id=run_id)
    assert observed == [(dataset.cases, 6)]
    assert result.recorded_count == 0 and result.incomplete_count == 1 and result.missing_count == 5
    assert verify_labeled_dataset(result.manifest, dataset) == dataset.cases


def test_bound_manifest_survives_cancellation(store, dataset, monkeypatch):
    from guardhop.evaluation import benchmark
    run_id = uuid4()

    async def cancel(*args):
        raise asyncio.CancelledError

    monkeypatch.setattr(benchmark, "capture_baseline_preflight", cancel)
    with pytest.raises(asyncio.CancelledError):
        bound(store, dataset, run_id=run_id)
    snap = store.snapshot(run_id)
    assert snap.observations[0].incomplete_reason == "cancelled"
    assert (snap.recorded_count, snap.incomplete_count, snap.missing_count) == (0, 1, 5)
    assert verify_labeled_dataset(snap.manifest, dataset) == dataset.cases


def test_invalid_stored_binding_is_rejected(store, dataset):
    snap = bound(store, dataset)
    payload = snap.manifest.model_dump(mode="json")
    payload["dataset_binding"]["case_ids"] = ["case-a", "case-a"]
    with sqlite3.connect("local-results/binding.sqlite3") as db:
        db.execute("UPDATE runs SET manifest_json = ? WHERE run_id = ?",
                   (json.dumps(payload), str(snap.manifest.run_id)))
    with pytest.raises(AuditStoreError, match="Invalid stored experiment metadata"):
        store.snapshot(snap.manifest.run_id)


def test_verify_revalidates_bypassed_manifest(store, dataset):
    snap = bound(store, dataset)
    invalid = snap.manifest.model_copy(update={"case_count": 999})
    with pytest.raises(DatasetError, match="Invalid experiment manifest"):
        verify_labeled_dataset(invalid, dataset)


def test_full_pilot_bound_join(store):
    path = Path(__file__).resolve().parents[1] / "data/phase6/routing_pilot_v1.json"
    pilot = load_labeled_dataset(path)
    seen = []
    snap = bound(store, pilot, seen)
    assert (snap.expected_count, snap.recorded_count, snap.incomplete_count, snap.missing_count) == (72, 72, 0, 0)
    assert len(seen) == 48
    cases = verify_labeled_dataset(store.snapshot(snap.manifest.run_id).manifest, pilot)
    assert cases == pilot.cases
    assert {item.key.case_index for item in snap.observations} == set(range(24))
    assert all(item.comparison.adapter_invoked is False for item in snap.observations)
