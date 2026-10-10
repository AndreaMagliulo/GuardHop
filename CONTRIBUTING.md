# Contributing to GuardHop

GuardHop is developed by a four-person student team. In the initial phase we
use **Mob Programming**: one driver writes code while the other three review,
discuss design decisions and help with tests. We rotate the driver regularly.

## GitHub workflow

1. Start from an Issue with a small goal and acceptance criteria.
2. Start from the latest `main`. The layout and initial contracts are already integrated.
3. Pull the latest `main` and create **one shared task branch**, such as
   `feat/step-01-api-contracts`.
4. Work together, rotating the driver every 15-20 minutes. Only one person
   pushes at a time.
5. Run tests and open a focused Pull Request into `main`.
6. Review the diff, wait for GitHub Actions, and have a teammate review before
   merging. Use a fresh branch from updated `main` for the next milestone.

The older `feat/gateway-llm`, `feat/risk-router`,
`feat/guards-policy` and `test/attack-evaluation` branches were created
for a parallel-work plan. **Do not build new Mob work on them** while the
layout is awaiting merge. Confirm whether anyone has committed to them
before cleaning them up.

Co-author Git commit trailers are optional. Use them only to credit people
who genuinely contributed, with email addresses associated with their
GitHub accounts. There is no need to list everyone on every commit.

## Quality and security

- Keep models and component interfaces defined in one canonical location.
- Document architectural changes in `docs/decisions/`.
- Do not claim mock route selection or simulated guardrails provide security.
- Do not commit API keys, real private data or private documents.
- Mandatory guards must run and pass before a real LLM call.
- Missing or failed mandatory guards require blocking or an explicitly
  approved, functioning alternative.
- Tests and logging are part of each milestone, not postponed to the end.

## Useful commands

```bash
python -m pip install -e ".[dev]"
python -m pytest
uvicorn guardhop.main:app --reload
docker compose up --build
```

See [the Mob workflow](docs/development-workflow.md) and
[implementation milestones](docs/team-plan.md).
