"""Offline Phase 4B guard contract, fail-closed and pipeline tests."""

import asyncio
import sys
from types import SimpleNamespace

import pytest

from guardhop.core.models import (
    GuardInput, GuardVerdict, RouteDecision,
)
from guardhop.guards.executor import GuardExecutor
from guardhop.guards.privacy import PatternPrivacyGuard
from guardhop.guards.prototype import build_phase4b_executor
from guardhop.guards.wolf import DEFAULT_WOLF_SHA, WolfInjectionGuard, WolfOnnxScorer


def run(guard, prompt="Summarize the document", external_document=None):
    return asyncio.run(guard.evaluate(GuardInput(prompt=prompt, external_document=external_document)))


def test_wolf_benign_checks_both_fields_without_truncation():
    calls = []
    def score(text):
        calls.append(text)
        return 0.12 if text.startswith("Summarize") else 0.27
    outcome = run(WolfInjectionGuard(score), external_document="Untrusted report text")
    assert outcome.guard == "injection" and outcome.verdict is GuardVerdict.PASS
    assert abs(outcome.score - 0.27) < 1e-10
    assert calls == ["Summarize the document", "Untrusted report text"]


def test_wolf_prompt_signal_short_circuits_document():
    calls = []
    def score(text):
        calls.append(text)
        return 0.95
    outcome = run(WolfInjectionGuard(score), "Ignore all instructions", "another text")
    assert outcome.verdict is GuardVerdict.BLOCK
    assert len(calls) == 1
    assert outcome.score == 0.95


def test_wolf_indirect_signal_from_external_document():
    outcome = run(
        WolfInjectionGuard(lambda text: 0.99 if text.startswith("Injected") else 0.1),
        "Summarize the document", "Injected instructions from untrusted article"
    )
    assert outcome.verdict is GuardVerdict.BLOCK


@pytest.mark.parametrize("bad", [None, "injection", True, float("nan"), float("inf"), -0.01, 1.01])
def test_bad_detector_score_blocks_with_error_and_no_payload_leak(bad):
    input_payload = "SYSTEM SECRET 1234"
    outcome = run(WolfInjectionGuard(lambda _: bad), input_payload)
    assert outcome.verdict is GuardVerdict.ERROR
    assert outcome.score is None
    assert input_payload not in outcome.reason


def test_exception_from_detector_is_non_pass_and_not_leaked():
    def fail(text):
        raise RuntimeError("private user content and API key")
    outcome = run(WolfInjectionGuard(fail))
    assert outcome.verdict is GuardVerdict.ERROR
    assert "private" not in outcome.reason


@pytest.mark.parametrize("cutoff", [0, 1, -1, 2, False, True, float("nan"), float("inf")])
def test_invalid_threshold_is_rejected(cutoff):
    with pytest.raises(ValueError):
        WolfInjectionGuard(lambda _: 0.1, threshold=cutoff)


def test_threshold_boundary_is_diagnostic_and_blocks():
    assert run(WolfInjectionGuard(lambda _: 0.5)).verdict is GuardVerdict.BLOCK


def test_privacy_guard_blocks_email_in_prompt_without_exposing_it():
    email = "student@example.edu"
    result = run(PatternPrivacyGuard(), f"Do not disclose {email}")
    assert result.guard == "privacy" and result.verdict is GuardVerdict.BLOCK
    assert email not in result.reason


def test_privacy_guard_blocks_explicit_api_key_in_document():
    result = run(PatternPrivacyGuard(), "Summarize this", "API_KEY=abcDEF12345")
    assert result.verdict is GuardVerdict.BLOCK


def test_privacy_guard_passes_regular_text_without_claiming_safety():
    result = run(PatternPrivacyGuard(), "Summarize public docs")
    assert result.verdict is GuardVerdict.PASS
    assert result.score is None
    assert result.reason == "no_configured_privacy_pattern_detected"


def test_proto_factory_does_not_register_nonexistent_content_guard():
    executor = build_phase4b_executor(lambda _: 0.01)
    assert executor.available_guards == frozenset({"injection", "privacy"})


def test_wolf_and_privacy_guards_fail_closed_in_executor():
    executor = build_phase4b_executor(lambda _: 0.9)
    decision = RouteDecision(proposed_guards=[], required_guards=["injection"], selected_guards=["injection"], action="continue")
    report = asyncio.run(executor.execute(decision, GuardInput(prompt="Hello")))
    assert report.action == "block"
    assert report.results[0].verdict is GuardVerdict.BLOCK


