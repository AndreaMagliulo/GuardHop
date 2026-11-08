"""Bounded, explicit Windows/macOS CPU resource monitor for Wolf ONNX experiments.

The child runs wolf_probe with a pinned model and train-only inputs. No inference
occurs on import. Logs, resource report and predictions stay under local-results.
RSS peak is sampled, not a hardware-exact maximum or a machine-wide RAM value.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
from time import monotonic, sleep
from typing import Any

from guardhop.evaluation.compare_wolf_variants import PINNED_MODEL_SHA

BYTES_GIB = 1024 ** 3
BYTES_MIB = 1024 ** 2
DEFAULT_PARENT = Path("local-results/measurements/phase4a")


def child_command(variant: str, limit: int, threads: int, output_dir: Path) -> list[str]:
    if variant not in ("fp32", "edge-int8-int4"):
        raise ValueError("Only FP32 and edge INT8/INT4 are allowed")
    if limit < 2 or limit > 200 or limit % 2:
        raise ValueError("--limit must be even and between 2 and 200")
    if threads not in (1, 2):
        raise ValueError("Constrained-PC experiment permits --threads 1 or 2")
    try:
        output_dir.resolve().relative_to(Path("local-results").resolve())
    except ValueError as error:
        raise ValueError("Output path must remain inside ignored local-results") from error
    return [
        sys.executable, "-m", "guardhop.evaluation.wolf_probe",
        "--variant", variant, "--limit", str(limit), "--threads", str(threads),
        "--revision", PINNED_MODEL_SHA, "--out-dir", str(output_dir),
    ]


def preflight(available_bytes: int, disk_free_bytes: int) -> None:
    """Conservative stop before downloading a 563 MB model on the 8-GB laptop."""
    if available_bytes < 2 * BYTES_GIB:
        raise RuntimeError("Less than 2 GiB of available RAM: close apps, then retry; do not force")
    if disk_free_bytes < 2 * BYTES_GIB:
        raise RuntimeError("Less than 2 GiB free disk at the run directory: do not download")


def run(variant: str, limit: int, threads: int, out_dir: Path) -> dict[str, Any]:
    try:
        import psutil
    except ImportError as error:
        raise RuntimeError('psutil missing; run: python -m pip install -e ".[dev,data,wolf]"') from error
    cmd = child_command(variant, limit, threads, out_dir)
    if any((out_dir / name).exists() for name in (
        "manifest.json", "predictions.jsonl", "resource_manifest.json", "stdout.log", "stderr.log"
    )):
        raise FileExistsError("This run directory already contains results; choose a new --out-dir")
    available = psutil.virtual_memory().available
    free_disk = shutil.disk_usage(Path.cwd()).free
    preflight(available, free_disk)
    out_dir.mkdir(parents=True, exist_ok=True)
    started = monotonic()
    peak_rss = 0
    samples = 0
    terminated_for_pressure = False
    with (out_dir / "stdout.log").open("w", encoding="utf-8") as stdout, (
        out_dir / "stderr.log"
    ).open("w", encoding="utf-8") as stderr:
        proc = subprocess.Popen(cmd, stdout=stdout, stderr=stderr)
        process = psutil.Process(proc.pid)
        low_available_polls = 0
        while proc.poll() is None:
            try:
                peak_rss = max(peak_rss, process.memory_info().rss)
                samples += 1
            except psutil.Error:
                pass
            if psutil.virtual_memory().available < 400 * BYTES_MIB:
                low_available_polls += 1
                if low_available_polls >= 3:
                    terminated_for_pressure = True
                    proc.terminate()
                    break
            else:
                low_available_polls = 0
            sleep(0.10)
        proc.wait()
    elapsed_seconds = monotonic() - started
    status = "memory_pressure_stopped" if terminated_for_pressure else ("ok" if proc.returncode == 0 else "failed")
    report = {
        "status": status,
        "variant": variant,
        "model_revision_sha": PINNED_MODEL_SHA,
        "threads": threads,
        "limit": limit,
        "child_exit_code": proc.returncode,
        "sampled_peak_process_rss_mib": round(peak_rss / BYTES_MIB, 2),
        "rss_samples_collected": samples,
        "sampling_interval_seconds": 0.1,
        "available_ram_before_gib": round(available / BYTES_GIB, 2),
        "free_disk_before_gib": round(free_disk / BYTES_GIB, 2),
        "wall_seconds_including_cached_or_first_download": round(elapsed_seconds, 3),
        "memory_limit_note": "Sampled single Python process RSS, not total system memory or a guaranteed peak",
        "stdout_file": "stdout.log",
        "stderr_file": "stderr.log",
    }
    (out_dir / "resource_manifest.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=("fp32", "edge-int8-int4"), required=True)
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = run(args.variant, args.limit, args.threads, args.out_dir)
    except (OSError, RuntimeError, ValueError, FileExistsError) as error:
        parser.exit(1, f"Resource experiment did not start: {error}\n")
    print(f"Variant: {args.variant} | exit code: {result['child_exit_code']} | status: {result['status']}")
    print(f"Sampled peak Python-process RSS: {result['sampled_peak_process_rss_mib']} MiB")
    print(f"Elapsed wall time: {result['wall_seconds_including_cached_or_first_download']} sec")
    print(f"Metadata: {args.out_dir / 'resource_manifest.json'}")
    if result["status"] != "ok":
        parser.exit(1, f"Check {args.out_dir / 'stderr.log'} for the local error; do not overwrite results.\n")
    print("Diagnostic train-only experiment. This is NOT independent detector accuracy.")


if __name__ == "__main__":
    main()
