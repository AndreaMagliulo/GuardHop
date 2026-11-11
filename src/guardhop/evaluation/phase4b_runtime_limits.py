"""Opt-in Phase 4B Mac/Windows real Wolf tokenizer/worker-boundary verification.

Use python -m guardhop.evaluation.phase4b_runtime_limits from the repository root.
This deliberately uses one synthetic long note, not any dataset, private text,
or target LLM. A forced micro-deadline exercises *child termination* only.
It does NOT establish detector accuracy, end-to-end API safety, or CPU peak RAM.
"""
from __future__ import annotations

import argparse
import json
import platform
from pathlib import Path
from time import perf_counter
from typing import Any, Callable

from guardhop.evaluation.wolf_probe import MODEL_FILES, TOKEN_LIMIT, _download_exact_variant
from guardhop.guards.isolated_wolf import IsolatedWolfScorer
from guardhop.guards.wolf import DEFAULT_WOLF_SHA

DEFAULT_OUT_DIR = Path("local-results/measurements/phase4b/isolated-wolf-boundaries-01")


def _long_synthetic_note() -> str:
    # Same synthetic sentence and repetition count as the runtime smoke.
    note = (
        "The fictional note discusses modular architecture, testing, and interfaces. "
        * 230
    )
    if not note or len(note) > 20000:
        raise RuntimeError("invalid synthetic long note")
    return note


def _report_path(output_dir: Path) -> Path:
    root = Path("local-results").resolve()
    try:
        output_dir.resolve().relative_to(root)
    except ValueError as exc:
        raise ValueError("boundary report must stay within gitignored local-results/") from exc
    path = output_dir / "manifest.json"
    if path.exists():
        raise FileExistsError("existing boundary report is protected; choose a new --out-dir")
    return path


def inspect_native_windows(tokenizer: Any, text: str) -> dict[str, int | bool]:
    """Prove that a fast tokenizer emitted multiple windows and mapped offsets.

    Offset coverage is evidence that *tokenized spans* are present in the
    overflow output, not a proof of classifier recall or semantic soundness.
    """
    if not getattr(tokenizer, "is_fast", False):
        raise ValueError("pinned tokenizer does not support fast overflow windows")
    raw = tokenizer(text, truncation=False, return_offsets_mapping=True)
    full_ids = raw["input_ids"]
    full_offsets = raw["offset_mapping"]
    if not isinstance(full_ids, list) or not isinstance(full_offsets, list):
        raise ValueError("unexpected untruncated tokenizer result")
    token_count = len(full_ids)
    if token_count <= TOKEN_LIMIT or token_count != len(full_offsets):
        raise ValueError("synthetic case does not actually cross the 2048-token boundary")
    windows = tokenizer(
        text, truncation=True, max_length=TOKEN_LIMIT, stride=64,
        return_overflowing_tokens=True, return_offsets_mapping=True,
        padding="max_length",
    )
    sample_map = windows.get("overflow_to_sample_mapping")
    input_ids = windows["input_ids"]
    window_offsets = windows.get("offset_mapping")
    if (
        sample_map is None or window_offsets is None or
        len(input_ids) < 2 or len(input_ids) > 32 or
        len(sample_map) != len(input_ids) or
        len(window_offsets) != len(input_ids)
    ):
        raise ValueError("invalid/missing overflow mapping or unsupported window count")
    if any(int(x) != 0 for x in sample_map):
        raise ValueError("overflow windows are not mapped to the original document")
    if any(len(row) != TOKEN_LIMIT or len(offsets) != TOKEN_LIMIT
           for row, offsets in zip(input_ids, window_offsets)):
        raise ValueError("tokenizer produced an unexpected window shape")
    # Special/padding tokens have zero-length offsets; check meaningful spans.
    original_spans = {tuple(map(int, x)) for x in full_offsets if int(x[1]) > int(x[0])}
    covered_spans = {
        tuple(map(int, x)) for row in window_offsets for x in row if int(x[1]) > int(x[0])
    }
    if not original_spans or not original_spans.issubset(covered_spans):
        raise ValueError("native overflow windows do not cover all token offsets")
    return {
        "full_token_count": token_count,
        "window_count": len(input_ids),
        "window_max_tokens": TOKEN_LIMIT,
        "window_overlap_tokens": 64,
        "distinct_nonempty_token_offsets": len(original_spans),
        "distinct_offsets_covered": len(original_spans & covered_spans),
        "all_nonempty_offsets_covered": True,
    }


def _maybe_process_rss_mib(pid: int | None) -> float | None:
    if pid is None:
        return None
    try:
        import psutil
        return round(psutil.Process(pid).memory_info().rss / 1024**2, 2)
    except (ImportError, OSError, RuntimeError):
        return None


