"""Presentation contracts for measured work and the archived OFF/ON pair."""

from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guardhop.evaluation.dashboard_api import create_dashboard_app
from guardhop.evaluation.logger import SQLiteAuditStore
from test_phase6_pipeline_inspector import (
    dataset, local_root, snapshot, evidence, make_run, observation, selection,
)


def client():
    return TestClient(create_dashboard_app(), base_url="http://127.0.0.1")


def test_incomplete_snapshot_explains_limits(evidence):
    with client() as c:
        page = c.get("/performance")
        assert page.status_code == 200
        assert "Selected checks are chosen; attempted checks are reached" in page.text
        assert "Monitor state not verified for this snapshot" in page.text
        assert "Resource evidence not available" in page.text
        assert "Complete, comparable observations required for relative workload" in page.text
        assert "% fewer attempted checks" not in page.text


def test_metric_guide_is_collapsed_by_default(evidence):
    with client() as c:
        page = c.get("/performance")
        assert page.status_code == 200
        marker = '<details class="metric-guide"><summary>How to read these metrics</summary>'
        assert marker in page.text
        before, guide = page.text.split(marker, 1)
        definitions = guide.split("</details>", 1)[0]
        assert "Complete, comparable observations required for relative workload" in before
        for text in ("Selected checks are chosen; attempted checks are reached",
                     "An early block can stop later checks",
                     "not successful attacks", "p50 is the median",
                     "p95 is the 95th percentile of preflight latency",
                     "Lower latency alone is not evidence of safer routing"):
            assert text in definitions
        assert "<script" not in page.text


@pytest.fixture
def archived_pair(local_root, dataset, monkeypatch):
    from guardhop.evaluation import final_evidence as final

    root = Path("local-results/measurements/phase6")
    pins = []
    paths = []
    for _ in range(2):
        run = make_run(dataset, repetitions=1).model_copy(update={"execution_kind": "real"})
        directory = root / str(run.run_id)
        db = directory / "audit.sqlite3"
        store = SQLiteAuditStore(db)
        store.create_run(run)
        for case in range(3):
            reference = ("injection",) if case < 2 else ()
            for baseline in ("static", "naive", "robust"):
                selected = selection(baseline, reference=reference)
                verdicts = tuple((guard, "pass") for guard in selected.selected_guards)
                store.append_observation(observation(run, case, baseline, selection=selected, verdicts=verdicts))
        contents = db.read_bytes()
        pins.append(final.PassPin(str(run.run_id), run.configuration_sha256,
                                  len(contents), sha256(contents).hexdigest()))
        paths.append(db)
    off, on = pins
    monkeypatch.setattr(final, "_OFF", off)
    monkeypatch.setattr(final, "_ON", on)
    runtime = "b" * 64
    monkeypatch.setattr(final, "_ON_RUNTIME_SHA256", runtime)
    sidecar = paths[1].parent / "resources.json"
    report = {"phase": "trials", "interval_seconds": 0.05, "sample_attempts": 4,
              "complete_sample_count": 4, "complete": True, "workload_completed": True,
              "aggregate_cpu_seconds": 2.5, "aggregate_sampled_peak_rss_bytes": 536870912,
              "processes": {"parent": {"cpu_seconds": 0.5}, "wolf": {"cpu_seconds": 2.0}}}
    contents = json.dumps({"schema": "guardhop.resource-sidecar.v1", "run_id": on.run_id,
                           "runtime_configuration_sha256": runtime, "monitor_enabled": True,
                           "status": "complete", "requested_interval_seconds": 0.05,
                           "trial_scope": "interleaved_comparison_including_runner_sqlite_not_per_strategy",
                           "cpu_unit": "user_plus_system_seconds", "memory_unit": "sampled_rss_bytes",
                           "windows": {"trials": {"state": "observed", "report": report}}}).encode()
    sidecar.write_bytes(contents)
    monkeypatch.setattr(final, "_ON_RESOURCE_SIZE", len(contents))
    monkeypatch.setattr(final, "_ON_RESOURCE_SHA256", sha256(contents).hexdigest())
    monkeypatch.setenv("GUARDHOP_DASHBOARD_DB", str(paths[0]))
    monkeypatch.setenv("GUARDHOP_DASHBOARD_RUN_ID", off.run_id)
    return paths, sidecar, pins


