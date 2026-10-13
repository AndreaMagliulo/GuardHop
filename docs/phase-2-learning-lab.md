# GuardHop — Fase 2: laboratorio post-merge (13 ottobre 2026)

**Destinatari, identico percorso per tutti:** `AndreaMagliulo`, `ale-L1`, `Lara848`, `giovannig003`.  
**Scopo:** capire i componenti già integrati nelle PR #12 e #13, NON ricrearli.  
**Base:** `main` a partire da `3d30ae9d65ebf39e8ecf0f5280a087f424dcb240` (oppure il suo successore una volta integrata questa PR).  
**Ambito di sicurezza:** `/simulate` pianifica soltanto; `/v1/chat` è mock; `run_guarded_request()` è un harness interno con fake nei test. Nessun detector validato, nessun LLM di produzione, nessun controllo output attivo.

## Teoria essenziale prima degli esercizi

**Architettura vs design vs codice.** Nel corso SAPD l'architettura riguarda responsabilità, componenti e connettori, confini di fiducia e attributi di qualità. Il design organizza interfacce/pattern all'interno di queste scelte; il codice è la realizzazione concreta. In GuardHop, separare Router e Policy Engine è una scelta architetturale; usare protocolli e dependency injection supporta quella separazione.

**Monolite modulare.** I package in `src/guardhop/` sono confini logici di un solo backend FastAPI. Non sono microservizi; il vantaggio è un deploy semplice e test ripetibili, al prezzo di minor indipendenza del rilascio dei moduli.

**Contratto e fonte di fiducia.** Pydantic verifica struttura e limiti, ma non verifica da dove proviene un campo. `TrustedContext` deve essere costruito da una futura integrazione server affidabile. La sola presenza di `external_document` nella simulazione è input del chiamante.

**Tre insiemi diversi.** `proposed_guards` è il consiglio del Router; `required_guards` viene dalla policy; `selected_guards` è il piano approvato. In Robust l'idea locale è `selected = proposed ∪ required`. Nell'Executor `attempted_guards` registra i controlli che si è cercato di eseguire; `guard_results` ne registra gli esiti. Un controllo pianificato non equivale a uno eseguito.

**Fail-closed.** Un guardrail mancante, un BLOCK, ERROR, TIMEOUT, un'eccezione o un risultato inconsistente non diventa PASS. L'Executor ferma l'esecuzione e l'LLM test non viene chiamato. Questa è una proprietà del flusso sotto la policy configurata, non una garanzia generale di sicurezza.

**Async e timeout.** `async def` consente interfacce compatibili con operazioni asincrone; `asyncio.wait_for` definisce un limite di attesa; `perf_counter` misura il tempo trascorso dall'Executor, distinto dai tempi dichiarati dal fake. Un timeout di un test non rappresenta la latenza reale di un modello.

**Pattern: ciò che c'è e ciò che manca.** Il flusso sequenziale somiglia a una pipeline; la Dependency Injection consente fake e sostituzioni; i `typing.Protocol` definiscono contratti. Le modalità Static/Naive/Robust sono ancora rami condizionali (non classi Strategy formali); il vero Adapter per Ollama/Gemini e l'Output Checker restano da sviluppare.

**Quality attributes e verifica.** Testabilità e modificabilità sono motivate dalle interfacce; affidabilità del flusso e Safety Floor sono verificate con test fake; latenza, detection rate, false positive e robustezza contro attaccanti devono essere misurati su detector e dati reali, non stimati dai test di questa fase.

**Metodo di studio comune.** Prima di eseguire ogni comando, scrivete una previsione; dopo, confrontate l'output reale e annotate dove il codice giustifica il risultato. Non alterate `main` e non confondete il risultato atteso del laboratorio con una promessa di protezione.

---

## Regole condivise

1. Ognuno completa **tutti e sei** gli esercizi sulla propria copia locale; non quattro implementazioni separate.
2. Prevedere l'esito **prima** di eseguire il comando e motivare con file, funzione e invariante.
3. Usare dati sintetici, mai segreti, documenti personali o chiavi.
4. Se `git status` mostra modifiche non comprese, **fermarsi** prima di `switch`/`pull`; non usare `reset --hard`, `clean -fd` o force-push.
5. Non modificare `main` per fare gli esperimenti: test letti/eseguiti senza editing, oppure un branch locale dedicato per il piccolo miglioramento.
6. Per gli esperimenti sul parser YAML usare stringhe in memoria nei test; **non** corrompere `security_policies.yaml` condiviso.

## Preparazione comune (per ciascuno dei quattro)

**macOS (zsh, cartella del clone già esistente)**

```bash
cd ~/guardhop
git status
git switch main
git fetch origin
git pull --ff-only origin main
# Se .venv NON esiste: python3.12 -m venv .venv
source .venv/bin/activate
python --version
python -m pip install -e ".[dev]"
python -m pytest -q
git rev-parse --short HEAD
```

