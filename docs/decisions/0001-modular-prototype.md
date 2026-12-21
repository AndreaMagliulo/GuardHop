# ADR-0001: Start with a modular Python gateway

**Status:** Proposed — confirm in the first group meeting  
**Date:** 2026-10-10

## Context

The SAPD project must demonstrate architectural decisions and trade-offs while remaining feasible for four students. The research question concerns routing and mandatory security checks, not independently deployable services.

## Decision

Start with one Python/FastAPI application containing modules for routing, trusted policy validation and an API boundary. Implement a *simulation-only* endpoint first. Add real guard implementations and an LLM adapter only after interfaces and invariants have tests.

## Alternatives considered

- **Multiple microservices from day one:** clearer deployment boundaries but higher communication, setup, monitoring and debugging overhead.
- **One undifferentiated script:** quick initially but makes separation of policy authority from an untrusted router less clear.

## Consequences

Faster end-to-end testing and simpler Docker startup; a modular structure still permits later extraction of specific components. The architecture diagrams describe logical components, **not** independent network services.

## Review triggers

Reconsider this decision if different guard models need distinct runtimes/hardware or if deployment isolation becomes part of the research experiment.
