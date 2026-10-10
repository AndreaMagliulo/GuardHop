"""FastAPI entrypoint. This version exposes only a routing simulation."""

from fastapi import FastAPI

from guardhop.core.models import SimulationRequest, SimulationResult
from guardhop.core.pipeline import run_simulation

app = FastAPI(
    title="GuardHop",
    version="0.1.0",
    description="Routing simulation for an academic project, not a security gateway.",
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": "simulation"}


@app.post("/simulate", response_model=SimulationResult)
def simulate(request: SimulationRequest) -> SimulationResult:
    return run_simulation(request)
