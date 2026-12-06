# Phase 7 - Run the historical console with Docker

GuardHop has two separate Docker launch options:

- `compose.yaml` starts the default gateway (route simulation and mock chat).
  It works without the historical evidence.
- `compose.demo.yaml` starts the historical console. It shows recorded
  results in four views and never runs a detector or an LLM.

Both use the existing non-root image. The console needs no provider key,
but it does need the approved local evidence described below.

## Requirements and local inputs

Docker with Compose, a free loopback port 8001, and the original P127B closed
run directories under `local-results/measurements/phase6/`:

- OFF: `fe67734a-045a-4571-876c-6e6bffd0495c`
- ON: `87d0cb2b-4a98-4093-9696-e4786296b661`

Keep `audit.sqlite3`, `summary.json` and `resources.json` for each run. Restore
only approved copies from the verified P127B evidence archive if required.
Do not overwrite or modify the original experiment. Keep these files outside
Git and do not distribute them without the group's approval. A fresh clone
alone cannot start the historical console. If you have no approved evidence,
use the gateway quick start in the [README](../README.md) instead.

The reviewed synthetic dataset JSON is already tracked in the repository.
No model files or reviewer forms are needed. Check the original archive
against the SHA-256 in the [dashboard guide](phase-7-dashboard-evidence.md)
before restoring it.

## Start and stop

From the repository root (Docker Desktop or Docker Engine running):

```sh
docker compose -p guardhop-phase7-demo -f compose.demo.yaml up --build --wait
```

On POSIX hosts, add `--env-file /dev/null` immediately after `docker compose`
to prevent automatic `.env` loading. The configuration has no environment
interpolation and does not pass through provider variables or `.env`.
The healthcheck requires the configured OFF run and 774 recorded slots, not
just an HTTP 200 on an empty page.

Open <http://127.0.0.1:8001/demo> (or `/`, `/performance`, `/inspector`).
The monitor-free OFF run supplies the latency view; the verified companion
ON evidence supplies aggregate resource measurements. A missing companion
must not be interpreted as zero resources. The demo replays four fixed cases;
no live inference or new measurement occurs.

```sh
docker compose -p guardhop-phase7-demo -f compose.demo.yaml ps
docker compose -p guardhop-phase7-demo -f compose.demo.yaml down
```

The console is unauthenticated and must remain local-only. Bind the host port
only to 127.0.0.1; the 0.0.0.0 listener is inside the isolated container.
The application retains its TrustedHost filter. The container uses a read-only
root filesystem, drops Linux capabilities and disables privilege escalation.
Only the dataset file and the two closed run directories are bind-mounted,
read-only, without creating missing host paths. Do not mount the entire
repository or expose the Docker socket. Keep source files quiescent during use.

## Before a presentation

1. Check that the service is healthy with the `ps` command above.
2. Open Performance and check that OFF latency and the separate ON resource
   panel are available. The healthcheck alone does not verify the ON files.
3. Open Guided Demo and select a recorded scenario. Stop if evidence is
   missing or invalid; never replace it with invented data.

## Build limits

The console was tested with Docker on Apple Silicon. Windows and AMD64
console builds have not been validated. Builds may fetch Python packages
and the base image. Existing dependency
ranges and the moving Python 3.12-slim tag are unchanged: this provides a
repeatable launch procedure, not a byte-identical locked build. It does not
establish portability to an untested OS/architecture. The gateway CI remains
unchanged; its Docker smoke test is separate from this demo smoke test.
