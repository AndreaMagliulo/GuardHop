"""Policy-controlled route selection for the /simulate baseline comparison.

The simulation does not run security controls or call an LLM. External-document
presence is caller-controlled in /simulate; production provenance will require
a trusted integration before these rules can be treated as enforceable.
"""

from guardhop.core.models import GuardInput, GuardName, SimulationRequest, SimulationResult
from guardhop.router.security_router import ALL_GUARDS, propose_for_input
from guardhop.safety_floor.config import load_policies
from guardhop.safety_floor.route_validator import enforce_required_guards


def _required_for_simulation(has_external_document: bool) -> set[GuardName]:
    # Validate even if this request has no external document: a broken policy
    # must never be treated as an empty set of mandatory requirements.
    policy = load_policies()
    if not has_external_document:
        return set()
    return set(policy.external_document.required_guards)


def simulate_route(request: SimulationRequest) -> SimulationResult:
    proposed = set(propose_for_input(GuardInput(
        prompt=request.prompt, external_document=request.external_document
    )).guards)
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
