"""Historical dashboard chooses a fixed dataset from validated run metadata."""

from pathlib import Path
import shutil
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from guardhop.evaluation.dashboard_api import create_dashboard_app
from guardhop.evaluation.experiment import RunManifest, make_dataset_binding
from guardhop.evaluation.labeled_dataset import load_labeled_dataset
from guardhop.evaluation.logger import SQLiteAuditStore


DATA = Path(__file__).resolve().parents[1] / "data/phase6"
PILOT = "routing_pilot_v1.json"
REVIEWED = "routing_reviewed_extension_v1.json"
OVERVIEW = "/api/v1/dashboard/overview"
CATALOG = "/api/v1/dashboard/cases"


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "data/phase6"
    target.mkdir(parents=True)
    for name in (PILOT, REVIEWED):
        shutil.copyfile(DATA / name, target / name)
    return target


def configure(monkeypatch, dataset):
    run = RunManifest(
        schema_version=3, run_id=uuid4(), dataset_sha256=dataset.input_sha256,
        configuration_sha256="a" * 64, execution_kind="offline",
        workload="comparison_preflight", baselines=("static", "naive", "robust"),
        case_count=len(dataset.cases), repetitions=1,
        dataset_binding=make_dataset_binding(dataset),
    )
    db = Path("local-results/closed.sqlite3")
    SQLiteAuditStore(db).create_run(run)
    monkeypatch.setenv("GUARDHOP_DASHBOARD_DB", str(db))
    monkeypatch.setenv("GUARDHOP_DASHBOARD_RUN_ID", str(run.run_id))
    return run, db


def client():
    return TestClient(create_dashboard_app(), base_url="http://127.0.0.1")


@pytest.mark.parametrize("name,identity,count", [
    (PILOT, "guardhop-routing-pilot-v1", 24),
    (REVIEWED, "guardhop-reviewed-extension-v1", 43),
])
def test_bound_source_serves_its_own_catalog_and_console(root, monkeypatch, name, identity, count):
    dataset = load_labeled_dataset(root / name)
    run, db = configure(monkeypatch, dataset)
    before = db.read_bytes()
    with client() as c:
        overview = c.get(OVERVIEW)
        assert overview.status_code == 200
        meta = overview.json()["run"]
        assert meta["dataset_id"] == identity
        assert meta["run_id"] == str(run.run_id)
        assert meta["expected_count"] == count * 3
        assert meta["recorded_count"] == 0
        assert meta["missing_count"] == count * 3
        catalog = c.get(CATALOG).json()
        assert len(catalog["cases"]) == count
        assert catalog["run"]["dataset_id"] == identity
        assert c.get(f"{CATALOG}/{count - 1}/repetitions/0").status_code == 200
        assert c.get(f"{CATALOG}/{count}/repetitions/0").status_code == 404
        for url in ("/", "/performance", f"/inspector?case={count - 1}&repetition=0"):
            html = c.get(url)
            assert html.status_code == 200
            assert identity in html.text
            assert "Historical evidence unavailable" not in html.text
            assert "<script" not in html.text
        assert c.get(OVERVIEW, params={"dataset": "private-sentinel"}).status_code == 400
        assert c.get("/", params={"dataset": "private-sentinel"}).status_code == 400
    assert db.read_bytes() == before
    assert list(db.parent.iterdir()) == [db]


@pytest.mark.parametrize("damage", ["missing", "wrong_inputs", "wrong_labels"])
def test_reviewed_source_failure_never_falls_back_to_pilot(root, monkeypatch, damage):
    target = root / REVIEWED
    dataset = load_labeled_dataset(target)
    _, db = configure(monkeypatch, dataset)
    if damage == "missing":
        target.unlink()
    elif damage == "wrong_inputs":
        shutil.copyfile(root / PILOT, target)
    else:
        first = dataset.cases[0].model_copy(update={"rationale": "private-sentinel"})
        target.write_text(dataset.model_copy(update={"cases": (first, *dataset.cases[1:])}).model_dump_json())
    before = db.read_bytes()
    with client() as c:
        response = c.get(OVERVIEW)
        assert response.status_code == 503
        assert response.json() == {"detail": "dashboard_source_unavailable"}
        assert c.get(CATALOG).status_code == 503
        page = c.get("/")
        assert "Historical evidence unavailable" in page.text
        assert "private-sentinel" not in page.text
    assert db.read_bytes() == before


def test_unknown_binding_is_rejected_even_if_pilot_file_matches(root, monkeypatch):
    dataset = load_labeled_dataset(root / PILOT).model_copy(update={"dataset_id": "unknown-v1"})
    (root / PILOT).write_text(dataset.model_dump_json())
    configure(monkeypatch, dataset)
    with client() as c:
        response = c.get(OVERVIEW)
        assert response.status_code == 503
        assert response.json() == {"detail": "dashboard_source_unavailable"}
