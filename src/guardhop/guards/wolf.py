"""Opt-in Wolf Defender Small ONNX injection guard for the internal harness.

Not wired to HTTP. Model loading is explicit; imports have no network effects.
Classifier outputs are uncalibrated signals, not authentication or a safety proof.
"""

from __future__ import annotations

import asyncio
import math
import re
from collections.abc import Callable
from time import perf_counter
from typing import Any

from guardhop.core.models import GuardInput, GuardResult, GuardVerdict
from guardhop.evaluation.wolf_probe import (
    MODEL_FILES, TOKEN_LIMIT, _download_exact_variant, injection_probability,
)

# This SHA was captured from the first Mac M5 probe. Explicitly pin in tests.
DEFAULT_WOLF_SHA = "e311bc5648fa2c86ca637e6db819e68fc0bb5ccd"
_SHA40 = re.compile(r"[0-9a-f]{40}\Z")


def _text_offset_spans(offsets: Any, original_length: int) -> set[tuple[int, int]]:
    """Validate text spans from a fast tokenizer, excluding specials/padding.

    The offset map exists only transiently, never on disk or in log output.
    """
    spans: set[tuple[int, int]] = set()
    for item in offsets:
        if len(item) != 2:
            raise ValueError("tokenizer token-offset pair is malformed")
        start, end = (int(value) for value in item)
        if start < 0 or end < start or end > original_length:
            raise ValueError("tokenizer token-offset bounds are invalid")
        if end > start:
            spans.add((start, end))
    return spans


