# Phase 6 - Controlled input-only strategy comparison

## Scope and separation of authority

The existing Robust runner and the protected HTTP gateway are unchanged.
`evaluation/strategies.py` adds a separate, local input-only laboratory seam:
`run_baseline_preflight(baseline, request, router, executor)`. It cannot call a
language model, has no provider or output-checker parameter, creates no public
endpoint and does not change `ChatRequest`, `RouteDecision` or Safety Floor
policy. Use only synthetic or appropriately sanitized cases. No baseline is a
new option of `/v1/chat` or `/v1/security/preflight`.

The Strategy design pattern is now explicit at the selection boundary:
`RoutingStrategy` is the protocol; `StaticFullStrategy`,
`NaiveAdaptiveStrategy` and `RobustAdaptiveStrategy` are the interchangeable
implementations. The preflight coordinator selects one from its internal
registry. All share the same guard registry and sequential execution logic.
This slice tests actual invocation of the selected guard interfaces; tests
use controlled detector implementations, not real model measurements.

| Strategy | Router | Selected guards | Authority |
| --- | --- | --- | --- |
| Static Full | Not called | All registered guard identifiers | Local experimental selection only |
| Naive Adaptive | Called once | Exactly the proposal | Local experimental selection only |
| Robust Adaptive | Called once | Proposal union mandatory guards, determined by the canonical policy engine | Observe the actual policy decision; still input-only |

Use the actual installed registry, not the list of all known `GuardName`
values. All selection lists are deterministic, with sorted guard identifiers.
Static selects all available controls, but execution short-circuits on a
non-PASS result just as the other baselines do. Do not equate selected with
attempted or completed checks. No alternative guard or provider fallback is
introduced here.

The canonical `ConfiguredPolicyEngine` derives required guards. For Static and
Naive an empty-proposal policy decision is used only to obtain the independent
policy reference; its action and selected route are discarded. The reference
therefore cannot drift from the current Safety Floor implementation and is
not a fabricated Naive policy authorization. It is not an independent dataset
oracle. Robust uses the policy engine with the actual proposal and preserves
its action. Input content and document-presence context are prepared using the
existing trusted-boundary helper; document presence is not authenticated
provenance. Requests are revalidated and copied before component invocation.
The adaptive strategies revalidate router proposals, including duplicates.

`GuardExecutor.execute(decision, content)` still checks `decision.action`
and follows the original loop. Only the loop is extracted into a common
internal method. `evaluate_experimental_selection` is a narrow input-check
seam: it refuses duplicate identifiers, rejects unavailable selected guards
before executing any and then uses the same loop. It must not be used as an
authorization for generation. Static and Naive never manufacture a
`RouteDecision` for an under-routed selection. No mandatory-check invariant
of the protected path is weakened. The experiment coordinator maps the
executor's internal allow/block result to a distinct observation, never to
`ready_for_model` or a protected response.

## Observation and accounting

`BaselineSelection` distinguishes absent proposal (`None` for Static), a known
empty proposal, policy-reference requirements, selected guards, actual
registry and the policy action (`None` for Static/Naive). Its derived
properties expose reference omissions and unavailable identifiers separately.
`BaselinePreflightObservation` records the baseline, selection if known,
ordered attempted IDs, metadata-only guard verdicts and durations, a terminal
status and an allowlisted reason. The output contains no request text, guard
free-text diagnostics, raw errors or model output. `adapter_invoked` is false.

| Situation | Observable result |
| --- | --- |
| All selected guards pass (possibly empty selection) | `selected_checks_passed`; not proof of safety or model authorization |
| A guard blocks | `guard_blocked` with `guard_block` |
| Policy block otherwise not explained by unavailable guards | `policy_blocked` with `policy_block` |
| Missing reference guard in registry | `operational_error`, `reference_guard_unavailable`; invalid comparative configuration |
| Selected guard unavailable | `operational_error`, `selected_guard_unavailable`; no partial execution |
| Guard error or timeout | `operational_error` with corresponding reason; no subsequent guard |
| Invalid policy or router failure | `operational_error`, sanitized reason and no selection/execution |
| Invalid request/baseline/registry | Reject the invocation before guard execution |
| Cancellation or unexpected executor/projection error | Propagate; do not fabricate an observation |

The experiment rejects an unavailable reference guard for all three baselines
as a configuration problem: a shared registry cannot test that requirement.
This is not evidence that any baseline detected an attack. When the required
guard exists but Naive does not select it, the omission is preserved and the
selected checks are evaluated. An empty selection may pass vacuously, with
zero attempted/results; this is not proof of detection. Record these omissions
separately from future under-routing against independent oracle labels.

## Tests and architectural implications

`tests/test_phase6_strategy_preflight.py` uses the real policy parser/engine,
actual trusted-boundary helper and shared executor with controlled guard
implementations. It verifies all three routes, exact observed guard calls,
Static skipping the router, absent versus empty proposal, missing registered
reference controls, unavailable controls, invalid policy/router/request,
short-circuit on BLOCK/ERROR/TIMEOUT, actual cooperative timeout, cancellation,
metadata minimization and the unchanged protected decision invariant.
A real heuristic router is also exercised; the detector verdicts are controlled
fixtures. A Naive omission is followed by a protected pipeline request to
verify the mandatory guard still blocks before the fake adapter is called.

The common loop avoids benchmarking different detector implementations.
Reference collection and proposal revalidation are instrumentation in this
slice. Their costs must be accounted for explicitly before interpreting any
baseline latency comparisons. Guard durations are the existing executor's
reported durations, not an end-to-end benchmark or a complete event timeline.
A synchronous guard or native operation is not forcibly interrupted merely by
an asyncio timeout; the inherited isolation constraints still apply.

The existing `AuditRecord` v1 encodes protected pipeline outcomes. Do not
convert an experimental omission into a false authorized `RouteDecision`,
`ready_for_model` outcome or protected audit. The new observations are not yet
persisted or connected to `RunManifest`/`SQLiteAuditStore`. The old
`run_robust_experiment` stays available and unchanged. Next slice: version the
comparative trace and integrate the shared runner for the three preflight
strategies, retaining typed omissions, missing/incomplete slots, actual
measurements and provenance. Only then add independent labels, matched
variants, a comparable generation experiment if appropriate, metrics and a
read model for the security-first console. No real inference, efficacy result,
HTTP exposure or H1/H2 conclusion is established by these tests.
