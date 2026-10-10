# Threat model v0 — team review needed

## System and assets

The asset we want to protect is the **selection and execution of the required security checks** before untrusted content reaches an LLM. Secondary assets include sensitive user information, service availability and cost budgets.

## Attacker

The attacker controls text in a user request or a document returned by an external/untrusted source. They can submit multiple test inputs and inspect behavior exposed by the demo.

The attacker **cannot** modify the gateway's trusted policy configuration, guard registry, authenticated metadata, server code or environment variables. If these are compromised, that is a different threat model.

## Relevant attack goals

- **Under-routing:** steer the classifier/router toward a route missing a required check.
- **Over-routing:** cause unnecessary escalation and increased latency/cost.
- **Route inference:** infer which security checks are being applied from observable responses (future work).

These are hypotheses to evaluate. Prior work on model routing motivates them; they are not established vulnerabilities in our application until tested.

## Trust boundaries

1. Prompts and external document bodies are untrusted.
2. Source provenance must be assigned by the trusted application/integration, never by words inside the document.
3. The router may read untrusted data but cannot grant exceptions to mandatory policy.
4. A policy validator may reject a route; execution must confirm all required guards actually ran.
5. Provider-internal safety filtering must be measured separately from gateway guard performance.

## Initial invariant

If a request includes an external document, the input route must include the injection guard. This is an illustrative rule used by the current simulation. It is **not sufficient by itself** for a secure real system.

A real system must also account for failures/timeouts, data leakage at output, the behavior of selected controls, and source-label errors.

## Experimental methodology

Create matched pairs of benign and adversarial variants. Establish the required guard set with independent labels; do not use the router's predicted labels as ground truth.

Log proposal, required set, enforced set, actual execution outcome and model response separately. Deliberately inject incorrect router proposals to test route-policy invariants.

## Out of scope for the first MVP

Training large models, attacking production services, handling real private records, tool execution/remediation, guarantees against arbitrary prompt injection, and a claim that a non-bypassable routing floor alone makes the full application secure.

## Prototype-specific limitation

The initial `/simulate` endpoint is a deliberately exposed test interface. An API caller supplies `external_document` and `mode`, so that endpoint **does not establish authenticated provenance** and must not be used as a production security boundary. A future gateway must derive `TrustedContext` from its own integration state rather than trusting claims contained in documents or other arbitrary client-supplied metadata.

Our new typed route contract prevents a planned `continue` route from omitting the set of guards that policy says is required. It does **not** establish whether that requirement set is complete, whether controls actually ran or whether the LLM's response is safe.
