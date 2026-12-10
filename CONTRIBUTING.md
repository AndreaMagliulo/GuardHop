# Contributing to GuardHop

GuardHop is a student research project. We use focused tasks, small pull requests and team review. During Mob Programming, one person writes the code while the others review decisions and tests. The driver rotates regularly.

## Workflow

1. Agree on a small goal and its acceptance criteria.
2. Start from the agreed base branch. Usually this is the latest `main`; dependent milestone PRs can use an earlier feature branch until it is merged.
3. Create a task branch and keep changes focused.
4. Run the relevant tests and open a pull request. Explain what changed, how it was tested and any limits in simple English.
5. Wait for CI and a teammate's review before merging.
6. Use a fresh branch for the next task. Do not delete or overwrite another contributor's branch without agreement.

Credit only people who actually contributed. Co-author trailers are optional; do not add them automatically.

## Code and documentation

- Use the shared models and interfaces instead of copying them.
- Explain why a decision matters in comments; avoid comments that repeat the code.
- Use clear English in code comments, docstrings, guides and PR descriptions.
- Record architecture decisions in `docs/decisions/`.
- Keep historical reports, frozen datasets and pinned experiment files unchanged. Put new findings in separate notes linked to the original results.

## Security rules

- Use synthetic data. Never commit real private data, API keys or raw private evidence.
- Do not claim that a simulated route provides security.
- Run all selected required checks before a real LLM call. Block if a required check is missing, fails or times out, unless a working alternative is explicitly approved.
- Release generated text only after the required output check passes.
- Do not expose the unauthenticated console beyond localhost.

## Tests

Use Python 3.11 or newer and a virtual environment. Keep the provider unset or set to `mock` for the offline tests:

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
```

Follow the [README](README.md) for Docker and the [documentation index](docs/README.md) for technical guides. Do not repeat a frozen experiment just to test a documentation change.
