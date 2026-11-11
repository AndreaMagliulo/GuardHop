"""Pure and offline resource probe argument/preflight tests."""

import pytest
from guardhop.evaluation.resource_wolf_probe import child_command, preflight, BYTES_GIB


def test_pinned_command_contains_only_explicit_options(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "local-results" / "measurements" / "lara"
    command = child_command("edge-int8-int4", 40, 2, path)
    assert command[1:3] == ["-m", "guardhop.evaluation.wolf_probe"]
    assert command[command.index("--variant")+1] == "edge-int8-int4"
    assert command[command.index("--revision")+1] == "e311bc5648fa2c86ca637e6db819e68fc0bb5ccd"
    assert command[command.index("--limit")+1] == "40"


@pytest.mark.parametrize("variant,limit,threads", [
    ("arbitrary-path", 40, 2), ("fp32", 201, 2),
    ("fp32", 3, 2), ("fp32", 40, 8),
])
def test_unapproved_resource_run_rejected(tmp_path, monkeypatch,variant,limit,threads):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError):
        child_command(variant, limit, threads, tmp_path / "local-results" / "a")


def test_outside_ignored_local_dir_rejected(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError,match="local-results"):
        child_command("fp32",40,2,tmp_path / "docs" / "results")


@pytest.mark.parametrize("memory,disk", [(0,3),(3,0),(2*BYTES_GIB-1,3*BYTES_GIB),(3*BYTES_GIB,2*BYTES_GIB-1)])
def test_preflight_rejects_low_available_resources(memory,disk):
    with pytest.raises(RuntimeError):
        preflight(memory,disk)


def test_preflight_accepts_2gib_ram_and_disk():
    preflight(2*BYTES_GIB,2*BYTES_GIB)
