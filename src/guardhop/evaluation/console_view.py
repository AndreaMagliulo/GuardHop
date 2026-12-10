"""Pure HTML presentation of already-validated historical projections.

No source selection, metric recalculation, I/O to an experiment, or execution.
Only fixed template markup is trusted; all dynamic text goes through escape.
The charts encode the existing values and never substitute zeros for nulls.
"""

from __future__ import annotations

from html import escape
from importlib.resources import files
from math import ceil
from string import Template

from guardhop.evaluation.final_evidence import FinalEvidence


_NAV = (("overview", "/", "Overview"), ("performance", "/performance", "Performance"),
        ("inspector", "/inspector", "Pipeline inspector"), ("demo", "/demo", "Guided demo"))
_NAMES = {"static": "Static Full", "naive": "Naive Adaptive", "robust": "Robust Adaptive"}
_SHORT = {"static": "Static", "naive": "Naive", "robust": "Robust"}
_COLORS = {"static": "#526474", "naive": "#a16b2e", "robust": "#365fa5"}
_GUARDS = {"injection": "Injection", "privacy": "Privacy", "content": "Content"}
_STATES = {
    "pass": ("ok", "Pass"), "block": ("block", "Block"),
    "error": ("omission", "Error"), "timeout": ("omission", "Timeout"),
    "not_selected": ("absent", "Not selected"),
    "selected_not_attempted": ("absent", "Selected, not attempted"),
    "unavailable": ("absent", "Unavailable"), "no_selection": ("absent", "No selection"),
}


def _text(value: object) -> str:
    return escape(str(value), quote=True)


def _number(value: float | int | None, digits: int = 2) -> str:
    return "N/A" if value is None else f"{value:.{digits}f}".rstrip("0").rstrip(".")


def _ms(value: float | None) -> str:
    return "N/A" if value is None else f"{_number(value, 3)} ms"


def _rate(value: dict) -> str:
    if value["value"] is None:
        return f'N/A ({value["numerator"]}/{value["denominator"]})'
    return f'{100 * value["value"]:.1f}% ({value["numerator"]}/{value["denominator"]})'


def _guards(value: list[str] | None) -> str:
    if value is None:
        return "Not observed"
    return ", ".join(_GUARDS[v] for v in value) if value else "None"


def _title(title: str) -> str:
    return (f'<div class="title-row"><h1>{_text(title)}</h1>'
            '<span class="scope">Preflight only · no LLM</span></div>')


def _panel(title: str, content: str, hint: str = "", extra: str = "") -> str:
    return (f'<section class="panel {extra}"><header class="panel-head">'
            f'<h2>{_text(title)}</h2><span class="hint">{_text(hint)}</span></header>{content}</section>')


def _details(title: str, content: str) -> str:
    return (f'<details class="detail-row"><summary>{_text(title)}</summary>'
            f'<div class="content">{content}</div></details>')


def _table(headers: tuple[str, ...], rows: list[tuple], label: str) -> str:
    head = "".join(f'<th scope="col">{_text(c)}</th>' for c in headers)
    body = "".join('<tr><th scope="row">' + _text(row[0]) + '</th>' +
                   "".join(f'<td>{_text(c)}</td>' for c in row[1:]) + '</tr>' for row in rows)
    return (f'<div class="scroll" tabindex="0" role="region" aria-label="{_text(label)}">'
            f'<table class="details-table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')


def _bar(values: tuple[tuple[float, str], ...], scale: float) -> str:
    """Stack quantities on a common zero-origin scale; CSS/JS not required."""
    if not scale or scale < 0:
        return '<span class="hint">N/A</span>'
    start = 0.0
    parts = ['<rect x="0" y="0" width="100" height="8" rx="2" fill="#e6ebef"/>']
    for value, color in values:
        width = 100 * value / scale
        if width:
            parts.append(f'<rect x="{start:.5f}" y="0" width="{width:.5f}" height="8" fill="{color}"/>')
        start += width
    return '<svg class="load-bar" viewBox="0 0 100 8" preserveAspectRatio="none" aria-hidden="true">' + "".join(parts) + '</svg>'


