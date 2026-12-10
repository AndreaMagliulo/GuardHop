"""Resource-window contract tests; no model, network or real prompts."""

from dataclasses import asdict
import json
import os
import threading

import pytest

from guardhop.evaluation.resource_monitor import (
    ProcessIdentity, ProcessSample, ResourceReadError, ResourceWindow,
    SampleError, capture_process_identity, read_process_sample,
)


PARENT = ProcessIdentity(101, 1000.0)
WOLF = ProcessIdentity(102, 1001.0)


def scripted(*, parent, wolf=()):
    queues = {PARENT: iter(parent), WOLF: iter(wolf)}

    def read(identity):
        value = next(queues[identity])
        if isinstance(value, Exception):
            raise value
        return value

    return read


def test_boundary_deltas_and_simultaneous_sample_sum_not_sum_of_peaks():
    with ResourceWindow("trials", {"parent": PARENT, "wolf": WOLF},
                        interval_seconds=60, reader=scripted(
                            parent=[ProcessSample(10, 100), ProcessSample(10.5, 300)],
                            wolf=[ProcessSample(3, 400), ProcessSample(4, 100)],
                        )) as window:
        pass
    report = window.report
    assert report.phase == "trials"
    assert report.interval_seconds == 60
    assert report.elapsed_seconds >= 0
    assert report.sample_attempts == report.complete_sample_count == 2
    assert report.complete and report.workload_completed
    assert report.processes["parent"].cpu_seconds == 0.5
    assert report.processes["wolf"].cpu_seconds == 1
    assert report.processes["parent"].sampled_peak_rss_bytes == 300
    assert report.processes["wolf"].sampled_peak_rss_bytes == 400
    assert report.aggregate_cpu_seconds == 1.5
    assert report.aggregate_sampled_peak_rss_bytes == 500
    payload = json.dumps(asdict(report), allow_nan=False)
    assert '"pid"' not in payload and '"creation_time"' not in payload


def test_missing_worker_is_not_zero_or_silently_removed_from_scope():
    with ResourceWindow("warmup", {"parent": PARENT, "wolf": None},
                        interval_seconds=60, reader=scripted(
                            parent=[ProcessSample(2, 200), ProcessSample(2, 210)],
                        )) as window:
        pass
    report = window.report
    assert not report.complete
    assert report.processes["parent"].cpu_seconds == 0
    worker = report.processes["wolf"]
    assert worker.cpu_seconds is None and worker.sampled_peak_rss_bytes is None
    assert worker.sample_count == 0
    assert worker.errors == {"identity_unavailable": 2}
    assert report.aggregate_cpu_seconds is None
    assert report.aggregate_sampled_peak_rss_bytes is None
    assert report.complete_sample_count == 0


@pytest.mark.parametrize("reason", [SampleError.PROCESS_MISSING, SampleError.IDENTITY_CHANGED,
                                    SampleError.ACCESS_DENIED])
def test_loss_preserves_partial_peak_but_invalidates_cpu(reason):
    with ResourceWindow("trials", {"parent": PARENT, "wolf": WOLF},
                        interval_seconds=60, reader=scripted(
                            parent=[ProcessSample(1, 200), ProcessSample(2, 300)],
                            wolf=[ProcessSample(3, 500), ResourceReadError(reason)],
                        )) as window:
        pass
    report = window.report
    assert not report.complete and report.complete_sample_count == 1
    assert report.processes["wolf"].cpu_seconds is None
    assert report.processes["wolf"].sampled_peak_rss_bytes == 500
    assert report.processes["wolf"].errors == {reason.value: 1}
    assert report.aggregate_cpu_seconds is None
    assert report.aggregate_sampled_peak_rss_bytes == 700


def test_counter_regression_does_not_produce_negative_cpu():
    with ResourceWindow("startup", {"parent": PARENT}, interval_seconds=60,
                        reader=scripted(parent=[ProcessSample(3, 100), ProcessSample(2, 200)])) as window:
        pass
    assert not window.report.complete
    assert window.report.processes["parent"].errors == {"counter_regressed": 1}
    assert window.report.aggregate_cpu_seconds is None


