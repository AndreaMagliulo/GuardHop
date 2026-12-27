# Phase 2 | Enforcing mandatory checks

On 13 October 2026, [PR #12](https://github.com/AndreaMagliulo/guardhop/pull/12) and [PR #13](https://github.com/AndreaMagliulo/guardhop/pull/13) integrated the policy configuration and guarded pipeline. This phase tested control flow with test doubles. Detector accuracy and live generation were outside its scope.

## What happens when the router misses a check?

Consider a request to summarise an external document. The test router returns an empty selection. The trusted context records that a document is present, so the policy requires the injection guard.

1. The [policy loader](../src/guardhop/safety_floor/config.py) validates the YAML configuration.
2. The [runtime policy](../src/guardhop/safety_floor/runtime_policy.py) enforces the required check independently of the router.
3. The [executor](../src/guardhop/guards/executor.py) runs the selected checks. A missing guard, timeout, error or block stops the request.
4. The [pipeline](../src/guardhop/core/pipeline.py) can reach the model only after the input checks pass.

The simulation endpoint only reports a plan. Its [route validator](../src/guardhop/safety_floor/route_validator.py) combines proposed and required guards in robust mode.

## Regression tests

| Question | Test |
| --- | --- |
| Can an invalid policy load? | [Configuration](../tests/test_policy_config.py) |
| Can a router remove a mandatory guard? | [Runtime policy](../tests/test_runtime_policy.py) |
| Can a failed check reach the model? | [Guarded pipeline](../tests/test_guarded_pipeline.py) |
| Which values are valid at module boundaries? | [Contracts](../tests/test_contracts.py) |
| What did the HTTP endpoints expose? | [Simulation](../tests/test_simulation.py) and [mock chat](../tests/test_chat_mock.py) |

The [original report](https://github.com/AndreaMagliulo/guardhop/blob/ba881b26dbccc4b84256576016226fc5c6839a05/docs/phase-2-completion-report.md) preserves the Italian text, integration records and team notes. See [Phase 5](phase-5-protected-runtime.md) for the later protected runtime.
