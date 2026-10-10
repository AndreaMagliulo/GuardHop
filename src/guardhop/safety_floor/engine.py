"""Policy-controlled selection in the /simulate baseline comparison.

No guards are executed here. Source metadata is not authenticated by /simulate;
the field-presence rule is only a demonstration of policy mechanics.
"""

import json
from importlib.resources import files

from guardhop.core.models import GuardName, SimulationRequest, SimulationResult
from guardhop.router.security_router import ALL_GUARDS, propose_guards
from guardhop.safety_floor.route_validator import enforce_required_guards


def _required_for_simulation(has_external_document: bool) -> set[GuardName]:
    if not has_external_document:
        return set()

    policy = json.loads(
        files("guardhop.safety_floor").joinpath("rules.json").read_text(encoding="utf-8")
    )
    configured = policy["external_document"]["required_guards"]
    unknown = set(configured) - set(ALL_GUARDS)
    if unknown:
        raise ValueError(f"Unknown mandatory guards in policy: {sorted(unknown)}")
    return set(configured)


def simulate_route(request: SimulationRequest) -> SimulationResult:
    proposed = propose_guards(request.prompt)
    required = _required_for_simulation(request.external_document is not None)

    explanation: list[str] = [
        "Planning simulation only; no security guard or LLM has run."
    ]
    if request.mode == "static":
        selected = set(ALL_GUARDS)
        explanation.append("Static baseline selects every available guard.")
    elif request.mode == "naive":
        selected = set(proposed)
        explanation.append("Naive baseline trusts the router's proposal.")
    else:
        selected = enforce_required_guards(proposed, required)
        explanation.append("Robust baseline adds policy-required guards.")
        if selected != proposed:
            explanation.append("An external document requires the injection guard.")

    return SimulationResult(
        mode=request.mode,
        proposed_guards=sorted(proposed),
        required_guards=sorted(required),
        selected_guards=sorted(selected),
        policy_adjusted=(request.mode == "robust" and selected != proposed),
        explanation=explanation,
    )