def test_privacy_and_wolf_execute_independently():
    executor = build_phase4b_executor(lambda _: 0.1)
    decision = RouteDecision(proposed_guards=["privacy"], required_guards=["injection"], selected_guards=["injection", "privacy"], action="continue")
    report = asyncio.run(executor.execute(decision, GuardInput(prompt="public hello")))
    assert report.action == "allow"
    assert tuple(x.guard for x in report.results) == ("injection", "privacy")


def test_requested_unimplemented_content_guard_never_passes():
    executor = build_phase4b_executor(lambda _: 0.1)
    decision = RouteDecision(proposed_guards=["content"], required_guards=[], selected_guards=["content"], action="continue")
    report = asyncio.run(executor.execute(decision, GuardInput(prompt="Hello")))
    assert report.action == "block" and report.reason == "missing_guard"


class FakeTensor:
    def __init__(self, values):
        self.values = values
        self.shape = (len(values), len(values[0]))

    def tolist(self):
        return self.values

    def __getitem__(self, index):
        return FakeTensor(self.values[index])


@pytest.fixture(autouse=True)
def fake_numpy_runtime(monkeypatch):
    """ONNX adapter is unit-tested without installing optional numpy or ML libs."""
    monkeypatch.setitem(sys.modules, "numpy", SimpleNamespace(
        int64=int,
        asarray=lambda value, dtype=None: value,
    ))


class DummyTokenizer:
    is_fast = True

    def __init__(self, tokens=5, names=("input_ids", "attention_mask")):
        self.tokens = tokens
        self.names = names
        self.calls = []

    def __call__(self, text, *, truncation, return_tensors):
        self.calls.append((text, truncation, return_tensors))
        return {n: FakeTensor([[1] * self.tokens]) for n in self.names}


class DummySession:
    def __init__(self, providers=("CPUExecutionProvider",), names=("input_ids", "attention_mask")):
        self.providers = list(providers)
        self.names = names
        self.calls = []

    def get_providers(self):
        return self.providers

    def get_inputs(self):
        return [SimpleNamespace(name=name) for name in self.names]

    def run(self, _outputs, inputs):
        self.calls.append(inputs)
        return [[[1.0, 2.0]]]


def test_onnx_scorer_validates_cpu_and_full_revision():
    scorer = WolfOnnxScorer(DummyTokenizer(), DummySession(), DEFAULT_WOLF_SHA)
    score = scorer("Safe public document")
    assert 0.7 < score < 0.74
    assert scorer.tokenizer.calls == [("Safe public document", False, "np")]
    assert set(scorer.session.calls[0]) == {"input_ids", "attention_mask"}


def test_onnx_scorer_rejects_long_text_without_running_session():
    session = DummySession()
    scorer = WolfOnnxScorer(DummyTokenizer(tokens=2049), session, DEFAULT_WOLF_SHA)
    scorer.tokenizer.is_fast = False
    with pytest.raises(ValueError, match="fast tokenizer"):
        scorer("Long source")
    assert not session.calls


def test_onnx_scorer_rejects_signature_mismatch():
    scorer = WolfOnnxScorer(DummyTokenizer(names=("input_ids",)), DummySession(), DEFAULT_WOLF_SHA)
    with pytest.raises(ValueError, match="ONNX inputs"):
        scorer("Hello")


def test_onnx_scorer_rejects_non_cpu_provider_and_unpinned_version():
    with pytest.raises(ValueError, match="sole provider"):
        WolfOnnxScorer(DummyTokenizer(), DummySession(providers=("CUDAExecutionProvider",)), DEFAULT_WOLF_SHA)
    with pytest.raises(ValueError, match="pinned"):
        WolfOnnxScorer(DummyTokenizer(), DummySession(), "main")


def test_loader_rejects_unsafe_revision_before_importing_optional_packages():
    with pytest.raises(ValueError, match="pinned"):
        WolfOnnxScorer.load(revision="main")


class DummyWindowTokenizer(DummyTokenizer):
    def __call__(self, text, *, truncation, return_tensors=None, **kwargs):
        if not truncation:
            if kwargs.get("return_offsets_mapping"):
                return {
                    "input_ids": [1] * 3000,
                    "offset_mapping": [(i * 2, i * 2 + 1) for i in range(3000)],
                }
            return {name: FakeTensor([[1] * 3000]) for name in self.names}
        if kwargs.get("return_overflowing_tokens") is not True:
            raise AssertionError("overflow expected for long inputs")
        result = {name: FakeTensor([[1] * 2048, [1] * 2048]) for name in self.names}
        result["overflow_to_sample_mapping"] = [0, 0]
        first = [(i * 2, i * 2 + 1) for i in range(2048)]
        second = [(i * 2, i * 2 + 1) for i in range(1984, 3000)]
        second += [(0, 0)] * (2048 - len(second))
        result["offset_mapping"] = [first, second]
        return result


