"""GuardHop API.

Only /simulate and /health exist at this stage. No LLM invocation is implemented.
"""

from fastapi import FastAPI

from guardhop.models import SimulationRequest, SimulationResult
from guardhop.policy import simulate_route

app = FastAPI(
    title="GuardHop",
    version="0.1.0",
    description="Academic routing simulation; not a production security gateway.",
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": "simulation"}


@app.post("/simulate", response_model=SimulationResult)
def simulate(request: SimulationRequest) -> SimulationResult:
    return simulate_route(request)
