"""Offline tests for the opt-in chat smoke CLI and report destination."""

from pathlib import Path

import pytest

from guardhop.evaluation.phase5_http_chat_ollama_smoke import (
    SmokeFailure,
    main,
    manifest_path,
)


def test_cli_help_does_not_require_runtime(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    assert "--out-dir" in capsys.readouterr().out
    assert not (tmp_path / "local-results").exists()


def test_cli_requires_explicit_destination(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2
    assert not (tmp_path / "local-results").exists()


def test_manifest_path_accepts_fresh_local_subdirectory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    destination = Path("local-results/measurements/phase5/chat-001")
    assert manifest_path(destination) == destination / "manifest.json"
    assert not destination.exists()


@pytest.mark.parametrize("destination", ["local-results", "outside", "local-results/../outside"])
def test_manifest_path_rejects_destinations_outside_local_subdirectory(
    tmp_path, monkeypatch, destination,
):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SmokeFailure, match="invalid_manifest_location"):
        manifest_path(Path(destination))
    assert not (tmp_path / "outside").exists()


def test_manifest_path_does_not_overwrite_existing_report(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    destination = Path("local-results/measurements/phase5/chat-001")
    destination.mkdir(parents=True)
    manifest = destination / "manifest.json"
    manifest.write_text('{"status":"previous"}\n', encoding="utf-8")
    with pytest.raises(SmokeFailure, match="manifest_already_exists"):
        manifest_path(destination)
    assert manifest.read_text(encoding="utf-8") == '{"status":"previous"}\n'
