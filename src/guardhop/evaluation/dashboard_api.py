"""Opt-in, local-only HTTP transport for one historical comparison snapshot.

This factory is separate from the protected gateway. No import or request
starts a detector, LLM or evaluation run. The operator configures a closed,
trusted local database and a run UUID before starting the server; clients
cannot select sources. There is no authentication or public deployment.
"""

from __future__ import annotations

import json
import os
import re
from importlib.resources import files
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware

from guardhop.evaluation.dashboard import build_dashboard_read_model
from guardhop.evaluation.console_view import DEMO_CATEGORIES, DEMO_STEPS, demo_scenarios, render_console
from guardhop.evaluation.final_evidence import load_final_evidence
from guardhop.evaluation.inspector import PipelineInspector, build_pipeline_inspector
from guardhop.evaluation.labeled_dataset import load_labeled_dataset
from guardhop.evaluation.logger import SQLiteAuditStore


_DB_ENV = "GUARDHOP_DASHBOARD_DB"
_RUN_ENV = "GUARDHOP_DASHBOARD_RUN_ID"
_DATASET_FILES = {
    "guardhop-routing-pilot-v1": Path("data/phase6/routing_pilot_v1.json"),
    "guardhop-reviewed-extension-v1": Path("data/phase6/routing_reviewed_extension_v1.json"),
}


def _load_payloads(database: str, run_id: str) -> tuple[bytes, PipelineInspector]:
    """Read and validate one bound snapshot, then keep only its projection."""
    identity = UUID(run_id)
    if str(identity) != run_id or not database:
        raise ValueError("Invalid dashboard source configuration")
    snapshot = SQLiteAuditStore(database, read_only=True).snapshot(identity)
    binding = snapshot.manifest.dataset_binding
    if binding is None or binding.dataset_id not in _DATASET_FILES:
        raise ValueError("Unsupported dashboard dataset binding")
    # The validated run selects a fixed repository file, never a caller path.
    # Both projections independently verify the complete manifest binding.
    dataset = load_labeled_dataset(_DATASET_FILES[binding.dataset_id])
    projection = build_dashboard_read_model(snapshot, dataset)
    overview = json.dumps(projection.to_payload(), allow_nan=False, separators=(",", ":")).encode("utf-8")
    return overview, build_pipeline_inspector(snapshot, dataset)


