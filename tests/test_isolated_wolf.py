"""Network-free process-worker tests: no Hugging Face model is loaded."""

from __future__ import annotations

import asyncio
import time

import pytest

from guardhop.core.models import GuardInput, GuardVerdict
from guardhop.guards.isolated_wolf import IsolatedWolfScorer
from guardhop.guards.wolf import DEFAULT_WOLF_SHA, WolfInjectionGuard


def fake_worker(conn, revision, variant, threads):
    """Picklable cross-platform fake, owned by this test module only."""
    try:
        conn.send(("ready", revision))
        while True:
            command, payload = conn.recv()
            if command == "stop":
                break
            if command == "score":
                if payload == "slow":
                    time.sleep(4)
                elif payload == "broken":
                    conn.send(("error", "synthetic"))
                    continue
                conn.send(("ok", 0.98 if payload == "attack" else 0.02))
    except (EOFError, BrokenPipeError):
        pass
    finally:
        conn.close()


def fake_bad_start_worker(conn, revision, variant, threads):
    conn.send(("init_error", "fake only"))
    conn.close()


def _scorer(**kw):
    settings = {
        "worker_target": fake_worker, "startup_seconds": 8.0,
        "inference_seconds": 1.0, "busy_seconds": 0.5,
    }
    settings.update(kw)
    return IsolatedWolfScorer(**settings)


def test_spawn_worker_handles_multiple_calls_and_shutdown():
    with _scorer() as scorer:
        assert scorer.is_open
        assert scorer("normal") == 0.02
        assert scorer("attack") == 0.98
    assert not scorer.is_open
    with pytest.raises(RuntimeError, match="not available"):
        scorer("normal")


def test_hard_timeout_terminates_process_and_invalidates_scorer():
    with _scorer(inference_seconds=0.10) as scorer:
        with pytest.raises(TimeoutError, match="timed out"):
            scorer("slow")
        assert not scorer.is_open
        with pytest.raises(RuntimeError, match="not available"):
            scorer("normal")


def test_worker_error_is_nonpass_and_no_raw_text_in_reason():
    with _scorer() as scorer:
        verdict = asyncio.run(WolfInjectionGuard(scorer).evaluate(GuardInput(prompt="broken")))
        assert verdict.verdict == GuardVerdict.ERROR
        assert "broken" not in verdict.reason
        assert not scorer.is_open


def test_process_worker_integrates_with_async_guard_contract():
    with _scorer() as scorer:
        verdict = asyncio.run(WolfInjectionGuard(scorer).evaluate(GuardInput(prompt="attack")))
        assert verdict.verdict == GuardVerdict.BLOCK


def test_bad_start_fails_closed_without_leaking_internal_error():
    with pytest.raises(RuntimeError, match="initialization failed"):
        IsolatedWolfScorer(
            worker_target=fake_bad_start_worker, startup_seconds=8.0,
        )


@pytest.mark.parametrize("kwargs", [
    {"revision": "main"}, {"variant": "malicious"},
    {"threads": 0}, {"threads": True},
    {"startup_seconds": 0}, {"inference_seconds": float("inf")},
    {"busy_seconds": -1}, {"on_worker_started": 1},
])
def test_invalid_worker_configuration_rejected_before_spawn(kwargs):
    with pytest.raises(ValueError):
        _scorer(**kwargs)


def test_process_timeout_is_explicit_timeout_verdict_and_worker_is_killed():
    with _scorer(inference_seconds=0.10) as scorer:
        verdict = asyncio.run(WolfInjectionGuard(scorer).evaluate(GuardInput(prompt="slow")))
        assert verdict.verdict == GuardVerdict.TIMEOUT
        assert verdict.reason == "wolf_detector_deadline_exceeded"
        assert not scorer.is_open


def test_worker_pid_is_read_only_and_available_only_while_open():
    with _scorer() as scorer:
        assert isinstance(scorer.worker_pid, int)
        assert scorer.worker_pid > 0
        with pytest.raises(AttributeError):
            scorer.worker_pid = 1
    assert scorer.worker_pid is None

