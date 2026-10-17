# Roadmap di implementazione - Mob Programming

Lavoriamo tutti e quattro sullo stesso componente per ogni tappa. Le tappe
sono **milestone di sviluppo**, non quattro sottoprogetti o branch permanenti.

| Tappa | Lavoro comune | Verifica prima di passare oltre |
| --- | --- | --- |
| 0. Base condivisa (completata) | Layout e contratti integrati dalle PR #7 e #6 | CI verde e contratti definiti in `core/models.py` |
| 1. Schemi e API (integrata) | Schemi Pydantic, endpoint `/v1/chat` con risposta **mock**, `/simulate` invariato (PR #11) | Richiesta valida/non valida, output dichiarato mock, avvio Docker |
| 2. Safety Floor (harness integrato) | Policy **YAML** versionata (PR #12), `ConfiguredPolicyEngine` e `GuardExecutor` con fake di test (PR #13); `TrustedContext` da fonte attendibile **ancora da integrare** | I test interni verificano controlli mandatory, guard mancanti, blocchi, timeout ed errori; `/v1/chat` resta mock |
| 3. Risk profiler e Router | Prima strategia riproducibile di proposta multi-etichetta; segnali di rischio e fallback | Proposte coerenti, route incomplete corrette; nessuna confidenza fittizia |
| 4. Guardrail reali | Riutilizzare `SecurityGuard` e l'Executor **già presente**; integrare e valutare un detector reale poi un secondo; telemetria e timeout | Ogni guard produce esito reale; failure test fail-closed |
| 5. LLM e output | Adapter Ollama (se hardware disponibile), Gemini opzionale; controllo output secondo policy | Solo richieste autorizzate arrivano al modello; rifiuti provider separati |
| 6. Tre baseline e attacchi | Static, Naive, Robust sugli stessi controlli e dataset etichettato | Under-routing, over-routing, esiti, p50/p95, risorse e limiti |
| 7. Demo e rifinitura | Dashboard semplice se c'e tempo, Docker, documentazione e report | Demo ripetibile e artefatti finali coerenti |

**Nota di ambito:** le 'Fasi 1 e 2' del laboratorio didattico non
coincidono esattamente con i numeri di questa roadmap. La Fase 2 didattica
riguarda configurazione, decisione ed esecuzione **interna di test**, non
l'integrazione di rilevatori o LLM reali. Consultare
[il laboratorio Fase 2](phase-2-learning-lab.md) e
[la guida all'harness](guard-execution-harness.md).

La selezione Static/Naive/Robust esiste gia come **simulazione**; alla tappa 6
va collegata all'esecuzione di controlli reali senza cambiare le condizioni
del confronto.

**Telemetria e test partono dalla tappa 1**, non dalla tappa 7. Per i
guardrail reali servono dati etichettati in modo indipendente dal router.
I test con route intenzionalmente errate dimostrano il comportamento del
validator; gli attacchi costruiti per ingannare il router misurano un'altra
proprieta e devono essere rendicontati separatamente.

## Scelte di ambito

- Guardrail iniziali: injection e almeno un secondo controllo tra PII e
  contenuti dannosi; il terzo soltanto se i tempi lo consentono.
- LLM: mock all'inizio, poi un modello locale tramite Ollama, se possibile.
  Gemini e un adapter facoltativo.
- RL, L2DHF/AVAR e modifica automatica delle policy **non** sono necessari
  al primo prototipo.
- Non si dichiara un ciclo MAPE-K autoadattativo completo senza un meccanismo
  effettivo, verificato e controllato di feedback/adattamento.
- Le scadenze ufficiali restano: report parziale con stato dell'arte nella
  Midterm Week di novembre; report finale, codice e presentazione a fine
  dicembre. Date puntuali e possibili verifiche intermedie sono su Teams.

## GitHub

Una Issue per tappa e un branch breve per la relativa Pull Request. La prima
sessione e descritta in [development-workflow.md](development-workflow.md).
Le Issue #2, #3, #4 e #8 restano nel backlog tecnico: non implicano che
quattro persone debbano lavorarci in parallelo.