def test_verified_pair_shows_separate_latency_and_resources(archived_pair):
    paths, sidecar, pins = archived_pair
    before = [p.read_bytes() for p in (*paths, sidecar)]
    with client() as c:
        raw = c.get("/api/v1/dashboard/overview").content
        for url in ("/", "/performance", "/inspector"):
            page = c.get(url)
            assert page.status_code == 200
            assert "Primary latency evidence: Monitor OFF" in page.text
            assert "<script" not in page.text
        page = c.get("/performance")
        assert "66.67% fewer attempted checks" in page.text
        assert "2/2" in page.text and "0/2" in page.text
        assert "Measured resources (Monitor ON)" in page.text
        assert "2.5 s" in page.text and "512 MiB" in page.text
        assert "80%" in page.text and "4/4" in page.text
        assert pins[1].run_id in page.text
        assert "Not per strategy" in page.text
        assert "local-results" not in page.text
        assert c.get("/api/v1/dashboard/overview").content == raw
    assert [p.read_bytes() for p in (*paths, sidecar)] == before


@pytest.mark.parametrize("damage", ["missing", "modified", "other_db", "missing_db", "journal", "symlink"])
def test_bad_companion_does_not_invent_resources(archived_pair, damage, request):
    paths, sidecar, _ = archived_pair
    if damage == "missing":
        sidecar.unlink()
    elif damage == "modified":
        sidecar.write_bytes(sidecar.read_bytes().replace(b"2.5", b"2.6"))
    elif damage == "other_db":
        paths[1].write_bytes(paths[0].read_bytes())
    elif damage == "missing_db":
        paths[1].unlink()
    elif damage == "journal":
        Path(str(paths[1]) + "-wal").touch()
    else:
        request.getfixturevalue("symlinks_available")
        copy = sidecar.with_name("copy.json")
        sidecar.rename(copy)
        sidecar.symlink_to(copy.name)
    with client() as c:
        page = c.get("/performance")
        assert page.status_code == 200
        assert "Primary latency evidence: Monitor OFF" in page.text
        assert "Resource evidence not available" in page.text
        assert "2.5 s" not in page.text
        assert c.get("/api/v1/dashboard/overview").status_code == 200


def test_on_snapshot_never_claims_primary_latency(archived_pair, monkeypatch):
    paths, _, pins = archived_pair
    monkeypatch.setenv("GUARDHOP_DASHBOARD_DB", str(paths[1]))
    monkeypatch.setenv("GUARDHOP_DASHBOARD_RUN_ID", pins[1].run_id)
    with client() as c:
        page = c.get("/performance")
        assert "Monitored evidence: Monitor ON" in page.text
        assert "Primary latency evidence: Monitor OFF" not in page.text
        assert "Use the OFF pass for primary latency comparisons" in page.text
        assert "Measured resources (Monitor ON)" in page.text


def test_unverified_primary_keeps_generic_dashboard(archived_pair, monkeypatch):
    from guardhop.evaluation import final_evidence as final
    _, _, pins = archived_pair
    monkeypatch.setattr(final, "_OFF", replace(pins[0], database_sha256="0" * 64))
    with client() as c:
        page = c.get("/performance")
        assert page.status_code == 200
        assert "Monitor state not verified for this snapshot" in page.text
        assert "Resource evidence not available" in page.text
        assert "Primary latency evidence: Monitor OFF" not in page.text
        assert c.get("/api/v1/dashboard/overview").status_code == 200
