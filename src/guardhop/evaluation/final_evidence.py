"""Optional display of the audited P127B pair, not a general sidecar importer.

The local dashboard still accepts any supported bound snapshot. Only the exact
closed, audited pair gets a verified monitor label and resource panel. Fixed
paths and byte pins below describe the archived evidence, not measured values.
No process sampling, inference, writes, or client-selected sources occur here.
"""

from dataclasses import dataclass
from hashlib import sha256
import json
from math import isclose, isfinite
from pathlib import Path
from typing import Literal


@dataclass(frozen=True)
class PassPin:
    run_id: str
    configuration_sha256: str
    database_size: int
    database_sha256: str


# P127B evidence ZIP SHA-256:
# f182c463d996b534882db2b2bf1b9fa3b562c987633c7025f4593bf2362f1d23
_OFF = PassPin("fe67734a-045a-4571-876c-6e6bffd0495c",
               "15e58fbd04ff3586b0487f9ec6c9c89424249c50746d72df59973d809732c7b3",
               757760, "21f0a0c38e6ec410f131802bacf4bd486855ed580641da92f03e019b762d8151")
_ON = PassPin("87d0cb2b-4a98-4093-9696-e4786296b661",
              "30d07a5588f190677dbacabe42f1688f778c9143e4a4b2f181e8b153d64d6c7e",
              757760, "54b91652ef3257854ff0b18a2a5e193536a8074338f9f80182fb6d703909ab78")
_ON_RESOURCE_SIZE = 3884
_ON_RESOURCE_SHA256 = "bc80334894b881943dce033c26b39f2d51a190b4508b4345646836cbbaf73f53"
_ON_RUNTIME_SHA256 = "394c4d7d2d87f79c264769bff53ed9643197abbd1bce32e91761385c18b2966a"


@dataclass(frozen=True)
class TrialResources:
    run_id: str
    cpu_seconds: float
    sampled_peak_rss_bytes: int
    wolf_cpu_seconds: float
    sample_attempts: int
    complete_sample_count: int
    interval_seconds: float


@dataclass(frozen=True)
class FinalEvidence:
    monitor: Literal["off", "on"]
    resources: TrialResources | None


def _read_pinned(root: Path, relative: Path, size: int, digest: str) -> bytes:
    current = root
    # Read only fixed evidence paths and reject symbolic links.
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("Symlink in evidence path")
    if not current.is_file() or current.stat().st_nlink != 1:
        raise ValueError("Expected a regular local evidence file")
    if current.stat().st_size != size:
        raise ValueError("Unexpected evidence size")
    with current.open("rb") as stream:
        raw = stream.read(size + 1)
    if len(raw) != size or sha256(raw).hexdigest() != digest:
        raise ValueError("Evidence fingerprint mismatch")
    return raw


def _database(root: Path, pin: PassPin) -> None:
    relative = Path("local-results/measurements/phase6") / pin.run_id / "audit.sqlite3"
    database = root / relative
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = Path(str(database) + suffix)
        if sidecar.exists() or sidecar.is_symlink():
            raise ValueError("Expected closed database")
    _read_pinned(root, relative, pin.database_size, pin.database_sha256)


def _resources(root: Path) -> TrialResources:
    raw = _read_pinned(root, Path("local-results/measurements/phase6") / _ON.run_id / "resources.json",
                       _ON_RESOURCE_SIZE, _ON_RESOURCE_SHA256)
    resource = json.loads(raw)
    if (resource["schema"] != "guardhop.resource-sidecar.v1"
            or resource["run_id"] != _ON.run_id
            or resource["runtime_configuration_sha256"] != _ON_RUNTIME_SHA256
            or resource["monitor_enabled"] is not True or resource["status"] != "complete"
            or resource["requested_interval_seconds"] != 0.05
            or resource["trial_scope"] != "interleaved_comparison_including_runner_sqlite_not_per_strategy"
            or resource["cpu_unit"] != "user_plus_system_seconds"
            or resource["memory_unit"] != "sampled_rss_bytes"):
        raise ValueError("Unexpected resource binding")
    window = resource["windows"]["trials"]
    report = window["report"]
    count = report["sample_attempts"]
    complete = report["complete_sample_count"]
    cpu = report["aggregate_cpu_seconds"]
    rss = report["aggregate_sampled_peak_rss_bytes"]
    parent = report["processes"]["parent"]["cpu_seconds"]
    wolf = report["processes"]["wolf"]["cpu_seconds"]
    if (window["state"] != "observed" or report["phase"] != "trials"
            or report["interval_seconds"] != 0.05 or report["complete"] is not True
            or report["workload_completed"] is not True
            or type(count) is not int or type(complete) is not int or count < 1 or count != complete
            or type(rss) is not int or rss < 0
            or any(type(value) not in (int, float) or not isfinite(value) or value < 0
                   for value in (cpu, parent, wolf))
            or not isclose(cpu, parent + wolf, rel_tol=1e-9, abs_tol=1e-12)):
        raise ValueError("Incomplete resource evidence")
    return TrialResources(_ON.run_id, cpu, rss, wolf, count, complete, 0.05)


def load_final_evidence(database: str, run: dict) -> FinalEvidence | None:
    """Recognize the archived pair after normal snapshot validation.

    This is a byte-identity check against the audited archive, not attestation
    of the machine's current state. The same trusted, quiescent local-files
    assumption as SQLiteAuditStore applies. Missing companion evidence never
    disables the normal historical dashboard or becomes a zero measurement.
    """
    root = Path.cwd().resolve()
    pin = next((p for p in (_OFF, _ON) if run["run_id"] == p.run_id), None)
    if (pin is None or run["configuration_sha256"] != pin.configuration_sha256
            or run["execution_kind"] != "real" or not run["snapshot_complete"]):
        return None
    expected = root / "local-results/measurements/phase6" / pin.run_id / "audit.sqlite3"
    supplied = Path(database)
    if not supplied.is_absolute():
        supplied = root / supplied
    if supplied != expected:
        return None
    try:
        _database(root, pin)
    except (OSError, ValueError):
        return None
    # Missing companion evidence means unavailable resources, not zero usage.
    resources = None
    try:
        _database(root, _ON if pin == _OFF else _OFF)
        resources = _resources(root)
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        pass
    return FinalEvidence("off" if pin == _OFF else "on", resources)