def test_real_worker_loss_is_not_attributed_to_another_process():
    pytest.importorskip("psutil")
    import os
    from guardhop.evaluation.resource_monitor import ResourceWindow, capture_process_identity

    with _scorer(inference_seconds=0.10) as scorer:
        worker = capture_process_identity(scorer.worker_pid)
        parent = capture_process_identity(os.getpid())
        with ResourceWindow("trials", {"parent": parent, "wolf": worker}) as window:
            with pytest.raises(TimeoutError):
                scorer("slow")
        assert scorer.worker_pid is None
    report = window.report
    assert not report.complete
    assert report.aggregate_cpu_seconds is None
    assert report.processes["wolf"].cpu_seconds is None
    assert report.processes["wolf"].sampled_peak_rss_bytes > 0
    errors = report.processes["wolf"].errors
    assert errors.get("process_missing", 0) + errors.get("identity_changed", 0) >= 1


def test_real_worker_success_keeps_both_roles_observable():
    pytest.importorskip("psutil")
    import os
    from guardhop.evaluation.resource_monitor import ResourceWindow, capture_process_identity

    with _scorer() as scorer:
        with ResourceWindow("warmup", {
            "parent": capture_process_identity(os.getpid()),
            "wolf": capture_process_identity(scorer.worker_pid),
        }) as window:
            assert scorer("normal") == 0.02
        assert scorer.is_open
    report = window.report
    assert report.complete and report.aggregate_cpu_seconds >= 0
    assert report.aggregate_sampled_peak_rss_bytes > 0


def test_resource_window_preserves_comparative_runner_outcomes(tmp_path, monkeypatch):
    """Use the real comparison, persistence and worker seams, with fake scoring."""
    pytest.importorskip("psutil")
    import os
    from uuid import uuid4
    from guardhop.core.models import ChatRequest
    from guardhop.evaluation.benchmark import run_comparative_experiment
    from guardhop.evaluation.logger import SQLiteAuditStore
    from guardhop.evaluation.resource_monitor import ResourceWindow, capture_process_identity
    from guardhop.guards.prototype import build_phase4b_executor
    from guardhop.router.security_router import HeuristicSecurityRouter

    monkeypatch.chdir(tmp_path)
    store = SQLiteAuditStore("local-results/measurements/resource-fixture.sqlite3")
    cases = (ChatRequest(prompt="Synthetic note A"),
             ChatRequest(prompt="Summarize this note", external_document="Synthetic note B"))

    def project(snapshot):
        assert snapshot.recorded_count == snapshot.expected_count == 12
        assert snapshot.incomplete_count == snapshot.missing_count == 0
        results = {}
        for observation in snapshot.observations:
            record = observation.comparison.model_dump(mode="json")
            record.pop("trace_id")
            record.pop("preflight_duration_ms")
            for result in record["guard_results"]:
                result.pop("duration_ms")
            key = observation.key
            results[(key.case_index, key.repetition_index, key.baseline)] = record
        return results

    with _scorer() as scorer:
        executor = build_phase4b_executor(scorer)

        def run():
            return asyncio.run(run_comparative_experiment(
                store, run_id=uuid4(), cases=cases, repetitions=2, execution_kind="offline",
                runtime_configuration_sha256="a" * 64, router=HeuristicSecurityRouter(), executor=executor,
            ))

        expected = project(run())
        with ResourceWindow("trials", {
            "parent": capture_process_identity(os.getpid()),
            "wolf": capture_process_identity(scorer.worker_pid),
        }) as window:
            actual = project(run())
        assert actual == expected
        assert all(not record["adapter_invoked"] for record in actual.values())
        assert window.report.complete and window.report.workload_completed
        assert scorer.is_open


def fake_gated_start_worker(conn, revision, variant, threads, gate):
    if gate.wait(5):
        fake_worker(conn, revision, variant, threads)
    else:
        conn.close()


