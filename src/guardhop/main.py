"""FastAPI entrypoint: routing simulation and a clearly labeled mock chat API."""

from uuid import uuid4

from fastapi import FastAPI

from guardhop.core.models import ChatRequest, ChatResponse, SimulationRequest, SimulationResult
from guardhop.core.pipeline import run_simulation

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
