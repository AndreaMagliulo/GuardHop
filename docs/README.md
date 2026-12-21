# GuardHop documentation

Start with the [gateway example](../README.md#compare-routing-plans). The first three rows describe request handling. The last two cover experiments and recorded results.

## Architecture at a glance

GuardHop is a modular monolith with an HTTP client-server boundary. The gateway uses explicit interfaces between the router, policy, guards, LLM and output checker. The isolated Wolf worker and the generation service are runtime dependencies, not separate GuardHop microservices.

| Area | Role | Where to read more |
| --- | --- | --- |
| `core/`, `router/` | Shared models and route proposals | [Risk routing](phase-3-risk-routing.md) |
| `safety_floor/`, `guards/` | Required security rules and check execution | [Guard execution](guard-execution-harness.md), [real guards](phase-4b-security-guards.md) |
| `llm/`, `output_check/`, `runtime.py` | Optional generation and output validation | [Protected runtime](phase-5-protected-runtime.md) |
| `evaluation/` | Comparison strategies, SQLite observations, metrics and resource measurements | [Comparative runner](phase-6-comparative-runner.md), [audit store](phase-6-audit-store.md), [metrics](phase-6-metrics.md) |
| `evaluation/console/` and console API | Local, read-only view of recorded results | [Dashboard and demo](phase-7-dashboard-evidence.md), [Docker guide](phase-7-docker-demo.md) |

The default simulation, the optional protected gateway and the historical console have different purposes. Do not treat a simulated route or a recorded preflight pass as proof that a live request is safe.

## Current reading path

- [API contracts](interface-contracts.md) and [threat model](threat-model.md)
- [Architecture decisions](decisions/)
- [Final evaluation protocol](phase-6-final-evaluation-protocol.md) and [reviewed-cohort results](phase-6-reviewed-cohort-results.md)
- [Resource pilot](phase-6-resource-pilot-results.md) and [resource monitor](phase-6-resource-monitor.md)
- [Dashboard guide](phase-7-dashboard-evidence.md) and [Docker demo](phase-7-docker-demo.md)

## Design history

- [Phase 2](phase-2-completion-report.md) explains how the team tested policy enforcement with test doubles.
- [Phase 5](architecture.md) describes the gateway before the comparison runner and dashboard.
- The [initial evaluation plan](evaluation.md), [pilot dataset review](phase-6-dataset-review.md) and [related work](related-work.md) explain the early design choices.

## Team records

The [team plan](team-plan.md), [development workflow](development-workflow.md) and [Phase 2 exercises](phase-2-learning-lab.md) record the original collaboration process. For current setup instructions, see the [gateway quick start](../README.md#try-the-gateway).