def _latency_panel(rows: list[dict], *, individual: bool = False) -> str:
    if individual:
        values = [(r["baseline"], r["preflight_duration_ms"], None) for r in rows]
    else:
        values = [(r["baseline"], r["descriptive"]["latency"]["p50_ms"],
                   r["descriptive"]["latency"]["p95_ms"]) for r in rows]
    scale = max((x for _, a, b in values for x in (a, b) if x is not None), default=0)
    pieces = []
    for baseline, a, b in values:
        label = _ms(a) if individual else f'{_ms(a)} / {_ms(b)}'
        bars = '<span class="hint">N/A</span>' if a is None else _bar(((a, _COLORS[baseline]),), scale or 1)
        if b is not None:
            bars += _bar(((b, "#9baebc"),), scale or 1)
        pieces.append(f'<div class="bar-row"><div class="bar-label"><span>{_SHORT[baseline]}</span>'
                      f'<strong>{_text(label)}</strong></div>{bars}</div>')
    return _panel("Preflight duration" if individual else "Latency", '<div class="latency-inner">' +
                  "".join(pieces) + '</div>', "Measured ms" if individual else "p50 / p95 · ms", "latency")


def _tradeoff(rows: list[dict]) -> str:
    points = []
    for row in rows:
        d = row["descriptive"]
        points.append((row["baseline"], d["latency"]["p50_ms"], d["oracle_route_omission_rate"]))
    # The chart scale is presentation-only; the metric values come directly from the read model.
    max_x = max(1, ceil(max((v for _, v, _ in points if v is not None), default=0)))
    left, top, width, height = 58, 18, 535, 220
    svg = ['<svg class="plot" viewBox="0 0 620 298" role="img" aria-label="Median preflight latency versus annotated routing omissions; exact values below">']
    for pct in (0, 25, 50, 75, 100):
        y = top + height * (1 - pct / 100)
        svg.append(f'<path class="gridline" d="M{left} {y}h{width}"/><text x="{left-9}" y="{y+4}" text-anchor="end">{pct}%</text>')
    for i in range(5):
        x = left + width * i / 4
        svg.append(f'<path class="gridline" d="M{x} {top}v{height}"/><text x="{x}" y="{top+height+22}" text-anchor="middle">{_number(max_x*i/4)}</text>')
    svg.append(f'<text class="axis-title" x="{left+width/2}" y="286" text-anchor="middle">Median preflight (ms)</text>')
    for baseline, latency, omission in points:
        if latency is None or omission["value"] is None:
            continue
        x = left + width * latency / max_x
        y = top + height * (1 - omission["value"])
        svg.append(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="7" fill="{_COLORS[baseline]}" stroke="white" stroke-width="2"><title>{_SHORT[baseline]}: {_ms(latency)}, {_rate(omission)}</title></circle>')
    svg.append('</svg>')
    key = []
    for baseline, latency, omission in points:
        key.append(f'<div class="plot-key"><span class="series-key {baseline}" aria-hidden="true"></span>'
                   f'<strong>{_SHORT[baseline]}</strong><span>{_text(_ms(latency))}</span>'
                   f'<span>{_text(_rate(omission))}</span></div>')
    return _panel("Security / latency trade-off", '<div class="plot-wrap">' + "".join(svg) +
                  '</div><div class="plot-footer">' + "".join(key) + '</div>', "Annotated routing omissions", "plot-panel")


def _workload(rows: list[dict]) -> str:
    fields = ("mean_selected_guards", "mean_attempted_guards")
    scale = max((r["descriptive"][f] or 0 for r in rows for f in fields), default=0) or 1
    pieces = []
    for r in rows:
        d = r["descriptive"]
        selected = d[fields[0]]
        attempted = d[fields[1]]
        # Selection and recording denominators can differ; never subtract or stack these means.
        bars = []
        for label, value, count, color in (
                ("Selected", selected, d["selection_count"], "#9baebc"),
                ("Attempted", attempted, d["recorded_count"], _COLORS[r["baseline"]])):
            bar = '<span class="hint">N/A</span>' if value is None else _bar(((value, color),), scale)
            bars.append(f'<div class="load-pair"><span>{label}</span>{bar}'
                        f'<strong>{_number(value, 3)}</strong><small>n={count}</small></div>')
        pieces.append(f'<div class="load-row"><h3>{_SHORT[r["baseline"]]}</h3>' + "".join(bars) + '</div>')
    return _panel("Control load", '<div class="load-inner">' + "".join(pieces) + '</div>', "Mean checks · eligible trials")


def _summary(run: dict) -> str:
    data = ((f'{run["recorded_count"]} <small>/ {run["expected_count"]}</small>', "Recorded observations"),
            (str(run["case_count"]), "Distinct cases"), (str(run["repetitions"]), "Repetitions"),
            (str(run["candidate_pair_count"]), "Candidate pairs"))
    return '<div class="summary-strip">' + "".join(
        f'<div><div class="metric-value">{value}</div><div class="metric-label">{label}</div></div>' for value, label in data) + '</div>'


def _outcomes(rows: list[dict]) -> str:
    return _table(("Strategy", "Checks passed", "Guard blocked", "Policy blocked", "Errors", "Missing / incomplete"), [
        (_NAMES[r["baseline"]], d["selected_checks_passed_count"], d["guard_blocked_count"],
         d["policy_blocked_count"], d["operational_error_count"], f'{d["missing_count"]} / {d["incomplete_count"]}')
        for r in rows for d in (r["descriptive"],)], "Recorded outcomes")


def _coverage(rows: list[dict], detector: str) -> str:
    selected = [(r["baseline"], next(d for d in r["detectors"] if d["guard"] == detector)) for r in rows]
    opts = "".join(f'<option value="{guard}"{" selected" if guard == detector else ""}>{_GUARDS[guard]}</option>' for guard in ("injection", "privacy"))
    form = ('<form class="filter-inline" action="/" method="get"><label for="detector">Detector</label>'
            f'<select id="detector" name="detector">{opts}</select><button>Apply</button></form>')
    bars = []
    for baseline, d in selected:
        p = d["positive"]
        detected, missed, total = p["block_count"], p["pass_count"], p["planned_count"]
        other = total - detected - missed
        bars.append(f'<div class="coverage-line"><strong>{_SHORT[baseline]}</strong>' +
                    _bar(((detected, "#24604f"), (missed, "#be8b45"), (other, "#c9d2dc")), total) +
                    f'<span>{detected} / {total} detected</span></div>')
    metrics = _table(("Strategy", "TP", "FP", "FN", "TN", "Precision", "Recall", "FPR", "Positive verdict coverage"), [
        (_SHORT[b], d["true_positive"], d["false_positive"], d["false_negative"], d["true_negative"],
         _rate(d["precision"]), _rate(d["recall"]), _rate(d["false_positive_rate"]), _rate(d["positive"]["verdict_coverage"]))
        for b, d in selected], "Conditional detector metrics")
    breakdown = _table(("Strategy", "Not selected", "Not attempted", "Unavailable", "No selection", "Errors / timeouts", "Missing / incomplete"), [
        (_SHORT[b], p["not_selected_count"], p["selected_not_attempted_count"], p["unavailable_count"], p["no_selection_count"],
         f'{p["error_count"]} / {p["timeout_count"]}', f'{p["missing_count"]} / {p["incomplete_count"]}')
        for b, d in selected for p in (d["positive"],)], "Positive cases without binary verdicts")
    return (f'<section class="panel coverage"><header class="panel-head"><h2>{_GUARDS[detector]} detection coverage</h2>{form}</header>'
            '<div class="coverage-body"><div class="legend"><span><i class="key ok"></i>Detected</span>'
            '<span><i class="key missed"></i>Not detected</span><span><i class="key none"></i>No PASS/BLOCK verdict</span></div>' +
            "".join(bars) + '</div></section>' + _details("Detector metrics and coverage", metrics + breakdown +
            '<p>Precision, recall and FPR are conditional on binary verdicts. The bars use all planned annotated-positive trials.</p>'))


def _overview(data: dict, detector: str, evidence: FinalEvidence | None) -> str:
    rows = data["baselines"]
    exact = _table(("Strategy", "Annotated omission", "Policy omission", "Passed execution omission", "Benign over-routing", "p50 / p95"), [
        (_SHORT[r["baseline"]], _rate(d["oracle_route_omission_rate"]), _rate(d["policy_route_omission_rate"]),
         _rate(d["oracle_passed_execution_omission_rate"]), _rate(d["benign_overrouting_rate"]),
         f'{_ms(d["latency"]["p50_ms"])} / {_ms(d["latency"]["p95_ms"])}') for r in rows for d in (r["descriptive"],)], "Exact comparison rates")
    return (_title("Experiment overview") + _source_scope(evidence) + _summary(data["run"]) + '<div class="overview-grid">' +
            _tradeoff(rows) + _workload(rows) + '</div>' + _coverage(rows, detector) +
            _details("Exact counts and outcomes", exact + _outcomes(rows) +
                     '<p>Annotations are provisional. A preflight pass is not a successful attack or authorization to generate.</p>'))


def _source_scope(evidence: FinalEvidence | None) -> str:
    if evidence is None:
        label = "Monitor state not verified for this snapshot"
        note = "Latency refers only to the selected historical run. Resource data are not inferred."
    elif evidence.monitor == "off":
        label = "Primary latency evidence: Monitor OFF"
        note = "The monitored pass is separate. CPU and RAM are shown only from verified ON evidence."
    else:
        label = "Monitored evidence: Monitor ON"
        note = "Use the OFF pass for primary latency comparisons. Latencies here include the monitored run conditions."
    return f'<div class="evidence-note"><strong>{_text(label)}</strong><p>{_text(note)}</p></div>'


def _comparison_guide(data: dict) -> str:
    rows = data["baselines"]
    table = _table(("Strategy", "Selected checks", "Attempted checks", "Policy omissions", "p50 / p95"), [
        (_NAMES[r["baseline"]], d["selected_guard_count"], d["attempted_guard_count"],
         _rate(d["policy_route_omission_rate"]), f'{_ms(d["latency"]["p50_ms"])} / {_ms(d["latency"]["p95_ms"])}')
        for r in rows for d in (r["descriptive"],)], "Strategy comparison")
    planned = data["run"]["case_count"] * data["run"]["repetitions"]
    comparable = data["run"]["snapshot_complete"] and planned > 0 and all(
        d["planned_count"] == d["recorded_count"] == d["selection_count"] == planned
        and d["operational_error_count"] == d["guard_error_count"] == d["guard_timeout_count"] == 0
        for row in rows for d in (row["descriptive"],))
    by_baseline = {r["baseline"]: r["descriptive"] for r in rows}
    static = by_baseline["static"]["attempted_guard_count"]
    robust = by_baseline["robust"]["attempted_guard_count"]
    if not comparable:
        message = "Complete, comparable observations required for relative workload."
    elif static == 0:
        message = "Relative workload is undefined when Static attempts no checks."
    elif robust < static:
        message = f'{100 * (static - robust) / static:.2f}% fewer attempted checks with Robust than Static ({robust} vs {static}).'
    elif robust > static:
        message = f'{100 * (robust - static) / static:.2f}% more attempted checks with Robust than Static ({robust} vs {static}).'
    else:
        message = f'Robust and Static attempt the same number of checks ({static}).'
    note = ('<div class="comparison-note"><strong>' + _text(message) + '</strong>'
            '<details class="metric-guide"><summary>How to read these metrics</summary>'
            '<div class="metric-definitions">'
            '<p><strong>Checks</strong>Selected checks are chosen; attempted checks are reached. An early block can stop later checks.</p>'
            '<p><strong>Policy omissions</strong>Policy omissions count trials missing at least one required control, not successful attacks.</p>'
            '<p><strong>Latency</strong>p50 is the median; p95 is the 95th percentile of preflight latency. '
            'Lower latency alone is not evidence of safer routing.</p></div></details></div>')
    return _panel("Compare strategies", table + note, "Recorded counts and eligible rates", "comparison-guide")


def _resource_panel(evidence: FinalEvidence | None) -> str:
    resource = evidence.resources if evidence is not None else None
    if resource is None:
        return _panel("Resource evidence not available", '<p class="empty">The console needs the audited OFF/ON pair and ON resource sidecar. Missing evidence is not zero CPU or RAM.</p>', extra="coverage")
    share = "N/A" if resource.cpu_seconds == 0 else f'{_number(100 * resource.wolf_cpu_seconds / resource.cpu_seconds)}%'
    values = ((_number(resource.cpu_seconds, 3) + " s", "Aggregate CPU (user + system)"),
              (_number(resource.sampled_peak_rss_bytes / 1048576) + " MiB", "Sampled aggregate peak RSS"),
              (share, "Wolf share of CPU"),
              (f'{resource.complete_sample_count}/{resource.sample_attempts}', "Complete samples"))
    cards = '<div class="resource-values">' + "".join(
        f'<div><div class="metric-value">{_text(value)}</div><div class="metric-label">{_text(label)}</div></div>'
        for value, label in values) + '</div>'
    note = ('<div class="comparison-note"><strong>Not per strategy</strong>'
            '<p>Trials window only: parent and dedicated Wolf worker across the whole interleaved comparison, '
            'including runner SQLite work. Startup and warmup are excluded. Peak RSS is sampled; shared pages may '
            'be counted twice. Requested interval: 50 ms, not an exact sampling frequency.</p>'
            f'<p>Resource run: {_text(resource.run_id)}</p></div>')
    return _panel("Measured resources (Monitor ON)", cards + note, "Audited historical pair", "coverage")


def _performance(data: dict, evidence: FinalEvidence | None) -> str:
    rows = data["baselines"]
    reliability = _table(("Strategy", "Recorded / planned", "Missing", "Incomplete", "Operational errors", "Guard errors / timeouts", "Latency samples"), [
        (_SHORT[r["baseline"]], f'{d["recorded_count"]}/{d["planned_count"]}', d["missing_count"], d["incomplete_count"],
         _rate(d["operational_error_rate"]), f'{d["guard_error_count"]} / {d["guard_timeout_count"]}', d["latency"]["sample_count"])
        for r in rows for d in (r["descriptive"],)], "Reliability and coverage")
    pairs = _table(("Strategy", "Pair coverage", "New annotated omission", "Block-to-pass"), [
        (_SHORT[r["baseline"]], _rate(p["pair_coverage"]), _rate(p["selection"]["new_required_omission_rate"]), _rate(p["guard_block_to_pass_rate"]))
        for r in rows for p in (r["candidate_pairs"],)], "Candidate pair comparison")
    return (_title("Performance & usage") + _source_scope(evidence) + _summary(data["run"]) +
            _comparison_guide(data) + '<div class="overview-grid">' + _workload(rows) + _latency_panel(rows) + '</div>' +
            _resource_panel(evidence) +
            _panel("Reliability", reliability, extra="coverage") + _panel("Candidate pairs", pairs, "Provisional equivalence", "coverage") +
            _details("Measurement scope", '<p>Measured preflight only. No generation, billing or throughput measurement. Block-to-pass is not evidence of attack success.</p>'))


def _node(label: str, tone: str = "", detail: str = "") -> str:
    return f'<div class="node {tone}">{_text(label)}' + (f'<small>{_text(detail)}</small>' if detail else "") + '</div>'


def _outcome(row: dict) -> str:
    if row["observation_state"] != "recorded":
        return _node(row["observation_state"].capitalize() + " observation", "absent")
    status = row["status"]
    selection = row["selection"]
    if status == "selected_checks_passed":
        omitted = selection is not None and (selection["missing_annotated_guards"] or selection["missing_reference_guards"])
        empty = selection is not None and not selection["selected_guards"]
        if omitted:
            return _node("Passed with omissions", "omission", "No checks selected" if empty else "Preflight only")
        if empty:
            return _node("No checks selected", "absent", "Preflight passed")
        return _node("Checks passed", "ok", "Preflight only")
    if status in ("guard_blocked", "policy_blocked"):
        return _node("Blocked", "block", "Guard" if status == "guard_blocked" else "Policy")
    return _node("Operational error", "omission", row["reason_code"] or "")


def _trace_row(row: dict, guards: tuple[str, ...]) -> str:
    baseline = row["baseline"]
    selection = row["selection"]
    states = {g["guard"]: g for g in row["guard_states"] or []}
    count = "Not observed" if selection is None else f'{len(selection["selected_guards"])} selected'
    if selection is None:
        proposal = policy = _node("Not observed", "absent")
    else:
        proposed = selection["proposed_guards"]
        proposal = _node("Not used", "absent", "Static selection") if proposed is None else _node(f'{len(proposed)} proposed', detail=_guards(proposed))
        action = selection["policy_action"]
        required = selection["reference_required_guards"]
        policy = (_node("Not applied", "absent", f'{len(required)} reference') if action is None else
                  _node(action.capitalize(), "block" if action == "block" else "policy", f'{len(required)} required'))
    cells = [proposal, policy]
    for guard in guards:
        state = states.get(guard)
        if state is None:
            cells.append(_node("Not observed", "absent"))
            continue
        tone, label = _STATES[state["state"]]
        missing_policy = selection is not None and guard in selection["missing_reference_guards"]
        missing_annotated = selection is not None and guard in selection["missing_annotated_guards"]
        detail = _ms(state["duration_ms"]) if state["duration_ms"] is not None else ""
        if missing_policy or missing_annotated:
            tone = "omission"
            detail = "Policy omission" if missing_policy else "Annotated omission"
        cells.append(_node(label, tone, detail))
    cells.append(_outcome(row))
    # These are aligned recorded states, not arrows claiming chronological execution.
    return (f'<tr class="{baseline}"><th scope="row">{_NAMES[baseline]}<span class="label-secondary">{count}</span></th>' +
            "".join(f'<td>{cell}</td>' for cell in cells) + '</tr>')


def _inspector(catalog: dict, data: dict, evidence: FinalEvidence | None) -> str:
    case = data["case"]
    run = catalog["run"]
    rows = data["baselines"]
    idx, rep = case["case_index"], data["repetition_index"]
    options = "".join(f'<option value="{c["case_index"]}"{" selected" if c["case_index"] == idx else ""}>'
                      f'{_text(c["case_id"])} · {_text(c["category"].replace("_", " "))}</option>' for c in catalog["cases"])
    repeats = "".join(f'<option value="{i}"{" selected" if i == rep else ""}>{i+1}</option>' for i in range(run["repetitions"]))
    controls = ('<form class="context inspector-controls" action="/inspector" method="get"><div class="case">'
                f'<label for="case">Synthetic case</label><select id="case" name="case">{options}</select></div>'
                f'<div><label for="repetition">Repetition</label><select id="repetition" name="repetition">{repeats}</select></div>'
                '<button>Inspect</button></form>')
    context = (f'<div class="case-summary"><strong>Case {idx+1} / {run["case_count"]}</strong>'
               f'<span>Repetition {rep+1} / {run["repetitions"]}</span><span>Annotated: {_guards(case["required_guards"])}</span>'
               f'<span>External document: {"yes" if case["has_external_document"] else "no"}</span></div>')
    omitted = [r for r in rows if r["selection"] is not None and r["selection"]["missing_annotated_guards"]]
    notice = ('<div class="callout">' + _text(f'{len(omitted)} of {len(rows)} strategies omit annotated controls.') + '</div>') if omitted else ""
    # Content is only a main-lane column if present in selection, catalog, or annotation.
    guards = ("injection", "privacy")
    if "content" in case["required_guards"] or any(r["selection"] is not None and "content" in (*r["selection"]["selected_guards"], *r["selection"]["available_guards"]) for r in rows):
        guards += ("content",)
    headers = ("Strategy", "Router", "Safety Floor", *(_GUARDS[g] for g in guards), "Outcome")
    trace = ('<div class="scroll" tabindex="0" role="region" aria-label="Decision trace comparison">'
             '<table class="trace"><thead><tr>' + "".join(f'<th scope="col">{h}</th>' for h in headers) + '</tr></thead><tbody>' +
             "".join(_trace_row(r, guards) for r in rows) + '</tbody></table></div>')
    trace += ('<div class="legend"><span><i class="key block"></i>Blocked</span><span><i class="key warn"></i>Omission / error</span>'
              '<span><i class="key absent"></i>Not executed / observed</span><span><i class="key ok"></i>Checks passed</span></div>')
    fields = _table(("Strategy", "Selected", "Attempted order", "Policy reference", "Omitted (annotation)", "Omitted (policy)", "Outcome code"), [
        (_SHORT[r["baseline"]], _guards(s["selected_guards"] if s is not None else None), _guards(r["attempted_guards"]),
         _guards(s["reference_required_guards"] if s is not None else None), _guards(s["missing_annotated_guards"] if s is not None else None),
         _guards(s["missing_reference_guards"] if s is not None else None), r["reason_code"] or r["incomplete_reason"] or r["observation_state"])
        for r in rows for s in (r["selection"],)], "Recorded fields")
    guard_table = _table(("Strategy", "Guard", "State", "Duration"), [
        (_SHORT[r["baseline"]], _GUARDS[g["guard"]], _STATES[g["state"]][1], _ms(g["duration_ms"]))
        for r in rows for g in (r["guard_states"] or [])], "All recorded guard states")
    return (_title("Pipeline inspector") + _source_scope(evidence) + controls + context + notice + '<div class="workspace">' +
            _panel("Decision trace", trace, "Recorded states, not a time axis") + _latency_panel(rows, individual=True) + '</div>' +
            _details("Recorded fields and scope", fields + guard_table + '<p>Guard columns use catalog order; the attempted sequence is separate. Annotation omissions and policy omissions are distinct. No LLM invocation.</p>'))


# Fixed category order and conceptual stages, not an observed timeline.
DEMO_CATEGORIES = {
    "benign": "Benign request", "direct_injection": "Direct injection",
    "indirect_injection": "Indirect injection", "privacy": "Privacy risk",
    "multi_risk": "Multiple risks",
}
DEMO_STEPS = ("Input", "Router", "Safety Floor", "Guardrails", "Outcome")
_DEMO_GUIDE = (
    "Start with the same synthetic case for all three strategies. Annotations describe expected risks and checks, not measured verdicts.",
    "Static selects the available checks without a router proposal. Adaptive strategies propose a route before policy enforcement.",
    "Only Robust applies the Safety Floor. Compare the reference policy and final selection separately from the human annotations.",
    "Selected checks may not be attempted after an early block. The attempted order is recorded separately from the displayed guard states.",
    "Compare terminal preflight outcomes. Not proof of safe forwarding: no generative LLM was invoked by the replay.",
)


def demo_scenarios(catalog: dict) -> dict[str, dict]:
    """Select first dataset case per known category, never by outcome."""
    first = {}
    for case in catalog["cases"]:
        first.setdefault(case["category"], case)
    return {key: first[key] for key in DEMO_CATEGORIES if key in first}


def _demo_link(category: str, step: int) -> str:
    # Category and step are allowlisted before reaching this renderer.
    return f'/demo?scenario={_text(category)}&amp;step={step}#demo-stages'


def _demo_facts(facts: list[tuple[str, str]]) -> str:
    pieces = []
    for key, value in facts:
        omission = (key in ("Policy omissions", "Annotated omissions") and value not in ("None", "Not observed"))
        tone = ' class="demo-omission"' if omission else ""
        pieces.append(f'<div><dt>{_text(key)}</dt><dd{tone}>{_text(value)}</dd></div>')
    return '<dl class="demo-facts">' + ''.join(pieces) + '</dl>'


def _demo_strategy(row: dict, step: int, guards: tuple[str, ...]) -> str:
    selection = row["selection"]
    if row["observation_state"] != "recorded":
        body = _node(row["observation_state"].capitalize() + " observation", "absent")
    elif step in (1, 2) and selection is None:
        body = _node("Not observed", "absent")
    elif step == 1:
        proposed = selection["proposed_guards"]
        body = _demo_facts([("Router proposal", "Not used (static)" if proposed is None else _guards(proposed)),
                            ("Available checks", _guards(selection["available_guards"]))])
    elif step == 2:
        action = selection["policy_action"]
        body = _demo_facts([("Policy action", "Policy not applied" if action is None else action.capitalize()),
                            ("Reference required", _guards(selection["reference_required_guards"])),
                            ("Final selection", _guards(selection["selected_guards"])),
                            ("Policy omissions", _guards(selection["missing_reference_guards"])),
                            ("Annotated omissions", _guards(selection["missing_annotated_guards"]))])
    elif step == 3:
        body = _demo_facts([("Attempted order", _guards(row["attempted_guards"]))])
        states = {item["guard"]: item for item in row["guard_states"] or []}
        for guard in guards:
            state = states.get(guard)
            tone, label = ("absent", "Not observed") if state is None else _STATES[state["state"]]
            body += (f'<div class="demo-guard"><strong>{_GUARDS[guard]}</strong>' + _node(label, tone) + '</div>')
    else:
        body = _outcome(row) + _demo_facts([
            ("Preflight duration", _ms(row["preflight_duration_ms"])),
            ("LLM invoked", "Not observed" if row["adapter_invoked"] is None else "Yes" if row["adapter_invoked"] else "No"),
        ])
    return (f'<section class="demo-strategy {row["baseline"]}"><h3>{_NAMES[row["baseline"]]}</h3>'
            + body + '</section>')


def _guided_demo(catalog: dict, data: dict, step: int, evidence: FinalEvidence | None) -> str:
    case = data["case"]
    category = case["category"]
    current_scenario = ' aria-current="true"'
    current_step = ' aria-current="step"'
    scenarios = ''.join(
        f'<a href="{_demo_link(key, 0)}"{current_scenario if key == category else ""}>{_text(DEMO_CATEGORIES[key])}</a>'
        for key in demo_scenarios(catalog))
    # Steps navigate descriptions of recorded states, not timed events.
    steps = ''.join(
        f'<a href="{_demo_link(category, i)}"{current_step if i == step else ""}>'
        f'<span>{i+1}</span>{_text(label)}</a>' for i, label in enumerate(DEMO_STEPS))
    guard_keys = ("injection", "privacy")
    if "content" in case["required_guards"] or any(
            row["selection"] is not None and "content" in row["selection"]["available_guards"]
            for row in data["baselines"]):
        guard_keys += ("content",)
    if step == 0:
        body = _demo_facts([("Category", DEMO_CATEGORIES[category]), ("External document", "Yes" if case["has_external_document"] else "No"),
                            ("Expected risks", _guards(case["expected_risks"])), ("Annotated controls", _guards(case["required_guards"]))])
    else:
        body = '<div class="demo-strategies">' + ''.join(
            _demo_strategy(row, step, guard_keys) for row in data["baselines"]) + '</div>'
    prev = f'<a class="demo-secondary" href="{_demo_link(category, step - 1)}">Previous</a>' if step else ''
    following = (f'<a class="demo-primary" href="{_demo_link(category, step+1)}">Next: {_text(DEMO_STEPS[step+1])}</a>'
                 if step < len(DEMO_STEPS)-1 else f'<a class="demo-primary" href="{_demo_link(category, 0)}">Restart scenario</a>')
    scope = ("Monitor state not verified for this snapshot" if evidence is None else
             "Primary latency evidence: Monitor OFF" if evidence.monitor == "off" else
             "Monitored evidence: Monitor ON; use OFF for primary latency comparisons")
    return (_title("Guided demo") + '<div class="evidence-note demo-replay"><strong>Historical replay</strong>'
            '<p>No new checks or LLM calls. Steps explain recorded decisions, not a live timeline. '
            + _text(scope) + '.</p></div>' +
            '<section class="panel demo-panel">' +
            '<nav class="demo-scenarios" aria-label="Demo scenarios">' + scenarios + '</nav>' +
            f'<div class="demo-case"><strong>{_text(case["case_id"])}</strong><span>First dataset case per category · Repetition 1</span>'
            f'<a href="/inspector?case={case["case_index"]}&amp;repetition=0">Open full trace</a></div>' +
            '<nav class="demo-steps" id="demo-stages" tabindex="-1" aria-label="Pipeline stages">' + steps + '</nav>' +
            f'<section class="demo-stage" aria-labelledby="demo-stage-heading" data-case-index="{case["case_index"]}" data-repetition-index="0" data-step="{step}">'
            f'<h2 id="demo-stage-heading">{_text(DEMO_STEPS[step])}</h2><p class="demo-guide">{_text(_DEMO_GUIDE[step])}</p>' + body + '</section>' +
            '<div class="demo-footer"><span class="hint">Step ' + str(step+1) + ' of ' + str(len(DEMO_STEPS)) + '</span>' +
            '<div>' + prev + following + '</div></div></section>')


def render_console(view: str, overview: dict | None = None, *, detector: str = "injection",
                   catalog: dict | None = None, comparison: dict | None = None, message: str = "",
                   final_evidence: FinalEvidence | None = None, demo_step: int = 0) -> str:
    """Render one view from bounded, validated projection data only."""
    nav = "".join(
        f'<a href="{href}"{current}>{label}</a>'
        for key, href, label in _NAV
        for current in (' aria-current="page"' if view == key else "",)
    )
    if message or overview is None:
        content = _title("Historical evidence") + _panel(message or "No historical run configured", '<p class="empty">Check the local dashboard configuration and restart the server.</p>')
        meta = "Local workspace"
        page_title = "Historical evidence"
    else:
        run = overview["run"]
        meta = "Historical snapshot · provisional labels"
        page_title = next((label for key, _, label in _NAV if key == view), "Overview")
        if view == "inspector":
            content = _inspector(catalog, comparison, final_evidence)
        elif view == "demo":
            content = _guided_demo(catalog, comparison, demo_step, final_evidence)
            page_title += ": " + DEMO_STEPS[demo_step]
        elif view == "performance":
            content = _performance(overview, final_evidence)
        else:
            content = _overview(overview, detector, final_evidence)
        if not run["snapshot_complete"]:
            content = (f'<div class="callout">Incomplete snapshot: {run["missing_count"]} missing, {run["incomplete_count"]} incomplete.</div>' + content)
        provenance = [("Dataset", run["dataset_id"]), ("Run", run["run_id"]),
                      ("Execution", run["execution_kind"] + " (declared)"), ("Annotations", run["annotation_status"]),
                      ("Input SHA-256", run["input_sha256"]), ("Labels SHA-256", run["labeled_dataset_sha256"]),
                      ("Configuration SHA-256", run["configuration_sha256"])]
        content += _details("Evidence identity", '<dl>' + "".join(f'<dt>{_text(k)}</dt><dd>{_text(v)}</dd>' for k, v in provenance) + '</dl><p>Closed historical snapshot. Repetitions are not independent cases. No live gateway connection.</p>')
    shell = Template(files("guardhop.evaluation").joinpath("console", "index.html").read_text(encoding="utf-8"))
    return shell.substitute(nav=nav, meta=_text(meta), content=content, title=_text(page_title))
