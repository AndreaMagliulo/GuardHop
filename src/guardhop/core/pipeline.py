"""Route-planning simulation, not actual request or guard execution."""

from guardhop.core.models import SimulationRequest, SimulationResult
from guardhop.safety_floor.engine import simulate_route


def run_simulation(request: SimulationRequest) -> SimulationResult:
    return simulate_route(request)
