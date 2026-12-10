"""Public HTML contracts for the guided replay's native navigation."""

from html.parser import HTMLParser
from urllib.parse import urlsplit

import pytest
from test_phase6_pipeline_inspector import dataset, snapshot, local_root, evidence  # noqa: F401
from test_phase7_guided_demo import demo_client  # noqa: F401


class Markup(HTMLParser):
    def __init__(self, body):
        super().__init__(convert_charrefs=True)
        self.elements = []
        self.feed(body)

    def attrs(self, tag):
        return [attrs for name, attrs in self.elements if name == tag]

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))


@pytest.mark.parametrize("step,title", tuple(enumerate(("Input", "Router", "Safety Floor", "Guardrails", "Outcome"))))
def test_stage_links_have_native_focus_destination(demo_client, step, title):
    response = demo_client.get(f"/demo?scenario=multi_risk&step={step}")
    assert response.status_code == 200
    doc = Markup(response.text)
    targets = [a for a in doc.attrs("nav") if a.get("id") == "demo-stages"]
    assert len(targets) == 1
    assert targets[0]["tabindex"] == "-1"
    assert targets[0]["aria-label"] == "Pipeline stages"
    links = [a for a in doc.attrs("a") if urlsplit(a.get("href", "")).path == "/demo"
             and urlsplit(a["href"]).query]
    assert links
    assert all(urlsplit(a["href"]).fragment == "demo-stages" for a in links)
    active = [a for a in links if a.get("aria-current") == "step"]
    assert len(active) == 1
    assert urlsplit(active[0]["href"]).query == f"scenario=multi_risk&step={step}"
    assert f"<title>GuardHop | Guided demo: {title}</title>" in response.text
    stage = next(a for a in doc.attrs("section") if a.get("class") == "demo-stage")
    assert stage["aria-labelledby"] == "demo-stage-heading"
    assert len([a for a in doc.attrs("h2") if a.get("id") == "demo-stage-heading"]) == 1
    assert "script-src 'none'" in response.headers["content-security-policy"]
    assert not doc.attrs("script")


@pytest.mark.parametrize("path,title", [("/", "Overview"), ("/performance", "Performance"), ("/inspector", "Pipeline inspector")])
def test_distinct_page_titles(demo_client, path, title):
    assert f"<title>GuardHop | {title}</title>" in demo_client.get(path).text


def test_error_page_does_not_claim_a_stage(demo_client):
    page = demo_client.get("/demo?step=99")
    assert page.status_code == 400
    assert "<title>GuardHop | Historical evidence</title>" in page.text
    assert 'id="demo-stages"' not in page.text
