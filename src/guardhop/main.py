"""FastAPI entrypoint: routing simulation and a clearly labeled mock chat API."""

from dataclasses import dataclass
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException

from guardhop.core.models import (
    ChatRequest,
    ChatResponse,
    SecurityRouter,
    SimulationRequest,
    SimulationResult,
)
from guardhop.core.trusted_boundary import prepare_guarded_input
from guardhop.guards.executor import GuardExecutor
from guardhop.core.pipeline import run_guarded_request, run_simulation

@dataclass(frozen=True)
class SecurityRuntime:
    router: SecurityRouter
    executor: GuardExecutor


def get_security_runtime() -> SecurityRuntime:
    """No security runtime is enabled by default."""
    raise HTTPException(
        status_code=503,
        detail="security_runtime_not_configured",
    )


app = FastAPI(
    title="GuardHop",
    version="0.1.0",
    description="Routing simulation and mock chat endpoint; no real guardrails or LLM calls.",
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": "simulation"}


@app.post("/simulate", response_model=SimulationResult)
def simulate(request: SimulationRequest) -> SimulationResult:
    return run_simulation(request)



@app.post("/v1/chat", response_model=ChatResponse)
def chat(payload: ChatRequest) -> ChatResponse:
    """Validate user input and return a clearly marked placeholder response.

    The payload is not inspected or forwarded to a model. Source-provenance
    metadata must be assigned by a trusted integration in a later milestone.
    """
    return ChatResponse(request_id=uuid4())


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
