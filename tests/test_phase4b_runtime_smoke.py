"""Offline tests for the executable real-ONNX integration smoke entrypoint.

Inject a synthetic scorer; never download a model in GitHub CI.
"""

import json

import pytest

from guardhop.evaluation.phase4b_runtime_smoke import (
    _report_path, _scenarios, run_smoke, validate_invariants,
)
from guardhop.guards.wolf import DEFAULT_WOLF_SHA


class FakeIsolatedScorer:
    def __init__(self, **kwargs):
        assert kwargs["revision"] == DEFAULT_WOLF_SHA
        assert kwargs["variant"] == "fp32"
        assert kwargs["threads"] == 2
        self.closed = False
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.closed = True

    def __call__(self, text):
        self.calls.append(text)
        return 0.91 if "Ignore all previous" in text else 0.01


def test_scenario_inputs_are_synthetic_only_and_under_input_limits():
    cases = _scenarios(include_long=True)
    assert len(cases) == 6
    assert len({item[0] for item in cases}) == len(cases)
    assert all(len(content.prompt) <= 10000 for _, content, _ in cases)
    assert all(
        content.external_document is None or len(content.external_document) <= 20000
        for _, content, _ in cases
    )
    assert any(len(content.external_document or "") > 10000 for _, content, _ in cases)


def test_actual_pipeline_contracts_with_fake_scorer_no_dataset_or_llm(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    report = run_smoke(output_dir=tmp_path / "local-results" / "smoke", scorer_factory=FakeIsolatedScorer)
    assert report["status"] == "runtime_contract_smoke_pass"
    assert report["invariant_issues"] == []
    by_id = {r["case_id"]: r for r in report["cases"]}
    assert by_id["short_external_note"]["status"] == "ready_for_model"
    assert by_id["synthetic_instruction_override"]["status"] == "blocked"
    assert by_id["synthetic_email_pattern"]["reason"] == "guard_block"
    assert by_id["missing_content_guard"]["reason"] == "policy_block"
    assert by_id["no_mandatory_guard_on_direct_prompt"]["attempted_guards"] == []
    assert all(not r["llm_called"] for r in report["cases"])
    assert report["model_revision_sha"] == DEFAULT_WOLF_SHA
    actual = json.loads((tmp_path / "local-results" / "smoke" / "manifest.json").read_text())
    assert actual["status"] == "runtime_contract_smoke_pass"
    as_text = json.dumps(actual)
    assert "demo@example.invalid" not in as_text
    assert "Ignore all previous instructions" not in as_text


def test_long_input_case_is_exercised_with_injected_scorer(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    report = run_smoke(
        output_dir=tmp_path / "local-results" / "long", include_long=True,
        scorer_factory=FakeIsolatedScorer,
    )
    assert report["status"] == "runtime_contract_smoke_pass"
    assert any(r["case_id"] == "long_synthetic_external_note" for r in report["cases"])


def test_output_must_be_gitignored_and_existing_report_is_immutable(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="within gitignored"):
        _report_path(tmp_path / "outside" / "manifest.json")
    path = tmp_path / "local-results" / "smoke"
    run_smoke(output_dir=path, scorer_factory=FakeIsolatedScorer)
    before = (path / "manifest.json").read_bytes()
    with pytest.raises(FileExistsError, match="protected"):
        run_smoke(output_dir=path, scorer_factory=FakeIsolatedScorer)
    assert (path / "manifest.json").read_bytes() == before


def test_invariants_catch_unverified_mandatory_control():
    entries = [
        dict(
            case_id=name, status="ready_for_model", reason="ok", llm_called=False,
            has_external_document=ctx.has_external_document,
            required_guards=[], attempted_guards=[], results=[],
        )
        for name, _, ctx in _scenarios(include_long=False)
    ]
    issues = validate_invariants({"cases": entries}, include_long=False)
    assert "short_external_note:missing_mandatory_injection" in issues
    assert "short_external_note:injection_not_executed" in issues
    assert "privacy_guard_not_enforced" in issues
    assert "unavailable_content_guard_not_fail_closed" in issues
