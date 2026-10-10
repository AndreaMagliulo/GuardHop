# Sviluppo in parallelo

Lavoriamo in quattro sullo stesso repository. `main` resta la versione stabile;
per ogni attività apriamo un branch breve e una Pull Request. I nomi qui sotto
indicano le prime aree di lavoro, **non** quattro branch personali permanenti.

## Ordine di partenza

1. Rivedere e unire la PR sull'organizzazione delle cartelle e la PR #6
   sui contratti dei componenti. Non sovrascrivere i nuovi contratti con
   classi duplicate.
2. Ciascuno si assegna una Issue e apre o usa il branch dell'attività.
3. Si sviluppano in parallelo i moduli isolati; i file condivisi
   (`main.py`, `core/models.py`, `core/pipeline.py`, `pyproject.toml`,
   `compose.yaml`) vengono modificati solo dopo aver concordato le interfacce.
4. Le integrazioni arrivano in Pull Request piccole, con test, una review
   di un altro componente e GitHub Actions verdi.

## Quattro aree iniziali

| Area / branch iniziale | File principali | Prima consegna |
| --- | --- | --- |
| Gateway - `feat/gateway-llm` | `main.py`, `core/pipeline.py`, `llm/` | Client mock + adapter Ollama dietro un'interfaccia, senza saltare i controlli |
| Router - `feat/risk-router` | `router/` | Risk scoring riproducibile e proposta di route, senza autorizzazione delle eccezioni |
| Guardrail / policy - `feat/guards-policy` | `guards/`, `safety_floor/` | Un guard reale e test per errori e timeout dei controlli obbligatori |
| Attacchi / valutazione - `test/attack-evaluation` | `evaluation/`, `tests/`, `docs/evaluation.md` | Dataset etichettato e runner comparativo per tre baseline |

La ownership è una proposta: assegnate le Issue ai nomi GitHub dopo aver
concordato le responsabilità. `docs/` e i test generali sono responsabilità comune.

## Come evitare conflitti

- Prima di lavorare: `git switch main`, `git pull`, poi create il branch del task.
- Mentre la PR di organizzazione è aperta, gli eventuali branch iniziali creati
  dalla sua versione sono da considerare **provvisori**: non provate a unirli
  direttamente su `main` finché la struttura non è stata approvata.
- Dopo l'approvazione della struttura, aggiornate i branch rispetto a `main`
  prima delle PR funzionali; in caso di squash merge chiedete supporto per
  riallinearli, invece di fare force-push indiscriminati.
- Mai committare token, documenti personali o risultati non riproducibili.
- Ogni PR indica: Issue collegata, modifiche, test eseguiti, eventuale impatto
  sul routing e sul modello di fiducia.

## Vincoli da rispettare

L'ordine valido in produzione sarà: **route proposta -> validazione policy ->
esecuzione dei guardrail -> eventuale chiamata LLM -> controllo output**.
Un controllo selezionato non risulta "eseguito" finché non è completato. Il
fallimento di un controllo obbligatorio richiede blocco o fallback esplicitamente
autorizzato; la pipeline più completa non è automaticamente una garanzia di sicurezza.

Attualmente l'API `/simulate` mostra solo la selezione dei controlli. La
presenza di un documento è fornita dal chiamante e **non** prova la sua
provenienza; l'applicazione reale dovrà attribuire metadati attendibili.

## Checkpoint della prima settimana

- Test eseguibili su due computer e con Docker.
- Una decisione di route mostrata con proposta, controlli richiesti e scelta finale.
- Interfaccia `SecurityGuard` condivisa e approvata prima di collegare i detector.
- Dataset sintetico iniziale e confronto static/naive/robust, indicato come
  simulazione finché i controlli non sono reali.