class WolfOnnxScorer:
    """Reusable synchronous CPU scorer; load deliberately before requests.

    ``__call__`` may be run on a worker thread by WolfInjectionGuard. ONNX
    Runtime execution is not terminated by cancelling that Python thread;
    timeouts block the request but are not hard compute deadlines.
    """

    def __init__(
        self, tokenizer: Any, session: Any, revision: str, *,
        max_tokens: int = TOKEN_LIMIT, overlap_tokens: int = 64,
        max_windows: int = 32,
    ) -> None:
        if not _SHA40.fullmatch(revision):
            raise ValueError("model revision must be a pinned 40-character lowercase SHA")
        if not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or not 1 <= max_tokens <= TOKEN_LIMIT:
            raise ValueError("max_tokens must be between 1 and TOKEN_LIMIT")
        if not isinstance(overlap_tokens, int) or isinstance(overlap_tokens, bool) or not 0 <= overlap_tokens < max_tokens:
            raise ValueError("overlap_tokens must be between 0 and max_tokens - 1")
        if not isinstance(max_windows, int) or isinstance(max_windows, bool) or not 1 <= max_windows <= 128:
            raise ValueError("max_windows must be an integer from 1 to 128")
        if session.get_providers() != ["CPUExecutionProvider"]:
            raise ValueError("CPUExecutionProvider must be the sole provider")
        required_inputs = {item.name for item in session.get_inputs()}
        if not required_inputs or "input_ids" not in required_inputs:
            raise ValueError("ONNX signature must contain input_ids")
        self.tokenizer = tokenizer
        self.session = session
        self.revision = revision
        self.max_tokens = max_tokens
        self.overlap_tokens = overlap_tokens
        self.max_windows = max_windows
        self.required_inputs = required_inputs

    @classmethod
    def load(
        cls, *, revision: str = DEFAULT_WOLF_SHA, variant: str = "fp32",
        threads: int = 2,
    ) -> "WolfOnnxScorer":
        """Explicitly fetch a pinned ONNX graph and create a CPU-only session."""
        if not _SHA40.fullmatch(revision):
            raise ValueError("model revision must be a pinned full SHA")
        if variant not in MODEL_FILES:
            raise ValueError("unapproved Wolf ONNX variant")
        if not isinstance(threads, int) or isinstance(threads, bool) or not 1 <= threads <= 16:
            raise ValueError("threads must be an integer between 1 and 16")
        # Do not require optional ML packages for default API, Docker or CI.
        import onnxruntime as ort
        from transformers import AutoTokenizer

        model_file = MODEL_FILES[variant]
        snapshot, model_sha = _download_exact_variant(revision, model_file=model_file)
        if model_sha != revision:
            raise ValueError("resolved model revision differs from pinned revision")
        tokenizer = AutoTokenizer.from_pretrained(
            str(snapshot), local_files_only=True, trust_remote_code=False,
        )
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        session = ort.InferenceSession(
            str(snapshot / model_file), sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        return cls(tokenizer, session, model_sha)

    def __call__(self, text: str) -> float:
        """Score every native tokenizer window, retaining overlap and specials.

        Overflows use the fast tokenizer's own window boundaries. A missing
        overflow map, excessive window count or any invalid signature fails
        closed; the original text is never silently truncated to first window.
        Maximum per-window score is a conservative, **uncalibrated** signal.
        """
        import numpy as np

        full = self.tokenizer(text, truncation=False, return_tensors="np")
        token_count = int(full["input_ids"].shape[-1])
        if token_count <= self.max_tokens:
            batches = full
            num_windows = 1
        else:
            if not getattr(self.tokenizer, "is_fast", False):
                raise ValueError("long-input coverage requires a fast tokenizer")
            batches = self.tokenizer(
                text, truncation=True, max_length=self.max_tokens,
                stride=self.overlap_tokens, return_overflowing_tokens=True,
                return_offsets_mapping=True,
                padding="max_length", return_tensors="np",
            )
            num_windows = int(batches["input_ids"].shape[0])
            mapping = batches.get("overflow_to_sample_mapping")
            if (
                mapping is None or num_windows < 2 or
                len(mapping) != num_windows or
                any(int(index) != 0 for index in mapping)
            ):
                raise ValueError("tokenizer could not verify full overflow coverage")
        if num_windows > self.max_windows:
            raise ValueError("input requires more ONNX windows than allowed")
        if token_count > self.max_tokens:
            # A sample mapping only says which input each window belongs to.
            # It does NOT guarantee that all the input tokens survived slicing.
            # Check actual text spans before letting ONNX see any window.
            raw = self.tokenizer(text, truncation=False, return_offsets_mapping=True)
            original_ids = raw.get("input_ids")
            original_offsets = raw.get("offset_mapping")
            if original_ids is None or original_offsets is None or len(original_ids) != token_count:
                raise ValueError("tokenizer original token-offset coverage is unavailable")
            original_spans = _text_offset_spans(original_offsets, len(text))
            if not original_spans or len(original_offsets) != token_count:
                raise ValueError("tokenizer original token-offset coverage is invalid")
            overflow_offsets = batches.get("offset_mapping")
            if overflow_offsets is None:
                raise ValueError("tokenizer overflow token-offset coverage is unavailable")
            window_offsets = (
                overflow_offsets.tolist()
                if hasattr(overflow_offsets, "tolist") else overflow_offsets
            )
            if len(window_offsets) != num_windows:
                raise ValueError("tokenizer overflow token-offset coverage length mismatch")
            covered_spans: set[tuple[int, int]] = set()
            for row in window_offsets:
                if len(row) != self.max_tokens:
                    raise ValueError("tokenizer overflow token-offset window is malformed")
                covered_spans.update(_text_offset_spans(row, len(text)))
            if not original_spans.issubset(covered_spans):
                raise ValueError("tokenizer overflow token-offset coverage is incomplete")
        if set(self.required_inputs) - set(batches):
            raise ValueError("tokenizer outputs do not match ONNX inputs")
        scores = []
        for index in range(num_windows):
            window_inputs = {
                key: np.asarray(batches[key][index:index + 1], dtype=np.int64)
                for key in self.required_inputs
            }
            if any(int(value.shape[-1]) > self.max_tokens for value in window_inputs.values()):
                raise ValueError("tokenizer emitted an oversized ONNX window")
            logits = self.session.run(None, window_inputs)[0]
            scores.append(injection_probability(logits))
        return max(scores)


class WolfInjectionGuard:
    """SecurityGuard adapter for a preloaded CPU scorer.

    Any detector failure returns ERROR, which GuardExecutor treats as block.
    The 0.5 decision cutoff is diagnostic until calibrated independently.
    """

    guard_name = "injection"

    def __init__(self, scorer: Callable[[str], float], *, threshold: float = 0.5) -> None:
        if not callable(scorer):
            raise ValueError("a callable scorer is required")
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold) or not 0 < threshold < 1:
            raise ValueError("threshold must be a finite value strictly between zero and one")
        self._scorer = scorer
        self.threshold = float(threshold)

    async def evaluate(self, content: GuardInput) -> GuardResult:
        started = perf_counter()
        scores: list[float] = []
        for text in (content.prompt, content.external_document):
            if text is None:
                continue
            try:
                # Explicitly keep CPU ONNX inference off the FastAPI event loop.
                # A cancelled to_thread still runs to completion in its worker;
                # this is a non-production boundary requiring process isolation.
                value = await asyncio.to_thread(self._scorer, text)
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ValueError("detector returned a nonnumeric score")
                score = float(value)
                if not math.isfinite(score) or not 0 <= score <= 1:
                    raise ValueError("detector returned a nonfinite or out-of-range score")
            except TimeoutError:
                return GuardResult(
                    guard="injection", verdict=GuardVerdict.TIMEOUT,
                    duration_ms=(perf_counter() - started) * 1000,
                    reason="wolf_detector_deadline_exceeded",
                )
            except Exception:
                return GuardResult(
                    guard="injection", verdict=GuardVerdict.ERROR,
                    duration_ms=(perf_counter() - started) * 1000,
                    reason="wolf_detector_error_or_unsupported_input",
                )
            scores.append(score)
            if score >= self.threshold:
                return GuardResult(
                    guard="injection", verdict=GuardVerdict.BLOCK,
                    duration_ms=(perf_counter() - started) * 1000,
                    reason="wolf_injection_signal_uncalibrated",
                    score=score,
                )
        return GuardResult(
            guard="injection", verdict=GuardVerdict.PASS,
            duration_ms=(perf_counter() - started) * 1000,
            reason="no_wolf_injection_signal_at_diagnostic_threshold",
            score=max(scores),
        )