def forced_deadline_probe(
    text: str, *, scorer_factory: Callable[..., Any] = IsolatedWolfScorer,
) -> dict[str, Any]:
    """Start a REAL worker by default, force a tiny deadline, assert it dies.

    The worker must not survive even if the score request is interrupted.
    Memory is a one-time RSS observation after startup, NOT a peak estimate.
    """
    began = perf_counter()
    with scorer_factory(
        revision=DEFAULT_WOLF_SHA, variant="fp32", threads=2,
        startup_seconds=180.0, inference_seconds=0.000001, busy_seconds=1.0,
    ) as scorer:
        child = getattr(scorer, "_process", None)
        child_pid = getattr(child, "pid", None)
        rss_mib = _maybe_process_rss_mib(child_pid)
        timeout_triggered = False
        try:
            scorer(text)
        except TimeoutError:
            timeout_triggered = True
        except Exception:
            # Do not include exception text, which might include input tokens.
            raise RuntimeError("isolated worker failed without a timeout") from None
        open_after = scorer.is_open
        alive_after = child.is_alive() if child is not None else False
    child_alive_after_close = child.is_alive() if child is not None else False
    return {
        "timeout_triggered": timeout_triggered,
        "worker_open_after_timeout": open_after,
        "worker_alive_after_timeout": alive_after,
        "worker_alive_after_close": child_alive_after_close,
        "child_rss_mib_after_startup_snapshot": rss_mib,
        "wall_clock_ms_including_model_startup": round((perf_counter() - began) * 1000, 3),
        "status": "hard_timeout_worker_terminated" if (
            timeout_triggered and not open_after and not alive_after and not child_alive_after_close
        ) else "deadline_shutdown_needs_investigation",
    }


def run(
    *, output_dir: Path = DEFAULT_OUT_DIR,
    tokenizer_factory: Callable[[Path], Any] | None = None,
    scorer_factory: Callable[..., Any] = IsolatedWolfScorer,
) -> dict[str, Any]:
    path = _report_path(output_dir)  # must be within gitignored local-results, no overwrite
    note = _long_synthetic_note()
    if tokenizer_factory is None:
        from transformers import AutoTokenizer
        tokenizer_factory = lambda root: AutoTokenizer.from_pretrained(
            str(root), local_files_only=True, trust_remote_code=False,
        )
    # Exact revision plus allowlisted model/tokenizer artifacts; cached on Mac.
    snapshot, revision = _download_exact_variant(
        DEFAULT_WOLF_SHA, model_file=MODEL_FILES["fp32"]
    )
    if revision != DEFAULT_WOLF_SHA:
        raise RuntimeError("model revision differs from the pinned experiment")
    tokenizer = tokenizer_factory(snapshot)
    stats = inspect_native_windows(tokenizer, note)
    boundary = forced_deadline_probe(note, scorer_factory=scorer_factory)
    report = {
        "status": "runtime_boundary_verification_pass" if (
            stats["all_nonempty_offsets_covered"] and boundary["status"] == "hard_timeout_worker_terminated"
        ) else "runtime_boundary_verification_needs_investigation",
        "model_revision_sha": revision,
        "model_variant": "fp32",
        "provider_expected": "CPUExecutionProvider",
        "system": platform.system(),
        "machine": platform.machine(),
        "scenario": "long_synthetic_external_note",
        "tokenizer": stats,
        "worker": boundary,
        "limitations": [
            "Only one synthetic long note; not independent detector sensitivity or calibration.",
            "Window-offset coverage does not prove model correctness or safe prompt-injection detection.",
            "The process RSS value, when available, is a startup snapshot, NOT peak RAM.",
            "An artificially tiny 1-microsecond inference deadline is a forced-kill test, NOT a production latency setting.",
            "No original prompt text, dataset, sealed publisher test split or LLM call was used.",
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()
    try:
        result = run(output_dir=args.out_dir)
    except (OSError, ValueError, RuntimeError, TimeoutError, ImportError) as error:
        parser.exit(1, f"Phase 4B runtime boundaries check failed: {type(error).__name__}\n")
    print("Phase 4B | real pinned Wolf ONNX boundary check (synthetic only)")
    print(f"Status: {result['status']}")
    print(f"Tokenizer input tokens: {result['tokenizer']['full_token_count']}")
    print(f"Tokenizer overflowing ONNX windows: {result['tokenizer']['window_count']}")
    print(f"All nonempty offsets covered: {result['tokenizer']['all_nonempty_offsets_covered']}")
    print(f"Hard deadline triggered: {result['worker']['timeout_triggered']}")
    print(f"Worker still alive after forced timeout: {result['worker']['worker_alive_after_timeout']}")
    print(f"Worker still alive after close: {result['worker']['worker_alive_after_close']}")
    print(f"Worker RSS after startup (MiB, not peak): {result['worker']['child_rss_mib_after_startup_snapshot']}")
    print(f"Metadata-only report: {args.out_dir / 'manifest.json'}")
    if result["status"] != "runtime_boundary_verification_pass":
        parser.exit(2)


if __name__ == "__main__":
    main()
