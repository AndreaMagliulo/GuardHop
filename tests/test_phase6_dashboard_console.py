"""Server-rendered local console; historical JSON contracts remain authoritative."""

import pytest
from fastapi.testclient import TestClient
from guardhop.evaluation.dashboard_api import create_dashboard_app
from test_phase6_pipeline_inspector import dataset, snapshot, local_root, evidence  # noqa: F401


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GUARDHOP_DASHBOARD_DB", raising=False)
    monkeypatch.delenv("GUARDHOP_DASHBOARD_RUN_ID", raising=False)
    with TestClient(create_dashboard_app(), base_url="http://127.0.0.1") as c:
        yield c


@pytest.fixture
def bound_client(evidence):
    with TestClient(create_dashboard_app(), base_url="http://127.0.0.1") as c:
        yield c


@pytest.mark.parametrize("path", ["/", "/performance", "/inspector"])
def test_console_shell_without_configured_run(client, path):
    result = client.get(path)
    assert result.status_code == 200
    assert "text/html" in result.headers["content-type"]
    assert "No historical run configured" in result.text
    assert 'href="/console/styles.css"' in result.text
    assert "<script" not in result.text
    assert client.get("/api/v1/dashboard/overview").json() == {"detail": "dashboard_disabled"}


def test_explicit_asset_route(client):
    result = client.get("/console/styles.css")
    assert result.status_code == 200
    assert result.headers["content-type"].startswith("text/css")
    assert result.content


@pytest.mark.parametrize("path", ["/", "/performance", "/inspector", "/console/styles.css"])
def test_console_security_headers(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cross-origin-resource-policy"] == "same-origin"
    csp = response.headers["content-security-policy"]
    assert "default-src 'none'" in csp
    assert "script-src 'none'" in csp
    assert "style-src 'self'" in csp
    assert "connect-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "form-action 'self'" in csp
    assert "unsafe-inline" not in csp
    assert "unsafe-eval" not in csp
    assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize("path", ["/console/unknown.js", "/console/../logger.py",
                                    "/console/%2e%2e/logger.py", "/console/data.sqlite3",
                                    "/console/index.html", "/console/app.js", "/console/app.js/", "/docs"])
def test_no_generic_static_file_server(client, path):
    assert client.get(path).status_code == 404


@pytest.mark.parametrize("path", ["/", "/performance", "/inspector", "/console/styles.css"])
def test_console_rejects_non_get_and_untrusted_host(client, path):
    assert client.post(path).status_code == 405
    assert client.get(path, headers={"Host": "external.invalid"}).status_code == 400


def test_missing_source_not_disguised_as_valid_run(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GUARDHOP_DASHBOARD_DB", "local-results/missing.sqlite3")
    monkeypatch.setenv("GUARDHOP_DASHBOARD_RUN_ID", "00000000-0000-0000-0000-000000000001")
    with TestClient(create_dashboard_app(), base_url="http://localhost") as c:
        assert "Historical evidence unavailable" in c.get("/").text
        response = c.get("/api/v1/dashboard/overview")
        assert response.status_code == 503
        assert response.json() == {"detail": "dashboard_source_unavailable"}
        assert not (tmp_path / "local-results").exists()


def test_bound_overview_has_real_counts_and_detector_filter(bound_client, snapshot):
    first = bound_client.get("/")
    assert first.status_code == 200
    assert str(snapshot.manifest.run_id) in first.text
    assert "Security / latency trade-off" in first.text
    assert 'name="detector"' in first.text
    assert "Injection detection coverage" in first.text
    assert "6 <small>/ 18</small>" in first.text
    second = bound_client.get("/?detector=privacy")
    assert "Privacy detection coverage" in second.text
    assert "<script" not in second.text
    assert "N/A" in second.text  # Undefined rates are not fabricated zeros.


def test_inspector_visualizes_omission_not_success(bound_client):
    page = bound_client.get("/inspector?case=0&repetition=0")
    assert page.status_code == 200
    assert 'name="case"' in page.text and 'name="repetition"' in page.text
    assert 'value="0" selected' in page.text
    assert "Decision trace" in page.text
    assert "Passed with omissions" in page.text
    assert "Selected, not attempted" in page.text
    assert "Policy omission" in page.text
    assert "1.25 ms" in page.text
    assert "<script" not in page.text
    assert "private-" not in page.text


def test_inspector_missing_incomplete_and_no_selection(bound_client):
    page = bound_client.get("/inspector?case=1&repetition=0")
    assert page.status_code == 200
    assert "Missing observation" in page.text
    assert "Incomplete observation" in page.text
    assert "No selection" in page.text
    assert "capture_failed" in page.text
    assert "router_error" in page.text
    assert "0.00 ms" not in page.text


def test_empty_known_route_not_labeled_safe(bound_client):
    page = bound_client.get("/inspector?case=2&repetition=0")
    assert "No checks selected" in page.text
    assert "Missing observation" in page.text


def test_performance_keeps_pair_metrics(bound_client):
    page = bound_client.get("/performance")
    assert page.status_code == 200
    assert "Control load" in page.text
    assert "Candidate pairs" in page.text
    assert "Block-to-pass" in page.text
    assert "N/A" in page.text


@pytest.mark.parametrize("path", ["/?detector=private-sentinel", "/?detector=injection&detector=privacy",
                                   "/?db=private-sentinel", "/inspector?case=00", "/inspector?case=-1",
                                   "/inspector?case=99999999999", "/inspector?repetition=private-sentinel",
                                   "/performance?run_id=private-sentinel", "/inspector?case=0&case=1"])
def test_presentation_filters_are_bounded_and_do_not_echo(bound_client, path):
    page = bound_client.get(path)
    assert page.status_code == 400
    assert "private-sentinel" not in page.text
    assert "Invalid view selection" in page.text


@pytest.mark.parametrize("path", ["/inspector?case=3", "/inspector?repetition=2"])
def test_out_of_plan_view(bound_client, path):
    assert bound_client.get(path).status_code == 404


def test_browser_link_tracking_parameter_is_ignored(bound_client):
    assert bound_client.get("/?utm_source=chatgpt.com").status_code == 200


def test_html_reads_do_not_change_evidence_or_json(bound_client, evidence):
    before = evidence.read_bytes()
    urls = ("/api/v1/dashboard/overview", "/api/v1/dashboard/cases",
            "/api/v1/dashboard/cases/0/repetitions/0")
    saved = [bound_client.get(url).content for url in urls]
    for path in ("/", "/?detector=privacy", "/performance", "/inspector?case=0&repetition=1"):
        assert bound_client.get(path).status_code == 200
    assert [bound_client.get(url).content for url in urls] == saved
    assert evidence.read_bytes() == before
    assert list(evidence.parent.iterdir()) == [evidence]


def test_control_load_reports_separate_eligible_denominators(bound_client):
    page = bound_client.get("/performance")
    assert "Mean checks" in page.text
    assert "Selected</span>" in page.text and "Attempted</span>" in page.text
    # Robust has 4 recorded observations, but only 3 contain a selection.
    assert "n=3" in page.text and "n=4" in page.text


def test_provisional_scope_visible_without_expanding_details(bound_client):
    for path in ("/", "/performance", "/inspector"):
        page = bound_client.get(path)
        assert "Historical snapshot · provisional labels" in page.text
        assert "Preflight only · no LLM" in page.text


def test_long_query_and_tracking_value_rejected(bound_client):
    assert bound_client.get("/?utm_source=" + "a" * 300).status_code == 400
    assert bound_client.get("/?utm_source=private-sentinel").status_code == 400
