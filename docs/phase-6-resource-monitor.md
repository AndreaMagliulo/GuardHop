# Phase 6 - Resource monitor (P125B)

## Boundary and responsibility

The optional `guardhop.evaluation.resource_monitor` measures an explicit,
fixed set of owned process identities (parent and/or dedicated Wolf worker).
It is an evaluation helper, not a guard or a policy component. It does not
start, stop, enumerate or restart processes, call models, open a database,
modify the experiment runner, or authorize generation. In P125B the only change to
`IsolatedWolfScorer` was the read-only `worker_pid` observation seam, available
while the scorer is open. The driver owns process lifetime; use the seam from
that owning thread and pin the PID and creation time before measuring, retaining
the same identity across successive windows. It is not a security identity.

The `wolf` optional extra already contains psutil. Importing the monitor
requires no psutil; requesting its real sampler without the dependency fails
explicitly before the workload. No new required or optional dependency was
added. Deterministic fixtures can provide a sampler without psutil.

## Contract

`capture_process_identity(pid)` returns local-only PID and creation time or
raises a fixed `ResourceReadError`. Callers must use only the PIDs of their
own participating processes. An expected role whose identity could not be
captured is represented by `None`, not silently removed from the scope. Reject
duplicate PIDs. A fresh process object and a creation-time comparison before
and after each sample mitigate PID reuse; zombie/exited processes are missing.
OS observations are best-effort, not an atomic identity guarantee.

`ResourceWindow(phase, targets, interval_seconds=0.05)` is a single-use
context manager. The explicit phase is `startup`, `warmup` or `trials`. It
samples synchronously before entering and after stopping/joining its periodic
thread on exit (also on workload exceptions); it does not swallow workload
exceptions. The period is the requested delay after sampling (10 ms to 60 s),
not a guaranteed sampling frequency. Actual attempts, complete sample counts
and elapsed monotonic time include the observer's own boundary and scheduling
costs. Short windows may have only the two boundary samples. OS calls are
synchronous; this is not a hard real-time sampler.

For each role the report contains successful sample count, fixed error-code
counts, CPU seconds and sampled peak RSS bytes. CPU is the last minus first
user+system counter (seconds, across all threads of the process). Any failed
sample invalidates that role's full-window CPU value conservatively (`null`),
including a counter regression. An actual zero delta is valid if observed.
Successful RSS samples are retained even on an incomplete window: a partial
sampled peak is not an exact high-water mark. No valid sample means `null`.
Permanent loss, identity change or counter regression prevents further reads
of that identity; subsequent unobservable slots still count as failed samples.
Access denial or other read failures can recover for later RSS samples.
No free-text diagnostics, raw PID, creation time, prompts, command lines or
process lists are present in `ResourceReport`.

Aggregate CPU is the sum of role deltas only when every role has a valid
full-window CPU value. Aggregate sampled peak RSS is the maximum sum of RSS
across **complete sampling rounds**, not the sum of individual peak RSS values.
The role reads within a round are sequential, not exactly simultaneous. RSS
sums may double-count shared pages. A partial aggregate peak is retained if
there was at least one complete round; otherwise it is `null`. `complete`
means every expected role was sampled successfully in every round, whereas
`workload_completed` only means the context exited without an exception; it
is not proof that every trial passed, or even that all trials were recorded.

## Example: a window around an already ready worker

```python
from dataclasses import asdict
import os
from guardhop.evaluation.resource_monitor import (
    ResourceReadError, ResourceWindow, capture_process_identity,
)

# `scorer` has already been created and is owned by this driver.
# Retain these identities across warmup and trial windows.
def identify(pid):
    if pid is None:
        return None
    try:
        return capture_process_identity(pid)
    except ResourceReadError:
        return None

parent = identify(os.getpid())
worker = identify(scorer.worker_pid)
if not scorer.is_open:
    worker = None
with ResourceWindow("warmup", {"parent": parent, "wolf": worker}) as monitor:
    scorer("Neutral synthetic warmup sentence.")
metadata = asdict(monitor.report)
```

This example does not collect startup measurements: the existing constructor
returns only after the ready handshake. Measuring the worker during its load
requires an explicit, independently tested startup observation seam (added in P125D1 below). Do not
reinterpret its lifetime CPU counter at readiness as a measured startup delta.
No benchmark driver or sidecar persistence is changed in this slice. A later
slice must specify phase boundaries, capture startup separately (or explicitly
report its unavailable worker scope), reuse pinned identities, bind the versioned
sidecar to the new run UUID and runtime configuration digest, handle failure
paths and keep the original P112 evidence untouched.

The trial window covers the interleaved comparison as a whole (including the
runner's SQLite work when wrapped externally), not per-strategy CPU or RAM.
The parent counter includes sampler overhead and unrelated work inside that
process; the Wolf counter includes only the pinned worker, not a process tree,
OS memory or GPU memory. Do not infer energy, cost, end-to-end LLM latency, or
baseline-specific resource use. Compare monitored/unmonitored runs of the
same development workload before freezing the final experiment. Tests with
a fake worker are contract evidence, not real Wolf inference measurements.

## Startup observation seam (P125D1)

The optional `IsolatedWolfScorer(on_worker_started=callback)` receives the
owned child PID once, synchronously in the constructor's owning thread,
after `Process.start()` and closing the parent's copy of the child pipe,
before the ready handshake is read. It does not expose the connection or
change the worker protocol. The worker may already be loading (or may have
sent ready) before the observer is invoked. No observer is used by default.
The callback must be trusted, bounded and non-controlling; it is not user
input or a new gateway API. Its execution consumes the same startup wait
budget: an overrun aborts startup rather than adding another full wait.
This does not forcibly interrupt a blocking callback or bound OS spawn time.
A callback exception (including interruption), timeout, invalid handshake
or receive failure aborts construction and invokes the existing worker
cleanup. It must not be used to bypass readiness or authorize a request.

For the external driver, use separate startup windows: a parent-only window
entered before constructing the scorer and a Wolf-only window entered by
this callback using the pinned identity. Use an ExitStack around the
constructor to finalize both at readiness (or on exception); keep worker
ownership separate and ensure cleanup if any subsequent operation fails.
A Wolf identity capture failure should be represented by an expected role
with identity `None`, not an invented zero. Keep the same pinned identities
for the later joint warmup and trial windows. Do not retry capture after a
lost identity and accidentally attribute a replacement process.

The Wolf startup CPU delta and sampled RSS start at the first successful
post-spawn sample, not at process birth; interpreter startup or early model
loading can already have occurred. The parent's window covers the constructor
including spawn and the observer, with sampling overhead. Their boundaries
are different: do not sum their startup CPU or RSS peaks as a joint report.
A child lost during failed startup can produce a partial RSS peak with null
CPU; preserve failure flags rather than treating this as a completed run.
A successful fake-worker startup test demonstrates observation before a
controlled ready signal and boundary collection, not a measurement of the
real model's loading cost. The next driver slice will bind phase reports and
scope metadata to a new run UUID and configuration digest in a sidecar.