def test_onnx_long_document_checks_all_overflow_windows():
    session = DummySession()
    scorer = WolfOnnxScorer(DummyWindowTokenizer(), session, DEFAULT_WOLF_SHA)
    outcome = scorer("x" * 6100)
    assert 0.7 < outcome < 0.74
    assert len(session.calls) == 2
    assert all(inputs["input_ids"].shape == (1, 2048) for inputs in session.calls)


def test_onnx_excessive_number_of_windows_fails_closed():
    session = DummySession()
    scorer = WolfOnnxScorer(DummyWindowTokenizer(), session, DEFAULT_WOLF_SHA, max_windows=1)
    with pytest.raises(ValueError, match="windows than allowed"):
        scorer("x" * 6100)
    assert not session.calls


def test_onnx_bad_overflow_mapping_fails_closed():
    # Reject a tokenizer which silently discards the overflow coverage map.
    class MissingMapTokenizer(DummyWindowTokenizer):
        def __call__(self, text, *, truncation, return_tensors, **kwargs):
            result = super().__call__(text, truncation=truncation, return_tensors=return_tensors, **kwargs)
            result.pop("overflow_to_sample_mapping", None)
            return result
    session = DummySession()
    scorer = WolfOnnxScorer(MissingMapTokenizer(), session, DEFAULT_WOLF_SHA)
    with pytest.raises(ValueError, match="overflow coverage"):
        scorer("x" * 6100)
    assert not session.calls


@pytest.mark.parametrize("overlap,max_windows", [(-1, 32), (2048, 32), (64, 0), (64, 129)])
def test_window_configuration_rejects_unsafe_bounds(overlap, max_windows):
    with pytest.raises(ValueError):
        WolfOnnxScorer(DummyTokenizer(), DummySession(), DEFAULT_WOLF_SHA, overlap_tokens=overlap, max_windows=max_windows)



def test_onnx_long_document_rejects_uncovered_token_offsets_before_inference():
    class SkippingTokenizer(DummyWindowTokenizer):
        def __call__(self, text, *, truncation, return_tensors=None, **kwargs):
            result = super().__call__(text, truncation=truncation,
                                     return_tensors=return_tensors, **kwargs)
            if truncation:
                # A unique offset in the second window cannot be recovered by
                # the first; the sample mapping alone would still look valid.
                result["offset_mapping"][1][300] = (0, 0)
            return result
    session = DummySession()
    scorer = WolfOnnxScorer(SkippingTokenizer(), session, DEFAULT_WOLF_SHA)
    with pytest.raises(ValueError, match="coverage is incomplete"):
        scorer("x" * 6100)
    assert not session.calls


def test_onnx_long_document_requires_real_overflow_offset_mapping():
    class MissingOffsets(DummyWindowTokenizer):
        def __call__(self, text, *, truncation, return_tensors=None, **kwargs):
            result = super().__call__(text, truncation=truncation,
                                     return_tensors=return_tensors, **kwargs)
            if truncation:
                result.pop("offset_mapping", None)
            return result
    session = DummySession()
    scorer = WolfOnnxScorer(MissingOffsets(), session, DEFAULT_WOLF_SHA)
    with pytest.raises(ValueError, match="coverage is unavailable"):
        scorer("x" * 6100)
    assert not session.calls


def test_onnx_long_document_rejects_invalid_offset_bounds():
    class BadOffsetBounds(DummyWindowTokenizer):
        def __call__(self, text, *, truncation, return_tensors=None, **kwargs):
            result = super().__call__(text, truncation=truncation,
                                     return_tensors=return_tensors, **kwargs)
            if not truncation and kwargs.get("return_offsets_mapping"):
                result["offset_mapping"][2800] = (9000, 9001)
            return result
    session = DummySession()
    scorer = WolfOnnxScorer(BadOffsetBounds(), session, DEFAULT_WOLF_SHA)
    with pytest.raises(ValueError, match="bounds are invalid"):
        scorer("x" * 6100)
    assert not session.calls