def test_start_observer_runs_once_before_ready_and_exposes_owned_pid():
    import multiprocessing as mp
    from functools import partial

    gate = mp.get_context("spawn").Event()
    observed = []

    def started(pid):
        assert pid in {child.pid for child in mp.active_children()}
        observed.append(pid)
        gate.set()  # The worker cannot signal ready until this observer runs.

    with _scorer(worker_target=partial(fake_gated_start_worker, gate=gate),
                 on_worker_started=started) as scorer:
        assert observed == [scorer.worker_pid]
        assert scorer("normal") == 0.02
    assert observed[0] not in {child.pid for child in mp.active_children()}


@pytest.mark.parametrize("error_type", [RuntimeError, KeyboardInterrupt])
def test_start_observer_failure_cleans_owned_worker(error_type):
    import multiprocessing as mp

    observed = []

    def started(pid):
        observed.append(pid)
        raise error_type("observer failure")

    with pytest.raises(error_type, match="observer failure"):
        _scorer(on_worker_started=started)
    assert len(observed) == 1
    assert observed[0] not in {child.pid for child in mp.active_children()}


def test_start_observer_does_not_extend_ready_deadline():
    import multiprocessing as mp

    observed = []

    def started(pid):
        observed.append(pid)
        time.sleep(0.15)

    with pytest.raises(TimeoutError, match="startup timed out"):
        _scorer(on_worker_started=started, startup_seconds=0.05)
    assert len(observed) == 1
    assert observed[0] not in {child.pid for child in mp.active_children()}


def test_start_observer_preserves_initialization_failure():
    import multiprocessing as mp

    observed = []
    with pytest.raises(RuntimeError, match="initialization failed"):
        _scorer(worker_target=fake_bad_start_worker, on_worker_started=observed.append)
    assert len(observed) == 1
    assert observed[0] not in {child.pid for child in mp.active_children()}


def test_start_observer_can_measure_worker_before_ready():
    pytest.importorskip("psutil")
    import multiprocessing as mp
    from contextlib import ExitStack
    from functools import partial
    from guardhop.evaluation.resource_monitor import ResourceWindow, capture_process_identity

    gate = mp.get_context("spawn").Event()
    windows = []
    with ExitStack() as stack:
        def started(pid):
            window = ResourceWindow("startup", {"wolf": capture_process_identity(pid)})
            windows.append(stack.enter_context(window))
            gate.set()

        scorer = _scorer(worker_target=partial(fake_gated_start_worker, gate=gate),
                         on_worker_started=started)
        try:
            stack.close()  # End observation at readiness, before scorer cleanup.
            assert scorer.is_open
            report = windows[0].report
            assert report.complete and report.workload_completed
            assert report.processes["wolf"].sample_count >= 2
            assert report.processes["wolf"].cpu_seconds >= 0
            assert report.processes["wolf"].sampled_peak_rss_bytes > 0
        finally:
            scorer.close()


def test_failed_startup_observation_keeps_partial_report():
    pytest.importorskip("psutil")
    import multiprocessing as mp
    from contextlib import ExitStack
    from functools import partial
    from guardhop.evaluation.resource_monitor import ResourceWindow, capture_process_identity

    gate = mp.get_context("spawn").Event()
    observed = []
    windows = []
    with pytest.raises(TimeoutError, match="startup timed out"):
        with ExitStack() as stack:
            def started(pid):
                observed.append(pid)
                window = ResourceWindow("startup", {"wolf": capture_process_identity(pid)})
                windows.append(stack.enter_context(window))

            _scorer(worker_target=partial(fake_gated_start_worker, gate=gate),
                    on_worker_started=started, startup_seconds=0.25)
    assert len(observed) == 1
    assert observed[0] not in {child.pid for child in mp.active_children()}
    report = windows[0].report
    assert not report.workload_completed
    assert not report.complete
    assert report.processes["wolf"].cpu_seconds is None
    assert report.processes["wolf"].sample_count >= 1
    assert report.processes["wolf"].sampled_peak_rss_bytes > 0
