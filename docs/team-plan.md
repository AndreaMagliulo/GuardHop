# First-week plan

Suggested responsibilities; ownership to be confirmed by the four team members during the kick-off call.

| Area | Deliverable |
|---|---|
| Gateway / architecture | Stable request/response contract, container build and component diagram |
| Router / profiling | Replace the deliberately weak heuristic with an explicitly evaluated risk router |
| Controls / policy | Define `SecurityControl` contract, mandatory checks and failure behavior |
| Attacks / evaluation | Threat model, labeled baseline dataset, routing metrics and regression tests |

## First checkpoint

- Run `python -m pytest` and `docker compose up --build`.
- Demonstrate that an untrusted document causes mandatory injection-guard *selection* in robust simulation.
- Document why this is not yet guard *execution* or end-to-end safety.
- Agree on the guard interface before parallel implementation.

Use GitHub Issues for assignments; no teammate has been assigned automatically.
