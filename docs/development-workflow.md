# Workflow di sviluppo - Mob Programming

Per la prima fase di GuardHop lavoriamo insieme sullo stesso task: uno scrive il codice,
gli altri seguono progettazione, controlli di sicurezza e test. Il driver cambia
regolarmente. Questa e una scelta di lavoro del gruppo, non un requisito di SAPD.

L'obiettivo e condividere le decisioni architetturali e limitare gli errori di
integrazione. Lavorare sempre insieme non garantisce automaticamente che tutti
conoscano ogni dettaglio: servono rotazione dei ruoli e verifiche individuali.

## Prima di cominciare a sviluppare

1. Le PR #7 (struttura) e #6 (contratti) sono state integrate in `main`.
2. Fare `git pull origin main` e controllare che `python -m pytest` passi.
3. Le definizioni Pydantic condivise sono in `src/guardhop/core/models.py`.
   Non duplicare `RouteDecision` o `GuardResult` nei singoli moduli.
4. Creare **un branch nuovo per la sessione** partendo da `main`
   aggiornato. Il primo task comune è la Issue #9.

I branch `feat/gateway-llm`, `feat/risk-router` e
`test/attack-evaluation` erano stati creati per un'organizzazione parallela.
Non usarli per i nuovi task Mob, perche partono da versioni precedenti.

**Il branch `feat/guards-policy` contiene invece un commit di un collega.**
Non cancellarlo, non forzarlo e non sovrascriverlo. La proposta di
`security_policies.yaml` viene completata nel branch separato
`feat/safety-floor-yaml-integration`, mantenendo il commit originale
nella storia Git. Richiedere una review al collega prima del merge.

## Regole pratiche per ogni sessione

- Una GitHub Issue con risultato atteso e criteri di completamento.
- Un branch condiviso di durata breve, per esempio
  `feat/step-01-api-contracts`; **nessun commit diretto su `main`**.
- Un driver alla tastiera per circa 15-20 minuti; gli altri sono navigator
  e si occupano a turno di architettura, sicurezza, test e documentazione.
- A ogni cambio driver: riassunto di cosa e stato fatto e del test successivo.
- Una sola persona esegue push sul branch alla volta, per evitare conflitti.
- Chiudere la sessione con test locali e una Pull Request piccola.
- Prima del merge: controllo del diff, revisione di un compagno e CI verde.
- Dopo il merge: nuovo branch dal `main` aggiornato, non riutilizzare quello
  della fase precedente.

Si puo affiancare lavoro individuale breve su letture, esempi di test o
documentazione, ma le interfacce comuni e le decisioni architetturali si
concordano durante la sessione di gruppo.

### Co-autori dei commit

Il driver puo usare i trailer GitHub `Co-authored-by:` **soltanto per chi ha
realmente contribuito al commit**, usando indirizzi associati al rispettivo
account (eventualmente l'indirizzo GitHub `noreply`). Non serve aggiungere
automaticamente tre co-autori a ogni commit. La rotazione dei driver rende
comunque visibili i contributi.

Esempio di sintassi, con dati da sostituire:

```bash
git commit -m "feat: define request contracts" \
  -m "Co-authored-by: Nome Cognome <email-associata-a-github>"
```

## Primo incontro di sviluppo (circa 90 minuti)

| Tempo | Attivita | Risultato |
| --- | --- | --- |
| 0-15 min | Verifica del branch `main`, test e contratti condivisi | Un'unica base condivisa |
| 15-35 min | Definizione schemi di richiesta e risposta | Schemi tipizzati e test |
| 35-60 min | Endpoint `/v1/chat` **solo mock** | Risposta chiaramente simulata |
| 60-75 min | Test Pytest, `/simulate` e avvio Docker | Nessuna regressione |
| 75-90 min | Aggiornamento README e apertura PR | Cambiamenti revisionabili |

Se l'unione delle PR occupa piu tempo, e preferibile rimandare l'endpoint
piuttosto che saltare la revisione delle interfacce. L'attuale `/simulate`
deve continuare a funzionare.

## Regole tecniche non negoziabili

- Il Router suggerisce controlli; la policy indipendente decide quelli
  obbligatori. Il validator e in `safety_floor/`, non in `router/`.
- Le informazioni attendibili sul documento devono arrivare dall'integrazione
  server-side; parole chiave dentro un testo non ne stabiliscono la provenienza.
- Il validator approva la route **prima** dei guardrail. Un controllo pianificato
  non e un controllo eseguito.
- Un guard obbligatorio in errore o timeout non passa: blocco o alternativa
  espressamente autorizzata, realmente disponibile ed eseguita.
- L'LLM non viene chiamato prima del superamento dei controlli necessari.
- Fino all'integrazione di guardrail reali, `/simulate` e gli eventuali nuovi
  endpoint mock devono dichiarare esplicitamente di non fornire protezione.
- Il logging distingue route proposta, route autorizzata, esiti di esecuzione
  e rifiuti prodotti dall'eventuale provider LLM.
- Niente chiavi API o dati personali reali nei commit.

Per le fasi tecniche vedere [piano delle tappe](team-plan.md).