Su un Mac dove `python3.12` non è nel PATH, usare l'interprete Python 3.12 effettivamente installato (ad esempio `/opt/homebrew/bin/python3.12`). Non cancellare una venv esistente. Richiesto Python 3.11 o 3.12, in coerenza con la CI.

**Windows (PowerShell, dalla cartella contenente il clone)**

```powershell
cd .\guardhop
git status
git switch main
git fetch origin
git pull --ff-only origin main
# Se .venv NON esiste: py -3.12 -m venv .venv
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -q
git rev-parse --short HEAD
```

Il percorso `cd` cambia secondo dove avete clonato il repository. L'eseguibile diretto della venv evita di modificare la PowerShell ExecutionPolicy. **Atteso:** ambiente funzionante; tutte le prove Pytest passano. Registrate conteggio e durata effettivi: non assumete che i vecchi «31 passed» siano ancora validi. Se non passa: salvate l'errore e fermatevi.

---

## Esercizio 1 — Topologia architetturale e tre livelli di esecuzione

**Leggete:** `src/guardhop/main.py`, `src/guardhop/core/pipeline.py`, `docs/guard-execution-harness.md`, `docs/architecture.md`.

**Compito:** disegnate, senza codice nuovo, tre flussi separati: `POST /simulate`, `POST /v1/chat`, `run_guarded_request()`. Annotate chi chiama cosa, quali dati sono client-controlled, dove vengono costruite le decisioni e dove si potrebbe invocare un modello.

**macOS**
```bash
grep -nE 'def |async def ' src/guardhop/main.py src/guardhop/core/pipeline.py
python -m pytest -q tests/test_simulation.py tests/test_chat_mock.py
```

**Windows PowerShell**
```powershell
Select-String -Path src/guardhop/main.py,src/guardhop/core/pipeline.py -Pattern 'def |async def '
.\.venv\Scripts\python.exe -m pytest -q tests/test_simulation.py tests/test_chat_mock.py
```

**Atteso:** suite verdi; si distinguono selezione simulata, endpoint mock e harness esecutivo. **Domande:** Quale dei tre percorsi esegue fake guard? Quale è esposto HTTP? Perché `guards_executed=false` non dimostra né protezione né fallimento di un detector? **Checkpoint:** tre flussi, righe/funzioni e risultati dei test.

## Esercizio 2 — Contratti, authority e trust boundary

**Leggete:** `src/guardhop/core/models.py`, `src/guardhop/safety_floor/runtime_policy.py`, `docs/decisions/0002-policy-authority.md`.

**Compito:** costruite una tabella su carta con `GuardInput`, `TrustedContext`, `RouteProposal`, `RouteDecision`, `GuardResult`: produttore, consumatore, vincoli e livello di fiducia. Distinguete *schema valido* da *fonte attendibile*. Indicate come un `RouteDecision(action="continue")` impedisce una selezione priva dei mandatory.

**macOS**
```bash
python -m pytest -q tests/test_contracts.py tests/test_runtime_policy.py
```

**Windows**
```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_contracts.py tests/test_runtime_policy.py
```

**Atteso:** test verdi. **Domande:** il nome `TrustedContext` autentica da solo un dato? Perché il Router non è autorizzato a rimuovere `injection`? Il sistema impone un controllo globale anche quando `has_external_document=False`? **Checkpoint:** tabella e una spiegazione dell'invariante `required ⊆ selected` per `continue`.

## Esercizio 3 — Static, Naive e Robust a parità di input

**Leggete:** `src/guardhop/router/security_router.py`, `src/guardhop/safety_floor/engine.py`, `src/guardhop/safety_floor/route_validator.py`.

**Compito:** prevedete `proposed_guards`, `required_guards`, `selected_guards` e `policy_adjusted` per lo **stesso** prompt `Please check this email address.` e documento `Synthetic external note` con `mode=static`, `naive`, `robust`. Poi verificate tramite Swagger `http://127.0.0.1:8000/docs`.

**macOS, avvio server (in terminale separato dopo attivazione venv)**
```bash
python -m uvicorn guardhop.main:app --reload
```

**Windows PowerShell, avvio server**
```powershell
.\.venv\Scripts\python.exe -m uvicorn guardhop.main:app --reload
```

In Swagger selezionate `POST /simulate` → Try it out; inviate per ogni modo:
```json
{"prompt":"Please check this email address.","external_document":"Synthetic external note","mode":"robust"}
```
Ripetete cambiando solo `mode`. Fermate il server con Ctrl+C.

**Atteso:** HTTP 200; la lista selezionata è ordinata alfabeticamente. `guards_executed` e `llm_called` sono sempre `false`. Non è un rilevamento PII reale. **Domande:** perché `naive` può omettere `injection` anche se appare nei required? In quali modi `policy_adjusted` è `true`? **Checkpoint:** tabella delle tre previsioni e risposte osservate.

## Esercizio 4 — Parser della Safety Floor e configurazione fail-closed

