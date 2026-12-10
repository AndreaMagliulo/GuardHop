"""Opt-in killable process boundary for Wolf ONNX inference.

Compatible with multiprocessing 'spawn' on macOS and Windows. A separate
worker loads the model once and is terminated on a per-request deadline.
No model is loaded or downloaded at import time. No raw text is logged.
"""

from __future__ import annotations

import math
import multiprocessing as mp
from multiprocessing.connection import Connection
import re
import threading
from time import monotonic
from typing import Callable

from guardhop.guards.wolf import DEFAULT_WOLF_SHA, WolfOnnxScorer

_SHA40 = re.compile(r"[0-9a-f]{40}\Z")


def _wolf_worker(conn: Connection, revision: str, variant: str, threads: int) -> None:
    """Run solely in a child process: no request text in log/error messages."""
    try:
        scorer = WolfOnnxScorer.load(revision=revision, variant=variant, threads=threads)
        conn.send(("ready", scorer.revision))
        while True:
            message = conn.recv()
            if not isinstance(message, tuple) or len(message) != 2:
                break
            action, payload = message
            if action == "stop":
                break
            if action != "score" or not isinstance(payload, str):
                break
            try:
                conn.send(("ok", scorer(payload)))
            except Exception:
                conn.send(("error", "scoring_failed"))
    except (Exception, EOFError, BrokenPipeError):
        try:
            conn.send(("init_error", "worker_unavailable"))
        except (Exception, EOFError, BrokenPipeError):
            pass
    finally:
        conn.close()


class IsolatedWolfScorer:
    """A callable process-owned scorer with hard per-call termination.

    Construct deliberately at a safe application startup boundary, and call
    ``close`` in a finally block. A timed-out process is permanently closed;
    it must be explicitly reconstructed before further requests. Use as the
    scorer of ``WolfInjectionGuard`` (which maps timeout/error to non-PASS).

    ``worker_target`` exists exclusively to inject a fake worker in unit tests.
    ``on_worker_started`` is an optional trusted, synchronous observer called
    in the owning thread after spawn and before waiting for readiness. It is
    given only the child PID; it must return promptly and must not control the
    worker. Observer time consumes the ready-wait budget. An observer failure
    aborts construction and cleans up the child.
    """

    def __init__(
        self, *, revision: str = DEFAULT_WOLF_SHA, variant: str = "fp32",
        threads: int = 2, startup_seconds: float = 180.0,
        inference_seconds: float = 2.0, busy_seconds: float = 0.25,
        worker_target: Callable = _wolf_worker,
        on_worker_started: Callable[[int], None] | None = None,
    ) -> None:
        if not _SHA40.fullmatch(revision):
            raise ValueError("worker must use a pinned 40-character revision")
        if variant not in ("fp32", "edge-int8-int4"):
            raise ValueError("unsupported Wolf ONNX variant")
        if not isinstance(threads, int) or isinstance(threads, bool) or not 1 <= threads <= 16:
            raise ValueError("invalid worker threads")
        for label, value in (
            ("startup_seconds", startup_seconds),
            ("inference_seconds", inference_seconds),
            ("busy_seconds", busy_seconds),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{label} must be finite and positive")
        if on_worker_started is not None and not callable(on_worker_started):
            raise ValueError("worker start observer must be callable")
        self.revision = revision
        self.variant = variant
        self._inference_seconds = float(inference_seconds)
        self._busy_seconds = float(busy_seconds)
        self._lock = threading.Lock()
        self._closed = False
        self._parent = None
        self._process = None
        ctx = mp.get_context("spawn")
        parent, child = ctx.Pipe(duplex=True)
        self._parent = parent
        try:
            try:
                self._process = ctx.Process(
                    target=worker_target,
                    args=(child, revision, variant, threads),
                    daemon=True,
                    name="guardhop-wolf-cpu",
                )
                self._process.start()
            finally:
                child.close()
            deadline = monotonic() + float(startup_seconds)
            if on_worker_started is not None:
                pid = self._process.pid
                if pid is None:
                    raise RuntimeError("Wolf subprocess PID unavailable")
                on_worker_started(pid)
            remaining = deadline - monotonic()
            if remaining <= 0 or not parent.poll(remaining):
                raise TimeoutError("Wolf subprocess startup timed out")
            try:
                response = parent.recv()
            except (EOFError, OSError):
                raise RuntimeError("Wolf subprocess exited during startup") from None
            if response != ("ready", revision):
                raise RuntimeError("Wolf subprocess initialization failed")
        except BaseException:
            # Even an interrupted or failed observer must not leak the worker.
            self._terminate()
            raise

    @property
    def is_open(self) -> bool:
        return not self._closed and self._process is not None and self._process.is_alive()

    @property
    def worker_pid(self) -> int | None:
        """Read-only observation seam for the owning evaluation driver.

        A PID alone is not a persistent identity. Pin its creation time while
        the scorer is open and do not use this metadata to authorize requests.
        """
        return self._process.pid if self.is_open else None

    def __call__(self, text: str) -> float:
        if not isinstance(text, str):
            raise ValueError("text must be a string")
        if not self._lock.acquire(timeout=self._busy_seconds):
            raise TimeoutError("Wolf subprocess is busy")
        try:
            if not self.is_open:
                raise RuntimeError("Wolf subprocess is not available")
            try:
                self._parent.send(("score", text))
                if not self._parent.poll(self._inference_seconds):
                    self._terminate()
                    raise TimeoutError("Wolf subprocess inference timed out")
                response = self._parent.recv()
            except TimeoutError:
                # TimeoutError inherits OSError: keep its exact verdict semantics.
                raise
            except (EOFError, OSError, BrokenPipeError):
                self._terminate()
                raise RuntimeError("Wolf subprocess connection failed") from None
            if not isinstance(response, tuple) or len(response) != 2 or response[0] != "ok":
                self._terminate()
                raise RuntimeError("Wolf subprocess scoring failed")
            score = response[1]
            if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(score) or not 0 <= score <= 1:
                self._terminate()
                raise RuntimeError("Wolf subprocess returned an invalid score")
            return float(score)
        finally:
            self._lock.release()

    def _terminate(self) -> None:
        self._closed = True
        process = self._process
        if process is not None and process.is_alive():
            process.terminate()
            process.join(timeout=1.0)
            if process.is_alive():
                process.kill()
                process.join(timeout=1.0)
        if self._parent is not None:
            self._parent.close()

    def close(self) -> None:
        with self._lock:
            self._terminate()

    def __enter__(self) -> "IsolatedWolfScorer":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()
