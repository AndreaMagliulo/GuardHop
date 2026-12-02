"""Opt-in, metadata-only CPU/RSS windows for the evaluation harness.

Only explicitly identified processes are sampled. psutil is optional and is
imported only when the real sampler is used. No model or audit store is involved.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import Enum
import math
import threading
from time import monotonic
from typing import Literal

Phase = Literal["startup", "warmup", "trials"]
Role = Literal["parent", "wolf"]


class SampleError(str, Enum):
    PROCESS_MISSING = "process_missing"
    ACCESS_DENIED = "access_denied"
    IDENTITY_CHANGED = "identity_changed"
    IDENTITY_UNAVAILABLE = "identity_unavailable"
    COUNTER_REGRESSED = "counter_regressed"
    READ_ERROR = "read_error"


class ResourceReadError(RuntimeError):
    """Fixed diagnostic codes only; never export exception text or process IDs."""

    def __init__(self, reason: SampleError) -> None:
        self.reason = SampleError(reason)
        super().__init__(self.reason.value)


@dataclass(frozen=True)
class ProcessIdentity:
    """Local-only identity. Retain the same identity across successive windows."""

    pid: int
    creation_time: float

    def __post_init__(self) -> None:
        if type(self.pid) is not int or self.pid <= 0:
            raise ValueError("Invalid process identifier")
        if (isinstance(self.creation_time, bool) or not math.isfinite(self.creation_time)
                or self.creation_time <= 0):
            raise ValueError("Invalid process creation time")


@dataclass(frozen=True)
class ProcessSample:
    cpu_seconds: float
    rss_bytes: int

    def __post_init__(self) -> None:
        if (isinstance(self.cpu_seconds, bool) or not math.isfinite(self.cpu_seconds)
                or self.cpu_seconds < 0 or type(self.rss_bytes) is not int or self.rss_bytes < 0):
            raise ValueError("Invalid resource counters")


@dataclass(frozen=True)
class ProcessResourceReport:
    sample_count: int
    errors: dict[str, int]
    cpu_seconds: float | None
    sampled_peak_rss_bytes: int | None


@dataclass(frozen=True)
class ResourceReport:
    phase: Phase
    interval_seconds: float
    elapsed_seconds: float
    sample_attempts: int
    complete_sample_count: int
    complete: bool
    workload_completed: bool
    processes: dict[Role, ProcessResourceReport]
    aggregate_cpu_seconds: float | None
    aggregate_sampled_peak_rss_bytes: int | None


def _psutil():
    try:
        import psutil
    except ImportError:
        raise RuntimeError("Resource measurement requires the optional psutil dependency") from None
    return psutil


def _live_process(psutil, pid: int):
    process = psutil.Process(pid)
    if process.status() == psutil.STATUS_ZOMBIE:
        raise ResourceReadError(SampleError.PROCESS_MISSING)
    return process


def _translate_error(psutil, exc: Exception) -> ResourceReadError:
    if isinstance(exc, ResourceReadError):
        return exc
    if isinstance(exc, psutil.NoSuchProcess):
        return ResourceReadError(SampleError.PROCESS_MISSING)
    if isinstance(exc, psutil.AccessDenied):
        return ResourceReadError(SampleError.ACCESS_DENIED)
    return ResourceReadError(SampleError.READ_ERROR)


def capture_process_identity(pid: int) -> ProcessIdentity:
    """Pin a known, owned process before the first measurement window."""
    if type(pid) is not int or pid <= 0:
        raise ValueError("Invalid process identifier")
    psutil = _psutil()
    try:
        return ProcessIdentity(pid, _live_process(psutil, pid).create_time())
    except (psutil.Error, ResourceReadError, OSError, ValueError) as exc:
        raise _translate_error(psutil, exc) from None


def read_process_sample(identity: ProcessIdentity) -> ProcessSample:
    """Read user+system CPU and RSS; check identity before and after the read.

    Fresh Process objects avoid relying on a cached creation time to detect
    PID reuse. This is a best-effort OS observation, not an atomic snapshot.
    """
    psutil = _psutil()
    try:
        process = _live_process(psutil, identity.pid)
        if process.create_time() != identity.creation_time:
            raise ResourceReadError(SampleError.IDENTITY_CHANGED)
        with process.oneshot():
            times = process.cpu_times()
            sample = ProcessSample(times.user + times.system, process.memory_info().rss)
        if _live_process(psutil, identity.pid).create_time() != identity.creation_time:
            raise ResourceReadError(SampleError.IDENTITY_CHANGED)
        return sample
    except (psutil.Error, ResourceReadError, OSError, ValueError) as exc:
        raise _translate_error(psutil, exc) from None


@dataclass
class _Accumulator:
    count: int = 0
    errors: dict[str, int] = field(default_factory=dict)
    first_cpu: float | None = None
    last_cpu: float | None = None
    peak_rss: int | None = None
    terminal_error: SampleError | None = None

    def add(self, sample: ProcessSample) -> None:
        if self.last_cpu is not None and sample.cpu_seconds < self.last_cpu:
            raise ResourceReadError(SampleError.COUNTER_REGRESSED)
        if self.first_cpu is None:
            self.first_cpu = sample.cpu_seconds
        self.last_cpu = sample.cpu_seconds
        self.peak_rss = sample.rss_bytes if self.peak_rss is None else max(self.peak_rss, sample.rss_bytes)
        self.count += 1

    def fail(self, reason: SampleError) -> None:
        self.errors[reason.value] = self.errors.get(reason.value, 0) + 1
        if reason in (SampleError.PROCESS_MISSING, SampleError.IDENTITY_CHANGED,
                      SampleError.IDENTITY_UNAVAILABLE, SampleError.COUNTER_REGRESSED):
            self.terminal_error = reason

    def report(self) -> ProcessResourceReport:
        cpu = None
        if not self.errors and self.count >= 2:
            assert self.last_cpu is not None and self.first_cpu is not None
            cpu = self.last_cpu - self.first_cpu
        return ProcessResourceReport(self.count, dict(self.errors), cpu, self.peak_rss)


class ResourceWindow:
    """Single-use context: boundary samples plus periodic sampling on one thread.

    Targets are fixed; use None for an expected process whose identity could
    not be captured. The delay is measured after each periodic sample, not a
    guaranteed sampling frequency. Reports use constant-size accumulators.
    Any failed read makes CPU for that process unavailable for this window;
    peaks from successful samples are retained as partial observations.
    """

    def __init__(self, phase: Phase, targets: Mapping[Role, ProcessIdentity | None], *,
                 interval_seconds: float = 0.05,
                 reader: Callable[[ProcessIdentity], ProcessSample] | None = None) -> None:
        if phase not in ("startup", "warmup", "trials"):
            raise ValueError("Invalid measurement phase")
        if not targets or not set(targets) <= {"parent", "wolf"}:
            raise ValueError("Invalid measurement scope")
        if (isinstance(interval_seconds, bool) or not math.isfinite(interval_seconds)
                or not 0.01 <= interval_seconds <= 60):
            raise ValueError("Sampling interval must be between 0.01 and 60 seconds")
        if any(value is not None and not isinstance(value, ProcessIdentity) for value in targets.values()):
            raise ValueError("Invalid process identity")
        pids = [value.pid for value in targets.values() if value is not None]
        if len(set(pids)) != len(pids):
            raise ValueError("Duplicate process in measurement scope")
        if reader is None:
            _psutil()  # Explicit dependency gate before starting the workload.
        self._phase = phase
        self._targets = dict(targets)
        self._interval = float(interval_seconds)
        self._reader = read_process_sample if reader is None else reader
        self._stats = {role: _Accumulator() for role in self._targets}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="guardhop-resource-sampler", daemon=True)
        self._attempts = 0
        self._complete_samples = 0
        self._aggregate_peak: int | None = None
        self._started: float | None = None
        self._report: ResourceReport | None = None

    def _sample(self) -> None:
        self._attempts += 1
        rss = []
        for role, identity in self._targets.items():
            stats = self._stats[role]
            try:
                if stats.terminal_error is not None:
                    raise ResourceReadError(stats.terminal_error)
                if identity is None:
                    raise ResourceReadError(SampleError.IDENTITY_UNAVAILABLE)
                sample = self._reader(identity)
                if not isinstance(sample, ProcessSample):
                    raise ResourceReadError(SampleError.READ_ERROR)
                stats.add(sample)
                rss.append(sample.rss_bytes)
            except ResourceReadError as exc:
                stats.fail(exc.reason)
            except Exception:
                # A failed observer must not fabricate a counter or stop the workload.
                stats.fail(SampleError.READ_ERROR)
        if len(rss) == len(self._targets):
            self._complete_samples += 1
            total = sum(rss)
            self._aggregate_peak = total if self._aggregate_peak is None else max(self._aggregate_peak, total)

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            self._sample()

    def __enter__(self) -> ResourceWindow:
        if self._started is not None:
            raise RuntimeError("Resource window is single-use")
        self._started = monotonic()
        self._sample()
        self._thread.start()
        return self

    def __exit__(self, exc_type, _exc, _traceback) -> None:
        self._stop.set()
        self._thread.join()
        self._sample()
        elapsed = monotonic() - self._started
        reports = {role: stats.report() for role, stats in self._stats.items()}
        cpu = None
        if all(report.cpu_seconds is not None for report in reports.values()):
            cpu = sum(report.cpu_seconds for report in reports.values())
        self._report = ResourceReport(
            self._phase, self._interval, elapsed, self._attempts, self._complete_samples,
            self._complete_samples == self._attempts, exc_type is None,
            reports, cpu, self._aggregate_peak,
        )

    @property
    def report(self) -> ResourceReport:
        if self._report is None:
            raise RuntimeError("Resource report is available after the window closes")
        return self._report
