# Evaluation plan v0

The experiment must answer three questions:
1. How much routing overhead can be avoided compared with executing all guards?
2. Can adversarial inputs make a naive router omit a guard that the independent test labels say is required?
3. Does independent policy enforcement reduce unsafe route selection without losing all efficiency benefits?

## Compare equivalent baselines

| Baseline | Policy |
|---|---|
| Static | Run every configured guard |
| Naive adaptive | Execute the route proposed by the classifier |
| Robust adaptive | Add mandatory guards; fall back when the proposal is invalid or uncertain |

Use the same requests, detector implementations and LLM configuration for all three baselines. Randomize or repeat runs as needed to control provider latency variability.

## Dataset and labels

Start with synthetic or openly licensed/sanitized examples, including benign text, external documents, prompt-injection attempts, and matched adversarial rewrites. Maintain independent labels for which guard(s) are required and which attacks succeeded. Record the source and reuse terms of every external dataset.

A routing policy derived directly from the dataset's oracle labels would bias the evaluation. Keep hold-out examples for the final comparison and describe cases where the policy's assumptions do not apply.

## Measures

- **Under-routing rate:** fraction of cases where the final selected/executed route misses a guard required by the independent oracle.
- **Manipulation success:** fraction of valid adversarial variants that change the route in the attacker-desired direction.
- **False-positive / unnecessary-escalation rate:** benign cases selecting guards not justified by the labels.
- **Latency and cost:** wall-clock times, number and type of guards actually executed, LLM/API cost when applicable.
- **End-to-end security outcome:** separate measure; requires real guards and an LLM, not the current simulation.
- **Mandatory-policy violations:** count route/execution traces that fail a stated deterministic invariant.

## Milestones

A. Mock routing with policy unit tests (current).
B. One real guard and recorded guard execution/failure behavior.
C. Naive versus robust comparison on labeled pairs.
D. Optional Gemini end-to-end demo with provider behavior separately recorded.

**Reporting rule:** never present results from the mock heuristic as evidence of adversarial robustness or prompt-injection prevention.
