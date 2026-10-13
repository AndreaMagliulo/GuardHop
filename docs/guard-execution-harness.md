# Guard execution harness (Step 2)

This step adds an **internal** execution path, separate from public
`POST /simulate` and the clearly marked mock `POST /v1/chat`.

The Policy Engine creates a `RouteDecision` from a router proposal and a
`TrustedContext` established by the application. A user message must never
provide this trusted context. A mandatory check (currently `injection` for
an external document) is added regardless of the router's suggestion.

The `GuardExecutor` resolves guard IDs from a supplied registry, applies
timeouts, and keeps `attempted_guards` separate from selected guard IDs
and results. Missing controls, `block`, `error`, `timeout` and invalid
results block progress. It does **not** pretend that a missing guard ran.

`run_guarded_request` verifies this order in the unit tests:

1. Router proposal (untrusted suggestion)
2. Independent policy validation against configured server-side YAML
3. Guard execution, sequentially and with failure handling
4. **Optional test LLM client** only if all selected guards pass

A `None` LLM client is allowed and returns `ready_for_model`; no model
runs. The tests provide fake guards and a fake LLM. The repository still
does **not** contain a real injection classifier or verified output guard,
so this harness must not be wired to a public production endpoint.

Do not claim that a test stub returning `pass` demonstrates cyberattack
detection. A full route only enforces configured guard selection and
execution; actual detector quality must be measured later.

The `confidence` field remains unused until it can be evaluated and
calibrated; we do not invent an uncertainty score for the keyword router.
