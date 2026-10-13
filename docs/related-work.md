# Related work — initial reading list

> **Versione estesa disponibile.** La rassegna revisionata di ottobre 2026, con **19 lavori**, confronto critico, modello di minaccia, ipotesi GuardHop e protocollo sperimentale proposto, è in [Stato dell'arte - ottobre 2026](state-of-the-art.md).
> La rassegna rimane **selettiva** (non una systematic review esaustiva). L'inserimento nella repository non equivale alla consegna ufficiale del report ai referenti del corso né all'approvazione della proposta progettuale.
>
> La tabella sottostante è la **prima shortlist storica** e non va presentata come documento completo o versione più aggiornata.

This is a starting point for the November state-of-the-art report, not a completed systematic literature review.

| Work | Main contribution | What it means for GuardHop |
|---|---|---|
| [RouteGuard (2026)](https://arxiv.org/abs/2605.30693) | Routes inputs to specialized guardrails | Specialized guardrail routing is already studied |
| [SafeRoute (2025)](https://aclanthology.org/2025.findings-acl.105/) | Efficient routing between safety guards | Adaptive guardrail routing and cost/accuracy trade-offs are not new |
| [RerouteGuard (2026)](https://arxiv.org/abs/2601.21380) | Attacks and mitigations for LLM routing | Router decisions can be an adversarial attack surface; model routing is not identical to guard selection |
| [Route to Rome Attack (ACL 2026)](https://aclanthology.org/2026.acl-long.2051/) | Adversarial manipulation of cost-aware model routers | Motivates routing manipulation, not evidence of an exploit against this gateway |
| [Swiss Cheese Model for AI Safety](https://arxiv.org/abs/2408.02205) | Multi-layer guardrail reference architecture | Foundation for defense in depth and architectural responsibilities |
| [Governed Agentic Process Automation](https://www.mdpi.com/1999-4893/19/8/627) | Deterministic policy-derived floor | Mandatory floors are not inherently novel; the scope of their guarantees matters |

## Working research gap (hypothesis)

Research already covers adaptive guardrails, guardrail routing, router attacks and policy floors separately. GuardHop proposes to **evaluate them together** where the router selects heterogeneous *security controls*, focusing on route-manipulation attacks and execution of policy-required checks.

Do not claim that the combination is unprecedented without further review. Validate the gap against the closest router/guardrail literature and products before the final report.

## Literature review tasks

- Check exact architecture, attacker capabilities and evaluation baselines of RouteGuard and RerouteGuard.
- Distinguish routing *between LLMs* from routing *between guardrails*.
- Document limitations and threat-model exclusions from each work.
- Check newer papers and commercial implementations before freezing the value proposition.
