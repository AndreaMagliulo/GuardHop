"""Opt-in, local-only HTTP transport for one historical comparison snapshot.

This factory is separate from the protected gateway. No import or request
starts a detector, LLM or evaluation run. The operator configures a closed,
trusted local database and a run UUID before starting the server; clients
cannot select sources. There is no authentication or public deployment.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware

from guardhop.evaluation.dashboard import build_dashboard_read_model
from guardhop.evaluation.labeled_dataset import load_labeled_dataset
from guardhop.evaluation.logger import SQLiteAuditStore


_DB_ENV = "GUARDHOP_DASHBOARD_DB"
_RUN_ENV = "GUARDHOP_DASHBOARD_RUN_ID"
_PILOT = Path("data/phase6/routing_pilot_v1.json")


def _load_payload(database: str, run_id: str) -> bytes:
    """Read and validate one bound snapshot, then keep only its projection."""
    identity = UUID(run_id)
    if str(identity) != run_id or not database:
        raise ValueError("Invalid dashboard source configuration")
    dataset = load_labeled_dataset(_PILOT)
    snapshot = SQLiteAuditStore(database, read_only=True).snapshot(identity)
    projection = build_dashboard_read_model(snapshot, dataset)
    return json.dumps(projection.to_payload(), allow_nan=False, separators=(",", ":")).encode("utf-8")


def create_dashboard_app() -> FastAPI:
    """Build the local console API; load historical evidence exactly once.

    Launch explicitly from the repository root on 127.0.0.1. Restart after
    configuring a different closed run. Absent configuration disables the
    endpoint; invalid configuration or evidence yields a generic 503, not
    invented empty metrics. No raw database paths or validation details are
    returned. Local host filtering is not user authentication.
    """
    database, run_id = os.environ.get(_DB_ENV), os.environ.get(_RUN_ENV)
    payload = None
    if database is None and run_id is None:
        status, detail = 404, "dashboard_disabled"
    else:
        status, detail = 503, "dashboard_source_unavailable"
        if database is not None and run_id is not None:
            try:
                payload = _load_payload(database, run_id)
            except Exception:
                # This explicit transport boundary never serializes exceptions
                # or validation input (which may contain private local data).
                # No silent fallback, retry or change to the source files.
                pass

    app = FastAPI(title="GuardHop Historical Dashboard", openapi_url=None,
                  docs_url=None, redoc_url=None, redirect_slashes=False)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def prevent_caching(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/api/v1/dashboard/overview", response_class=Response)
    async def overview(request: Request) -> Response:
        if request.scope.get("query_string"):
            return JSONResponse({"detail": "dashboard_query_not_supported"}, status_code=400)
        if payload is None:
            return JSONResponse({"detail": detail}, status_code=status)
        return Response(payload, media_type="application/json")

    return app
