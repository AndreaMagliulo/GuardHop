# ADR-0002: The router proposes; the policy engine decides

**Status:** Proposed — awaiting group review  
**Date:** 2026-10-10  
**Related issue:** #1

## Context

GuardHop studies a risk-adaptive pipeline in which the routing decision itself may be manipulated. A router that reads untrusted text can make mistakes. If its suggestion alone determines which checks execute, an input may obtain a less protected path.

## Decision

Treat the router's output as an untrusted `RouteProposal`. Keep mandatory-control policy in an independent component that receives trusted integration context and issues a `RouteDecision`. A request cannot continue with a planned route that omits mandatory checks.

At runtime, actual guard execution must be verified separately. Any failed or missing mandatory guard must cause a block or an explicitly reviewed safe fallback. A successful route *plan* is not equivalent to passed security checks.

## Alternatives

- **Give the router final authority:** simpler but exposes mandatory checks to misclassification or manipulation.
- **Always run all guards:** predictable selection but higher overhead; keep this as an experimental baseline.
- **Independent policy validation (chosen):** keeps dynamic selection while protecting specific invariants.

## Consequences

- Clear boundary for parallel implementation and unit tests.
- The router can be replaced without rewriting mandatory policies.
- Additional policy complexity and possible escalation cost.
- Incorrect trusted metadata or flawed mandatory policy may still cause failures; this design does not guarantee end-to-end security.

## Review when

The group integrates a real guard, adds LLM execution, or formalizes which controls are mandatory for the document-analysis scenario.
