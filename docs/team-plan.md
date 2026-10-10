# First iteration — shared plan

The first goal is to integrate one request through the validated-route pipeline,
not to build four independent applications.

| Workstream | Branch for the first task | Main folders | Issue |
| --- | --- | --- | --- |
| Gateway / LLM adapter | `feat/gateway-llm` | `core/`, `llm/`, `main.py` | New gateway issue |
| Router / risk profiler | `feat/risk-router` | `router/` | #2 |
| Guards / policy | `feat/guards-policy` | `guards/`, `safety_floor/` | #3 |
| Attacks / evaluation | `test/attack-evaluation` | `evaluation/`, `tests/` | #4 |

All assignments are **proposals** until the four teammates agree. See
`docs/development-workflow.md` for branch, review and integration rules.

## Gates before integration

1. Review the package-layout PR and PR #6, which defines typed contracts.
2. Confirm a common trace format: proposal, required guards, selected guards,
   actual results and total time.
3. Test the mock API on all four environments.
4. Add one real detector, then one generation-model adapter.
5. Compare the baselines using independently labeled examples.

No real protection is implemented by the layout refactor.
