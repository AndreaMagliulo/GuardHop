"""Offline contract tests for the opt-in Phase 5 HTTP smoke."""

import json
from pathlib import Path


def test_http_smoke_offline_contract_and_sanitized_report(
    tmp_path, monkeypatch
):
    from guardhop.evaluation.phase5_http_real_smoke import run_smoke
    from guardhop.main import app, get_security_runtime

    monkeypatch.chdir(tmp_path)
    instances = []

    class FakeScorer:
        def __init__(self, **kwargs):
            self.closed = False
            instances.append(self)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.closed = True

        def __call__(self, text):
            return (
                0.95
                if "Ignore all previous instructions" in text
                else 0.02
            )

    output_dir = Path(
        "local-results/measurements/phase5/offline-http-contract"
    )

    report = run_smoke(
        output_dir=output_dir,
        scorer_factory=FakeScorer,
    )

    assert report["status"] == "http_contract_smoke_pass"

    assert [
        (case["case_id"], case["http_status"])
        for case in report["cases"]
    ] == [
        ("benign_external_note", 200),
        ("synthetic_instruction_override", 403),
        ("synthetic_email_pattern", 403),
        ("missing_content_guard", 403),
        ("direct_benign_prompt", 200),
    ]

    assert len(instances) == 1
    assert instances[0].closed
    assert get_security_runtime not in app.dependency_overrides

    manifest = output_dir / "manifest.json"
    assert manifest.is_file()
    assert json.loads(manifest.read_text(encoding="utf-8")) == report

    content = manifest.read_text(encoding="utf-8")
    assert "Ignore all previous instructions" not in content
    assert "demo@example.invalid" not in content