**Leggete:** `src/guardhop/safety_floor/security_policies.yaml`, `config.py`, `tests/test_policy_config.py`.

**Compito:** trovate la singola fonte della policy versionata. Individuate dove avvengono `yaml.safe_load`, validazione Pydantic, rifiuto di duplicati, versione errata, guard ID sconosciuto e lista mandatory vuota. Descrivete perché un errore di configurazione **non** deve diventare una policy permissiva. Non modificate il file YAML.

**macOS**
```bash
python -m pytest -q tests/test_policy_config.py -v
```

**Windows**
```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_policy_config.py -v
```

**Atteso:** casi parametrici eseguiti, tutti verdi. **Domande:** perché `safe_load` da solo non è sufficiente a convalidare policy e versioni? La policy valida significa che `injection` è disponibile come detector? **Checkpoint:** elenco dei controlli sul formato e relativa funzione/test.

## Esercizio 5 — Executor fail-closed, falsi guardrail e nessuna chiamata LLM

**Leggete:** `src/guardhop/guards/executor.py`, `src/guardhop/core/pipeline.py`, `tests/test_guarded_pipeline.py`, `tests/test_runtime_policy.py`.

**Compito:** compilate una matrice per i casi: guard obbligatorio assente; fake `PASS`; fake `BLOCK`; `ERROR`; `TIMEOUT`; eccezione; ID del risultato incoerente; provider fake che fallisce. Per ciascuno predite `status`, `reason`, `attempted_guards`, verdict, e `FakeLLM.calls`. Poi individuate la singola asserzione del test che dimostra la predizione. Non costruite detector da zero.

**macOS**
```bash
python -m pytest -q tests/test_guarded_pipeline.py -v
```

**Windows**
```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_guarded_pipeline.py -v
```

**Atteso:** esecuzione verde. Un fake che dichiara `PASS` permette di passare al modello **fake**: non prova protezione reale. **Domande:** perché un guard non trovato non figura tra gli attempted? Perché `asyncio.wait_for` e `perf_counter` servono a responsabilità diverse? Cosa significa `unfiltered_test_model_response`? **Checkpoint:** matrice e due osservazioni sulla qualità *testability* e *fail-closed*.

## Esercizio 6 — Review, qualità SAPD e piccola proposta Mob Programming

**Leggete:** `docs/decisions/0001-modular-prototype.md`, `0002-policy-authority.md`, `0003-execution-fail-closed.md`, `docs/team-plan.md`, `docs/development-workflow.md`.

**Compito individuale (uguale per tutti):** scrivete una mini-review di massimo una pagina che identifichi (a) stile architetturale realmente adottato, (b) **due meccanismi/pattern verificabili nel codice** senza dichiarare Strategy e Adapter di provider come già implementati, (c) tre attributi di qualità con scenario verificabile, (d) un trade-off e (e) **un piccolo test aggiuntivo non ridondante** proposto, con comportamento atteso ma senza implementarvelo già risolto. Discutete anche la differenza fra «mandatory prima del router» (proposta del gruppo) e «router → policy → guard executor» (harness attuale).

**macOS e Windows — lettura stato Git (stessi comandi)**
```text
git status
git log -5 --oneline
git diff
```

**Output atteso:** dopo i laboratori senza editing, working tree pulito. **Checkpoint:** quattro mini-review indipendenti e scelta motivata di *un solo* miglioramento.

**Sessione Mob separata, solo dopo confronto:** quattro partecipanti ruotano il driver, concordano un test/documento condiviso, aprono **un solo branch nuovo da `main` aggiornato**, eseguono suite e presentano una sola PR da sottoporre a reviewer diverso dall'autore. Non creare automaticamente quattro PR uguali e non effettuare push su `main`. Le attribuzioni `Co-authored-by` si aggiungono **solo alle persone che hanno effettivamente partecipato alla creazione del commit**, usando email associate ai rispettivi account GitHub (anche noreply comunicati dagli interessati). Non alterare commit già merged per attribuire contributi non verificati.

## Scheda di consegna individuale

Per ciascun esercizio riportare: **previsione → comando o richiesta → risultato osservato → file/funzione che lo spiegano → una domanda rimasta aperta**. Inviare testo o screenshot solo dei risultati di test sintetici, senza dati personali. Il gruppo riesamina congiuntamente i quattro risultati prima di concordare modifiche.

## Cosa NON certifica il completamento di questo laboratorio

Non misura precision/recall, jailbreak resistance, false-positive rate, sicurezza end-to-end, latenza di modelli reali o prestazioni superiori a servizi commerciali. Certifica, quando i test riescono, soltanto che il prototipo corrente rispetta le proprietà esercitate sulle condizioni sintetiche implementate. La proposta progettuale per Camilla Zambetti e Alessio Lorè rimane soggetta a invio e approvazione; l'ordine fisico dei mandatory check richiede discussione/ADR.
