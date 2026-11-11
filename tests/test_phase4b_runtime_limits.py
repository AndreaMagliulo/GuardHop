"""Offline contract tests: no weights or network are required by GitHub CI."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from guardhop.evaluation import phase4b_runtime_limits as m
from guardhop.guards.wolf import DEFAULT_WOLF_SHA


class SyntheticFastTokenizer:
    is_fast = True

    def __call__(self, text, **kwargs):
        if kwargs.get("truncation") is False:
            offsets = [(i * 2, i * 2 + 1) for i in range(2200)]
            return {"input_ids": list(range(2200)), "offset_mapping": offsets}
        assert kwargs["max_length"] == 2048
        assert kwargs["stride"] == 64
        assert kwargs["return_overflowing_tokens"]
        first = [(i * 2, i * 2 + 1) for i in range(2048)]
        second = [(i * 2, i * 2 + 1) for i in range(1984, 2200)]
        second += [(0, 0)] * (2048 - len(second))
        return {
            "input_ids": [list(range(2048)), list(range(2048))],
            "offset_mapping": [first, second],
            "overflow_to_sample_mapping": [0, 0],
        }


class FakeDeadChild:
    pid = None
    def is_alive(self):
        return False


class FakeTimeoutScorer:
    def __init__(self, **kwargs):
        assert kwargs["revision"] == DEFAULT_WOLF_SHA
        assert kwargs["inference_seconds"] == 0.000001
        self._process = FakeDeadChild()
        self.is_open = True
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.closed = True
        self.is_open = False

    def __call__(self, text):
        self.is_open = False
        raise TimeoutError("synthetic child timeout")


class FakeUnexpectedReturnScorer(FakeTimeoutScorer):
    def __call__(self, text):
        return 0.01


def test_native_overflow_reports_actual_multiwindow_offsets():
    result = m.inspect_native_windows(SyntheticFastTokenizer(), "synthetic")
    assert result["full_token_count"] == 2200
    assert result["window_count"] == 2
    assert result["all_nonempty_offsets_covered"]
    assert result["distinct_offsets_covered"] == 2200


def test_incomplete_offset_coverage_is_rejected():
    class Broken(SyntheticFastTokenizer):
        def __call__(self, text, **kwargs):
            result = super().__call__(text, **kwargs)
            if kwargs.get("truncation") is True:
                result["offset_mapping"][1][100] = (0, 0)
            return result
    # The corrupted position is also present in the first window; use a unique
    # second-window offset to establish that coverage is checked, not assumed.
    class ReallyBroken(SyntheticFastTokenizer):
        def __call__(self, text, **kwargs):
            result = super().__call__(text, **kwargs)
            if kwargs.get("truncation") is True:
                result["offset_mapping"][1][215] = (0, 0)
            return result
    with pytest.raises(ValueError, match="do not cover"):
        m.inspect_native_windows(ReallyBroken(), "synthetic")


def test_forced_timeout_verifies_child_termination():
    result = m.forced_deadline_probe("synthetic", scorer_factory=FakeTimeoutScorer)
    assert result["status"] == "hard_timeout_worker_terminated"
    assert result["timeout_triggered"] is True
    assert result["worker_alive_after_close"] is False


def test_missing_timeout_is_not_accepted():
    result = m.forced_deadline_probe("synthetic", scorer_factory=FakeUnexpectedReturnScorer)
    assert result["status"] == "deadline_shutdown_needs_investigation"
    assert result["timeout_triggered"] is False


def test_report_stays_private_and_existing_report_is_not_overwritten(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(m, "_download_exact_variant", lambda *a, **kw: (tmp_path, DEFAULT_WOLF_SHA))
    out = Path("local-results/phase4b-boundary")
    report = m.run(
        output_dir=out, tokenizer_factory=lambda *_: SyntheticFastTokenizer(),
        scorer_factory=FakeTimeoutScorer,
    )
    assert report["status"] == "runtime_boundary_verification_pass"
    assert report["worker"]["timeout_triggered"] is True
    stored = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert stored["tokenizer"]["window_count"] == 2
    as_text = json.dumps(stored)
    assert "The fictional note discusses" not in as_text
    original = (out / "manifest.json").read_bytes()
    with pytest.raises(FileExistsError):
        m.run(output_dir=out, tokenizer_factory=lambda *_: SyntheticFastTokenizer(),
              scorer_factory=FakeTimeoutScorer)
    assert (out / "manifest.json").read_bytes() == original


def test_outside_ignored_results_is_rejected(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="local-results"):
        m.run(output_dir=tmp_path / "external", tokenizer_factory=lambda *_: SyntheticFastTokenizer(),
              scorer_factory=FakeTimeoutScorer)
