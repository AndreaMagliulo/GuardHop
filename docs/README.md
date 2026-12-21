# GuardHop documentation

Start with the [project README](../README.md) for the idea, a quick demo of routing and the main results. This index separates the current guides from the historical development notes.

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

## Historical records

- [Phase 2 completion report](phase-2-completion-report.md)
- The historical references to [phase-2-learning-lab.md](https://github.com/AndreaMagliulo/guardhop/blob/479d5ccdf78cc22187495518a231b95b7d788364/docs/phase-2-learning-lab.md), [team-plan.md](https://github.com/AndreaMagliulo/guardhop/blob/479d5ccdf78cc22187495518a231b95b7d788364/docs/team-plan.md) and [development-workflow.md](https://github.com/AndreaMagliulo/guardhop/blob/479d5ccdf78cc22187495518a231b95b7d788364/docs/development-workflow.md) point to the private development repository. These internal notes require repository access.

These documents record earlier decisions and work as they stood at the time. Some are in Italian because they were written for the student team. They are not a list of current missing features or current launch instructions.

- [Phase 5 architecture snapshot](architecture.md) and [early evaluation plan](evaluation.md)
- [Pilot dataset review](phase-6-dataset-review.md), [related work](related-work.md) and earlier phase-specific notes

The Phase 5 architecture snapshot describes the gateway before the final comparison and dashboard were added. Use the current reading path for Phases 6 and 7. Historical records and pinned experiment files are kept unchanged so the original decisions and measurements can be checked later.