def create_dashboard_app() -> FastAPI:
    """Build the local console API; load historical evidence exactly once.

    Launch explicitly from the repository root on 127.0.0.1. Restart after
    configuring a different closed run. Absent configuration disables the
    endpoint; invalid configuration or evidence yields a generic 503, not
    invented empty metrics. No raw database paths or validation details are
    returned. Local host filtering is not user authentication.
    """
    database, run_id = os.environ.get(_DB_ENV), os.environ.get(_RUN_ENV)
    payloads = None
    final_evidence = None
    if database is None and run_id is None:
        status, detail = 404, "dashboard_disabled"
    else:
        status, detail = 503, "dashboard_source_unavailable"
        if database is not None and run_id is not None:
            try:
                payloads = _load_payloads(database, run_id)
            except Exception:
                # This explicit transport boundary never serializes exceptions
                # or validation input (which may contain private local data).
                # No silent fallback, retry or change to the source files.
                pass
            if payloads is not None:
                final_evidence = load_final_evidence(database, json.loads(payloads[0])["run"])

    app = FastAPI(title="GuardHop Historical Dashboard", openapi_url=None,
                  docs_url=None, redoc_url=None, redirect_slashes=False)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def prevent_caching(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def source_error(request: Request) -> Response | None:
        if request.scope.get("query_string"):
            return JSONResponse({"detail": "dashboard_query_not_supported"}, status_code=400)
        if payloads is None:
            return JSONResponse({"detail": detail}, status_code=status)
        return None

    @app.get("/api/v1/dashboard/overview", response_class=Response)
    async def overview(request: Request) -> Response:
        error = source_error(request)
        if error is not None:
            return error
        return Response(payloads[0], media_type="application/json")

    @app.get("/api/v1/dashboard/cases", response_class=Response)
    async def cases(request: Request) -> Response:
        error = source_error(request)
        if error is not None:
            return error
        return Response(payloads[1].catalog_payload, media_type="application/json")

    @app.get("/api/v1/dashboard/cases/{case_index}/repetitions/{repetition_index}", response_class=Response)
    async def comparison(request: Request, case_index: str, repetition_index: str) -> Response:
        error = source_error(request)
        if error is not None:
            return error
        # Canonical ASCII indices only, bounded before conversion. Do not let
        # request validation echo a caller's arbitrary text in error JSON.
        if not all(re.fullmatch(r"0|[1-9][0-9]{0,4}", value)
                   for value in (case_index, repetition_index)):
            return JSONResponse({"detail": "dashboard_index_invalid"}, status_code=400)
        payload = payloads[1].comparison_payload(int(case_index), int(repetition_index))
        if payload is None:
            return JSONResponse({"detail": "dashboard_slot_not_found"}, status_code=404)
        return Response(payload, media_type="application/json")

    # Only HTML views and one fixed stylesheet; no script or generic file mount.
    def console_response(body: str | bytes, media_type: str = "text/html", code: int = 200) -> Response:
        return Response(body, media_type=media_type, status_code=code, headers={
            "Content-Security-Policy": (
                "default-src 'none'; script-src 'none'; style-src 'self'; "
                "connect-src 'none'; img-src 'self'; base-uri 'none'; "
                "form-action 'self'; frame-ancestors 'none'"
            ),
            "Referrer-Policy": "no-referrer",
            "Cross-Origin-Resource-Policy": "same-origin",
        })

    def console_view(request: Request, view: str) -> Response:
        # GET parameters affect only presentation. Do not echo arbitrary text,
        # allow duplicate values, or accept any source/strategy selector.
        allowed = {"overview": {"detector"}, "performance": set(),
                   "inspector": {"case", "repetition"}, "demo": {"scenario", "step"}}[view]
        if len(request.scope.get("query_string", b"")) > 256:
            return console_response(render_console(view, message="Invalid view selection"), code=400)
        params = request.query_params
        keys = set(params.keys())
        tracking = params.getlist("utm_source")
        if (keys - allowed - {"utm_source"} or
                any(len(params.getlist(key)) != 1 for key in keys) or
                (tracking and tracking != ["chatgpt.com"])):
            return console_response(render_console(view, message="Invalid view selection"), code=400)
        detector = params.get("detector", "injection")
        indices = (params.get("case", "0"), params.get("repetition", "0"))
        if detector not in ("injection", "privacy") or not all(
                re.fullmatch(r"0|[1-9][0-9]{0,4}", i) for i in indices):
            return console_response(render_console(view, message="Invalid view selection"), code=400)
        scenario = params.get("scenario")
        step = params.get("step", "0")
        if view == "demo" and ((scenario is not None and scenario not in DEMO_CATEGORIES)
                               or step not in tuple(str(i) for i in range(len(DEMO_STEPS)))):
            return console_response(render_console(view, message="Invalid view selection"), code=400)
        if payloads is None:
            message = "No historical run configured" if status == 404 else "Historical evidence unavailable"
            return console_response(render_console(view, message=message))
        try:
            data = json.loads(payloads[0])
            if view == "demo":
                catalog = json.loads(payloads[1].catalog_payload)
                scenarios = demo_scenarios(catalog)
                chosen = scenario if scenario is not None else next(iter(scenarios), None)
                if chosen not in scenarios:
                    return console_response(render_console(view, message="Scenario not in this experiment"), code=404)
                comparison = payloads[1].comparison_payload(scenarios[chosen]["case_index"], 0)
                if comparison is None:
                    return console_response(render_console(view, message="Observation outside the experiment"), code=404)
                return console_response(render_console(view, data, catalog=catalog,
                                                       comparison=json.loads(comparison), final_evidence=final_evidence,
                                                       demo_step=int(step)))
            if view == "inspector":
                comparison = payloads[1].comparison_payload(*(int(i) for i in indices))
                if comparison is None:
                    return console_response(render_console(view, message="Observation outside the experiment"), code=404)
                return console_response(render_console(view, data, catalog=json.loads(payloads[1].catalog_payload),
                                                       comparison=json.loads(comparison), final_evidence=final_evidence))
            return console_response(render_console(view, data, detector=detector, final_evidence=final_evidence))
        except Exception:
            # Presentation failure must not display partially rendered or raw data.
            return console_response(render_console(view, message="Historical evidence unavailable"), code=503)

    @app.get("/", response_class=Response)
    async def console(request: Request) -> Response:
        return console_view(request, "overview")

    @app.get("/performance", response_class=Response)
    async def console_performance(request: Request) -> Response:
        return console_view(request, "performance")

    @app.get("/inspector", response_class=Response)
    async def console_inspector(request: Request) -> Response:
        return console_view(request, "inspector")

    @app.get("/demo", response_class=Response)
    async def console_demo(request: Request) -> Response:
        return console_view(request, "demo")

    @app.get("/console/styles.css", response_class=Response)
    async def console_styles() -> Response:
        return console_response(files("guardhop.evaluation").joinpath("console", "styles.css").read_bytes(), "text/css")

    return app
