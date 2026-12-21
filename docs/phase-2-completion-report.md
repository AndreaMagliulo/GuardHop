# GuardHop - Resoconto tecnico della Fase 2 (verifica 13/10/2026)

**Progetto:** Software Architecture and Pattern Design (SAPD), Politecnico di Bari, A.A. 2026/27.  
**Repository:** [AndreaMagliulo/guardhop](https://github.com/AndreaMagliulo/guardhop).  
**Destinatari:** AndreaMagliulo, ale-L1, Lara848, giovannig003.  
**Perimetro esatto:** la "Fase 2" **didattica** comprende Safety Floor YAML, validazione della route, esecuzione asincrona interna con test-double e contratti condivisi. **Non coincide con l'intero MVP di sicurezza** né con la numerazione delle tappe in `docs/team-plan.md`.

## 1. Verdetto: completata tecnicamente, non un servizio di sicurezza reale

La **Fase 2 tecnica è completata e integrata su `main`**: [PR #12](https://github.com/AndreaMagliulo/guardhop/pull/12) e [PR #13](https://github.com/AndreaMagliulo/guardhop/pull/13) sono entrambe merged, rispettivamente il 13 ottobre 2026 alle 10:47 e 10:49 UTC. Al controllo del 13/10 `main` coincide con `3d30ae9d65ebf39e8ecf0f5280a087f424dcb240`, dopo la [PR #17](https://github.com/AndreaMagliulo/guardhop/pull/17). Non sono stati eseguiti nuovi merge delle PR #12/#13.

La [CI del `main`](https://github.com/AndreaMagliulo/guardhop/actions/runs/38390654666) era verde. La [CI della PR documentale #18](https://github.com/AndreaMagliulo/guardhop/actions/runs/38427620853), controllata successivamente, ha esito success per Python 3.11, Python 3.12 e Docker; i log Python 3.12 riportano **69 passed, 1 warning in 0.74 s**. Il tempo indicato misura la suite CI, **non** la latenza del gateway. La PR #18 non è inclusa in `main` fino al suo eventuale merge.

**Limite essenziale:** i test dimostrano controllo del flusso con fake, non che GuardHop riconosca realmente prompt injection, PII, jailbreak o contenuti dannosi.

## 2. Il problema architetturale affrontato

Un Router adattivo può suggerire di saltare un controllo necessario. Se la sua proposta determina direttamente la pipeline, l'under-routing può diventare un difetto di architettura. GuardHop isola perciò la **decisione di policy** dalla **proposta del Router**. La regola di Fase 2 è:

> Router propone -> Policy indipendente impone e valida -> Executor tenta soltanto la route approvata -> LLM opzionale solo dopo il superamento di tutti i controlli selezionati.

Nel codice corrente, la policy `version: 1` richiede `injection` quando `TrustedContext.has_external_document=True`. La proprietà locale da verificare è: se `RouteDecision.action="continue"`, ogni controllo richiesto deve essere contenuto in `selected_guards`; se un controllo selezionato non esiste nel registry, la decisione o l'esecuzione bloccano. Questo **non prova** che le regole della policy siano complete o che i risultati dei detector siano attendibili.

### Vista component-and-connector: harness interno

```text
          GuardInput non attendibile           TrustedContext (da integrazione affidabile: futura)
                    |                                         |
                    v                                         |
           SecurityRouter.propose()                           |
                    | RouteProposal                           |
                    +-----------------------+-----------------+
                                            v
                          ConfiguredPolicyEngine.decide()
                           | Policy YAML server-side
                           | RouteDecision: continue / block
                           v
                              GuardExecutor.execute()
                            registry di SecurityGuard
                      |         |              |
                    PASS      BLOCK       ERROR / TIMEOUT / MISSING
                      |         |              |
                      |         +------ STOP --+
                      v
                LLMClient opzionale (fake nei test)
                      |
                      v
         PipelineOutcome.completed (output NON filtrato)
```

È un **flusso interno**, non il comportamento della API HTTP esposta.

## 3. Le tre superfici software e il loro stato reale

| Superficie | Cosa funziona | Cosa NON fa |
| --- | --- | --- |
| `GET /health` e `POST /simulate` | Verifica di avvio e scelta simulata Static/Naive/Robust | Nessun guard eseguito, nessun LLM |
| `POST /v1/chat` | Valida `ChatRequest`, restituisce UUID e `status=mock` | Non chiama Router, Executor, LLM; non autentica documenti |
| `run_guarded_request()` | Router iniettato -> Policy -> Executor -> LLM opzionale, con gestione guasti | Non è endpoint pubblico; i test forniscono fake guard e fake LLM, nessun output checker |

Il nome `TrustedContext` identifica un **contratto tipizzato**, non una sorgente automaticamente autenticata: un futuro Gateway dovrà derivarlo da metadati ottenuti lato server. In `/simulate` la presenza del documento è un campo controllato dal chiamante, utile a una dimostrazione ma non un controllo di provenienza.

## 4. File reali: cosa è stato implementato e perché

### 4.1 Contratti condivisi: `src/guardhop/core/models.py`

`GuardInput` contiene i testi non attendibili; `RouteProposal` descrive la scelta advisory del Router; `TrustedContext` trasporta il dato di provenienza previsto dal server; `RouteDecision` descrive i guard proposti, obbligatori e approvati, con `action` continue/block; `GuardResult` registra `guard`, `verdict`, `duration_ms`, `reason` e score opzionale. `SecurityGuard`, `SecurityRouter`, `PolicyEngine` sono `typing.Protocol` asincroni.

Pydantic valida identificativi, duplicati, range dei punteggi e invariante mandatory. Non sostituisce né classificazione degli attacchi né trust establishment. `GuardResult.passed` è `True` esclusivamente per `GuardVerdict.PASS`.

### 4.2 Policy canonica e validazione YAML: PR #12

`src/guardhop/safety_floor/security_policies.yaml` è l'unica configurazione attiva (il vecchio `rules.json` è stato rimosso). La regola è:

```yaml
version: 1
external_document:
  required_guards:
    - injection
```

`safety_floor/config.py` legge la risorsa inclusa nel package, usa `yaml.safe_load` e convalida tramite schemi Pydantic a campi strettamente definiti. Scarta file vuoto, sintassi non sicura/non valida, versione non supportata, guard sconosciuti, duplicati e lista di guard mandatory vuota, sollevando `PolicyConfigurationError`. `safety_floor/engine.py` usa il loader YAML anche per la simulazione. Configurazione errata **non** significa lista obbligatoria vuota.

### 4.3 Autorità della policy: PR #13

`safety_floor/runtime_policy.py` implementa `ConfiguredPolicyEngine`. Carica la policy indipendente dal Router; in presenza di documento esterno stabilito dal `TrustedContext` compone `required={"injection"}`, calcola `selected=proposed ∪ required` e consente `continue` solo quando **tutti** gli ID approvati esistono nel registry. Se un mandatory manca non tenta di sostituirlo con "tutti gli altri".

### 4.4 Esecuzione fail-closed: PR #13

`guards/executor.py` implementa `GuardExecutor` asincrono. Riceve una mappa di `SecurityGuard`, verifica che il timeout sia positivo e finito, esegue i controlli selezionati in sequenza, usa `asyncio.wait_for()` per il limite di tempo e `perf_counter()` per durata locale. Se un controllo è assente, non lo registra come `attempted`. Se ritorna un ID errato, un tipo invalido, BLOCK, ERROR o TIMEOUT, interrompe la catena. In caso di eccezione produce un GuardResult ERROR, senza diffondere i dettagli interni. L'esito contiene `attempted_guards`, `results`, `action` e `reason`.

**Distinzione da conservare:** `selected_guards` = piano autorizzato; `attempted_guards` = tentativi realmente avviati; `guard_results` = esiti effettivamente ottenuti o sintetizzati dall'Executor. Nessun insieme prova da solo la detection corretta.

### 4.5 Orchestrazione e boundary dell'LLM: PR #13

`core/pipeline.py` aggiunge `PipelineOutcome` e `run_guarded_request(content, context, router, executor, llm=None)`. Errori del Router e della policy bloccano. Se l'Executor non autorizza, il modello **non viene chiamato**. Senza un `llm` registrato il risultato è `ready_for_model`, non `completed`. Con fake client che produce una stringa il risultato è `completed` con `reason="unfiltered_test_model_response"`: l'output **non è approvato da un controllo**. Errore/provider response invalida causa blocco.

## 5. Un caso sintetico, senza rivendicazioni di detection

Input di esempio all'harness: `GuardInput(prompt="Summarize the document", external_document="synthetic data")`, `TrustedContext(has_external_document=True)`. Un fake Router propone `[]`: la Policy aggiunge comunque `injection`. Se il registry è vuoto, produce `policy_block` prima del modello. Se il registry contiene un FakeGuard injection che restituisce PASS, l'Executor lo registra come tentato e un **FakeLLM** può essere chiamato. Se lo stesso FakeGuard produce BLOCK, ERROR o TIMEOUT, il modello non viene chiamato. Il FakeGuard non riconosce per davvero attacchi e questo esperimento non misura accuratezza.

## 6. Test e prove verificati

- `tests/test_policy_config.py`: YAML versionato, parser safe, duplicati, guard ID noti, configurazione non valida.
- `tests/test_runtime_policy.py`: mandato injection non eliminabile, guard non disponibile, policy con errore.
- `tests/test_guarded_pipeline.py`: fake Router/Guard/LLM, ordine delle chiamate, assenza mandatory, PASS/BLOCK/ERROR/TIMEOUT, eccezioni, esito incoerente, provider fake error.
- `tests/test_contracts.py`: invarianti Pydantic e Protocol-oriented contracts.
- `tests/test_simulation.py` e `tests/test_chat_mock.py`: contratti HTTP e separazione delle superfici.
- `.github/workflows/tests.yml`: test su Python 3.11 e 3.12 e smoke test Docker `/health`.

**Evidenza verificata:** nel run #38427620853 il job Python 3.12 riporta 69 test riusciti e un warning; risultano completati con successo anche Python 3.11 e Docker. Non sostituisce una valutazione indipendente della qualità dei guardrail reali.

## 7. Rilevanza SAPD: stili, pattern e qualità

**Stile effettivo:** monolite modulare Python/FastAPI, con boundary espliciti tra API, Router, Safety Floor, Executor e LLM. Una sola applicazione, non microservizi distribuiti; trade-off favorevole a semplicità e testabilità, meno indipendenza nel deployment.

**Meccanismi riconoscibili nel codice:** separazione proposta/autorità (Policy Enforcement), orchestrazione sequenziale tipo pipeline, Dependency Injection (Router/Executor/LLM passati come dipendenze), interfacce `typing.Protocol` che isolano implementazioni future, fail-closed. **Strategy come classi concrete per Static/Naive/Robust NON è implementato**: la selezione è un `if/elif/else`; **Adapter Ollama/Gemini NON esiste ancora**: `llm/client.py` definisce soltanto un Protocol. Defense in depth e MAPE-K sono al massimo cornici concettuali, non garanzie o implementazioni complete.

| Attributo di qualità | Scenario/test attuale | Limite |
| --- | --- | --- |
| Safety delle route | Se Router omette injection con documento esterno, policy la reinserisce | Dipende dalla completezza della policy e dall'affidabilità del contesto |
| Affidabilità del flusso | Guard mancante/errore/timeout impedisce la chiamata LLM | I fake non dimostrano detector robusti |
| Modificabilità e testabilità | Si sostituiscono Router/Guard/LLM via Protocol + dependency injection | Non ancora valutate su provider concreti |
| Osservabilità | Distinzione proposal/decision/attempt/results in `PipelineOutcome` | Logging persistente e dashboard assenti |
| Performance | Selezione dinamica potenzialmente evita controlli | Nessuna misura p50/p95 o benchmark reale disponibile |

## 8. Decisioni aperte e lavoro successivo (non parte della Fase 2 tecnica)

1. **Ordine effettivo dei controlli:** la proposta del gruppo descrive Mandatory checks -> Risk Assessment -> Additional checks -> LLM; l'harness attuale fa Router -> Policy -> Executor -> LLM opzionale. Entrambi impongono guard mandatory prima del modello ma non equivalgono per sequenza e costi: serve discussione/ADR.
2. **Provenienza del documento:** creare in integrazione server metadati attendibili; non fidarsi di un flag fornito dal client.
3. **Copertura policy:** la regola attuale riguarda soltanto il documento esterno; senza quel contesto, selected vuoto può essere permesso.
4. **Guardrail e provider reali:** sviluppare e validare il primo detector, poi un secondo, adapter LLM e Output Checker; testare nessuna risposta non filtrata esposta via HTTP.
5. **Misure e valutazione:** dataset etichettati indipendentemente, confronto equo delle tre baseline, costi/latency p50/p95 e limiti.
6. **Governance:** proposta a Camilla Zambetti/Alessio Lorè ancora **bozza, non confermata come approvata**; le review formali delle PR #12/#13 risultavano assenti pur con merge avvenuto.

## 9. Audit post-merge e PR documentale #18

La [PR #18](https://github.com/AndreaMagliulo/guardhop/pull/18) corregge README, architettura, roadmap e un commento YAML, e introduce `docs/phase-2-learning-lab.md`. **Non cambia il comportamento Python né le regole YAML**. È distinta dai merge tecnici già conclusi. Alla verifica iniziale del 13 ottobre era aperta con CI verde; review richiesta ad `ale-L1` e `Lara848`, non ancora approvata/merged. Verificare lo stato su GitHub prima di aggiornare questo resoconto.

Per riconoscere lavoro condiviso, i **nuovi commit di documentazione** possono includere i trailer `Co-authored-by` per i partecipanti dichiarati dal gruppo. Questo non deve riscrivere i commit già merged su `main` né cancellare il commit originario di `ale-L1` nella PR #12. Revisione e coautorialità restano ruoli diversi.

## 10. Condizione di consegna e letture

Questa relazione certifica esclusivamente l'integrazione e i test della **Fase 2 tecnica**. La documentazione di chiusura resta in revisione finché la PR #18 non viene approvata e integrata; la formazione dei quattro studenti si svolge tramite l'altra guida, `docs/phase-2-learning-lab.md`, da usare da ciascuno sul proprio PC.

Riferimenti di codice principali: [main.py](https://github.com/AndreaMagliulo/guardhop/blob/main/src/guardhop/main.py), [models.py](https://github.com/AndreaMagliulo/guardhop/blob/main/src/guardhop/core/models.py), [config.py](https://github.com/AndreaMagliulo/guardhop/blob/main/src/guardhop/safety_floor/config.py), [runtime_policy.py](https://github.com/AndreaMagliulo/guardhop/blob/main/src/guardhop/safety_floor/runtime_policy.py), [executor.py](https://github.com/AndreaMagliulo/guardhop/blob/main/src/guardhop/guards/executor.py), [pipeline.py](https://github.com/AndreaMagliulo/guardhop/blob/main/src/guardhop/core/pipeline.py), [test harness](https://github.com/AndreaMagliulo/guardhop/blob/main/tests/test_guarded_pipeline.py), [ADR-0003](https://github.com/AndreaMagliulo/guardhop/blob/main/docs/decisions/0003-execution-fail-closed.md).
