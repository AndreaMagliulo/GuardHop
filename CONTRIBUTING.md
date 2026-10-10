# Contributing to GuardHop

This repository is shared by a four-person SAPD group. Keep changes small, traceable and easy to review.

## Workflow

1. Pick or create a GitHub Issue describing the deliverable and acceptance criteria.
2. Create a branch from `main`, for example `feature/router-interface` or `docs/threat-model`.
3. Make a focused change with tests or documentation.
4. Open a Pull Request against `main` and request review from another group member.
5. Merge only after at least one teammate reviews the change and GitHub Actions tests pass.

Avoid concurrent edits of the same file without coordinating. Do not commit directly to `main` during normal team development.

## Quality and security rules

- Name interfaces and responsibilities clearly; document architecture-impacting decisions in `docs/decisions/`.
- Any new security control must expose a clear input/output contract and defined behavior on failure.
- Do not represent mock routing, mock classifiers or mocked security controls as measured cybersecurity protection.
- Do not commit keys, private documents or real user data. Use synthetic or sanitized examples.
- Never make an LLM call before the intended mandatory guards have actually executed.
- If a mandatory guard errors or times out in the eventual runtime, block or follow an explicitly approved safe fallback.
- Include the exact commands used to test your contribution in the Pull Request.

## Useful local commands

```bash
python -m pip install -e ".[dev]"
python -m pytest
uvicorn guardhop.main:app --reload
```

See `docs/development-workflow.md` for the four initial work areas, the order of integration and how to avoid conflicts. The new directories do not mean microservices; the current application is still one Python service. Technical choices and task ownership remain subject to group review.
