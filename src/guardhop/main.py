"""FastAPI entrypoint: simulation by default, opt-in guarded generation."""

import os
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from guardhop.core.models import (
    ChatRequest,
    ChatResponse,
    ProtectedChatResponse,
    SimulationRequest,
    SimulationResult,
)
from guardhop.core.trusted_boundary import prepare_guarded_input
from guardhop.core.pipeline import run_guarded_request, run_simulation
from guardhop.runtime import SecurityRuntime, ManagedSecurityRuntime, open_managed_runtime


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Initialize only on explicit server opt-in; close the worker on shutdown."""
    application.state.security_runtime = None
    provider = os.environ.get("GUARDHOP_PROVIDER", "mock")
    if provider == "mock":
        yield
        return
    key = os.environ.get("GEMINI_API_KEY") if provider == "gemini" else None
    # Keep the worker alive for the application lifespan.
    with open_managed_runtime(provider, gemini_api_key=key) as runtime:
        application.state.security_runtime = runtime
        try:
            yield
        finally:
            application.state.security_runtime = None


def get_security_runtime(request: Request) -> SecurityRuntime:
    runtime = getattr(request.app.state, "security_runtime", None)
    if runtime is None:
        raise HTTPException(status_code=503, detail="security_runtime_not_configured")
    if isinstance(runtime, ManagedSecurityRuntime) and not runtime.is_ready:
        raise HTTPException(status_code=503, detail="security_runtime_unavailable")
    return runtime


app = FastAPI(
    title="GuardHop",
    version="0.1.0",
    description="Simulation and mock chat by default; explicitly configured guarded generation.",
    lifespan=lifespan,
)


@app.exception_handler(RequestValidationError)
async def sanitized_request_validation(request: Request, exc: RequestValidationError):
    # Keep request content out of validation errors on protected endpoints.
    if request.url.path in {"/v1/chat", "/v1/security/preflight"}:
        return JSONResponse(
            status_code=422, content={"detail": "invalid_request"},
            headers={"Cache-Control": "no-store"},
        )
    return await request_validation_exception_handler(request, exc)


@app.get("/health")
def health(request: Request) -> dict[str, str]:
    runtime = getattr(request.app.state, "security_runtime", None)
    if isinstance(runtime, ManagedSecurityRuntime):
        if not runtime.is_ready:
            raise HTTPException(status_code=503, detail="security_runtime_unavailable")
        # Readiness covers the worker only. This endpoint never calls the model.
        return {"status": "ok", "mode": "protected", "provider": runtime.provider}
    if runtime is not None or os.environ.get("GUARDHOP_PROVIDER", "mock") != "mock":
        raise HTTPException(status_code=503, detail="security_runtime_unavailable")
    return {"status": "ok", "mode": "simulation"}


@app.post("/simulate", response_model=SimulationResult)
def simulate(request: SimulationRequest) -> SimulationResult:
    return run_simulation(request)



_CHAT_FAILURES = {
    "guard_block": (403, "security_chat_blocked"),
    "policy_block": (403, "security_chat_blocked"),
    "missing_guard": (403, "security_chat_blocked"),
    "llm_provider_refusal": (403, "llm_provider_refusal"),
    "llm_input_too_large": (413, "llm_input_too_large"),
    "llm_error": (503, "llm_unavailable"),
    "llm_invalid_response": (503, "llm_unavailable"),
    "output_check_blocked": (403, "output_check_blocked"),
}


def _chat_failure(status: int = 503, detail: str = "security_chat_unavailable") -> HTTPException:
    return HTTPException(status_code=status, detail=detail, headers={"Cache-Control": "no-store"})


@app.post("/v1/chat", response_model=ChatResponse | ProtectedChatResponse)
async def chat(payload: ChatRequest, request: Request, response: Response) -> ChatResponse | ProtectedChatResponse:
    """Release only a candidate approved by the complete server-owned pipeline."""
    response.headers["Cache-Control"] = "no-store"
    runtime = getattr(request.app.state, "security_runtime", None)
    if runtime is None and os.environ.get("GUARDHOP_PROVIDER", "mock") == "mock":
        return ChatResponse(request_id=uuid4())
    if not isinstance(runtime, ManagedSecurityRuntime) or not runtime.is_ready:
        raise _chat_failure(503, "security_runtime_unavailable")

    try:
        content, context = prepare_guarded_input(payload)
        outcome = await run_guarded_request(
            content=content, context=context, router=runtime.router,
            executor=runtime.executor, llm=runtime.llm,
            output_checker=runtime.output_checker,
        )
    except Exception:
        raise _chat_failure() from None

    if outcome.status != "completed":
        status, detail = _CHAT_FAILURES.get(outcome.reason, (503, "security_chat_unavailable"))
        raise _chat_failure(status, detail)
    if (
        outcome.reason != "output_check_passed" or outcome.llm_called is not True
        or not isinstance(outcome.model_output, str) or not outcome.model_output.strip()
    ):
        raise _chat_failure()
    try:
        # Reject invalid Unicode before sending the response.
        outcome.model_output.encode("utf-8")
        return ProtectedChatResponse(
            request_id=uuid4(), message=outcome.model_output,
            provider=runtime.provider, guards_executed=bool(outcome.guard_results),
        )
    except (ValueError, TypeError):
        raise _chat_failure() from None


@app.post("/v1/security/preflight")
async def security_preflight(
    payload: ChatRequest,
    runtime: SecurityRuntime = Depends(get_security_runtime),
) -> dict[str, str]:
    """Execute input security checks; never invoke an LLM."""
    content, context = prepare_guarded_input(payload)

    outcome = await run_guarded_request(
        content=content,
        context=context,
        router=runtime.router,
        executor=runtime.executor,
        llm=None,
    )

    if outcome.status != "ready_for_model":
        if outcome.reason in {
            "guard_error",
            "guard_timeout",
            "router_error",
            "policy_configuration_error",
            "policy_decision_error",
        }:
            raise HTTPException(
                status_code=503,
                detail="security_preflight_unavailable",
            )

        raise HTTPException(
            status_code=403,
            detail="security_preflight_blocked",
        )

    return {"status": "ready_for_model"}
