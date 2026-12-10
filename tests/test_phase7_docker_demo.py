"""Packaging invariants for the local historical console, not a Docker smoke."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
OFF = "fe67734a-045a-4571-876c-6e6bffd0495c"
ON = "87d0cb2b-4a98-4093-9696-e4786296b661"


def config():
    return yaml.safe_load((ROOT / "compose.demo.yaml").read_text())


def test_demo_is_separate_from_gateway():
    assert set(config()["services"]) == {"console"}
    gateway = yaml.safe_load((ROOT / "compose.yaml").read_text())
    assert "gateway" in gateway["services"]
    assert "console" not in gateway["services"]
    assert "127.0.0.1:8000:8000" in gateway["services"]["gateway"]["ports"]


def test_demo_uses_existing_image_and_local_port():
    service = config()["services"]["console"]
    assert service["build"] == "."
    assert service["working_dir"] == "/app"
    assert service["command"] == ["uvicorn", "guardhop.evaluation.dashboard_api:create_dashboard_app",
                                  "--factory", "--host", "0.0.0.0", "--port", "8001"]
    assert service["ports"] == ["127.0.0.1:8001:8001"]
    assert "network_mode" not in service
    assert "env_file" not in service
    assert set(service["environment"]) == {"GUARDHOP_DASHBOARD_DB", "GUARDHOP_DASHBOARD_RUN_ID",
                                           "PYTHONDONTWRITEBYTECODE", "PYTHONUNBUFFERED"}
    assert service["environment"]["GUARDHOP_DASHBOARD_RUN_ID"] == OFF
    assert service["environment"]["GUARDHOP_DASHBOARD_DB"] == f"local-results/measurements/phase6/{OFF}/audit.sqlite3"


def test_only_required_inputs_are_bound_read_only():
    mounts = config()["services"]["console"]["volumes"]
    paths = ["data/phase6/routing_reviewed_extension_v1.json",
             f"local-results/measurements/phase6/{OFF}", f"local-results/measurements/phase6/{ON}"]
    assert len(mounts) == len(paths)
    for mount, relative in zip(mounts, paths):
        assert mount == {"type": "bind", "source": "./" + relative,
                         "target": "/app/" + relative, "read_only": True,
                         "bind": {"create_host_path": False}}


def test_demo_has_no_privilege_override_or_secret_mount():
    service = config()["services"]["console"]
    assert service["read_only"] is True
    assert service["cap_drop"] == ["ALL"]
    assert service["security_opt"] == ["no-new-privileges:true"]
    assert not any(key in service for key in ("privileged", "user", "devices", "secrets", "cap_add"))
    # The existing image runs as appuser and excludes these host paths.
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert "USER appuser\n" in dockerfile
    ignored = (ROOT / ".dockerignore").read_text().splitlines()
    assert {"local-results", "private-data", ".env", ".env.*"} <= set(ignored)


def test_healthcheck_requires_configured_historical_run():
    check = config()["services"]["console"]["healthcheck"]["test"]
    assert check[:3] == ["CMD", "python", "-c"]
    assert "/api/v1/dashboard/overview" in check[3]
    assert "recorded_count" in check[3] and OFF in check[3] and "774" in check[3]
    compile(check[3], "healthcheck", "exec")
