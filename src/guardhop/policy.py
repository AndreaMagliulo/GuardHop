"""Independent route-policy enforcement for the simulation.

A selected guard is only a planned step: no guard implementation runs here.
"""

from guardhop.models import GuardName, SimulationRequest, SimulationResult
from guardhop.router import ALL_GUARDS, propose_guards


def simulate_route(request: SimulationRequest) -> SimulationResult:
    proposed = propose_guards(request.prompt)

    # Presence of an external-document field is assigned by this gateway
    # integration; untrusted document text cannot redefine the policy.
    required: set[GuardName] = {"injection"} if request.external_document is not None else set()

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
        selected = proposed | required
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