def test_periodic_sampling_and_final_sample_after_workload():
    seen = threading.Event()
    count = 0

    def reader(identity):
        nonlocal count
        count += 1
        if count == 2:
            seen.set()
        return ProcessSample(count, 100 * count)

    with ResourceWindow("warmup", {"parent": PARENT}, interval_seconds=0.01, reader=reader) as window:
        assert seen.wait(2)
    final_count = count
    assert final_count >= 3
    assert window.report.sample_attempts == final_count
    assert window.report.aggregate_cpu_seconds == final_count - 1
    assert window.report.aggregate_sampled_peak_rss_bytes == 100 * final_count
    with pytest.raises(RuntimeError):
        with window:
            pass


def test_workload_exception_is_not_swallowed_and_report_is_available():
    window = ResourceWindow("trials", {"parent": PARENT}, interval_seconds=60,
                            reader=scripted(parent=[ProcessSample(1, 100), ProcessSample(2, 200)]))
    with pytest.raises(RuntimeError, match="fixture failure"):
        with window:
            raise RuntimeError("fixture failure")
    assert window.report.complete
    assert not window.report.workload_completed


@pytest.mark.parametrize("interval", [True, 0, -1, float("nan"), float("inf")])
def test_invalid_interval_rejected(interval):
    with pytest.raises(ValueError):
        ResourceWindow("trials", {"parent": PARENT}, interval_seconds=interval, reader=lambda _: None)


def test_duplicate_pid_and_unexpected_role_rejected():
    for targets in ({"parent": PARENT, "wolf": PARENT}, {"unrelated": PARENT}, {}):
        with pytest.raises(ValueError):
            ResourceWindow("trials", targets, reader=lambda _: None)


def test_live_psutil_identity_and_sample():
    pytest.importorskip("psutil")
    identity = capture_process_identity(os.getpid())
    sample = read_process_sample(identity)
    assert sample.cpu_seconds >= 0 and sample.rss_bytes > 0
    with pytest.raises(ResourceReadError) as error:
        read_process_sample(ProcessIdentity(identity.pid, identity.creation_time - 1))
    assert error.value.reason is SampleError.IDENTITY_CHANGED



def test_optional_dependency_not_required_for_module_import():
    import subprocess
    import sys

    check = '''
import sys
sys.modules["psutil"] = None
from guardhop.evaluation.resource_monitor import ResourceWindow, ProcessIdentity
try:
    ResourceWindow("trials", {"parent": ProcessIdentity(1, 1)})
except RuntimeError as exc:
    assert "optional psutil dependency" in str(exc)
else:
    raise AssertionError("missing dependency not reported")
'''
    subprocess.run([sys.executable, "-c", check], check=True, timeout=10)


def test_terminal_identity_loss_never_reads_reused_pid_again():
    seen = threading.Event()
    count = 0

    def reader(identity):
        nonlocal count
        count += 1
        if count == 1:
            return ProcessSample(1, 100)
        seen.set()
        raise ResourceReadError(SampleError.IDENTITY_CHANGED)

    with ResourceWindow("trials", {"parent": PARENT}, interval_seconds=0.01, reader=reader) as window:
        assert seen.wait(2)
    assert count == 2  # Start and first failed periodic sample; no further OS reads.
    assert window.report.sample_attempts >= 3
    assert window.report.processes["parent"].errors == {
        "identity_changed": window.report.sample_attempts - 1,
    }


def test_access_denial_can_recover_rss_but_does_not_invent_full_window_cpu():
    with ResourceWindow("trials", {"parent": PARENT}, interval_seconds=60,
                        reader=scripted(parent=[ResourceReadError(SampleError.ACCESS_DENIED),
                                                ProcessSample(2, 200)])) as window:
        with pytest.raises(RuntimeError, match="after the window closes"):
            _ = window.report
    assert not window.report.complete
    assert window.report.aggregate_cpu_seconds is None
    assert window.report.aggregate_sampled_peak_rss_bytes == 200
    assert window.report.complete_sample_count == 1
