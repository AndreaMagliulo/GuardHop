# Coordinamento tecnico

Per le prime fasi di GuardHop il referente principale per codice, integrazione
e manutenzione della repository è l'account GitHub `AndreaMagliulo`.
Il metodo di lavoro scelto resta il Mob Programming: tutte e quattro le persone
partecipano alla progettazione, al codice e ai test, alternandosi alla tastiera.

Il referente tecnico prepara la sessione, controlla i contratti tra i moduli,
si assicura che i test siano ripetibili e coordina le Pull Request. Non significa
che debba scrivere ogni riga o che il suo controllo sostituisca la review degli altri.

## Regole del repository

- `main` deve contenere solo modifiche controllate e testate.
- Si crea un branch per ogni attività, non un branch personale permanente.
- Ogni attività parte da una GitHub Issue.
- Ogni Pull Request richiede i test automatici verdi e, per quanto possibile,
  almeno un controllo umano da parte di un altro membro del gruppo.
- Se una PR modifica le interfacce di `core/models.py`, si concorda il cambiamento
  insieme prima di adeguare gli altri moduli.
- Nessuno deve fare push forzati su `main` o caricare chiavi API.
- Le proposte di codice generate con strumenti AI vengono lette, capite
  e testate come qualsiasi altro contributo.

## Check prima del merge

1. Aprire la PR e leggere il diff, non solo il riepilogo.
2. Controllare gli esiti GitHub Actions per Python e Docker.
3. Verificare che il codice non salti i guardrail obbligatori.
4. Controllare eventuali dipendenze esterne, segreti e modifiche all'API.
5. Aggiornare issue e documentazione quando il cambiamento è completo.

## Prime attività

1. Usare la [Issue #9](../issues/9) per la prima sessione comune.
2. Implementare `/v1/chat` **come mock** su un nuovo branch da `main`.
3. Mantenere `/simulate` funzionante e testato.
4. Integrare Safety Floor ed Executor reali solo dopo aver concordato
   comportamento su blocchi, errori e timeout.
5. Valutare Ollama e Gemini dopo che il flusso dei controlli è verificabile.

## Sicurezza delle credenziali

Nessuna credenziale deve essere salvata nel repository. Usare variabili
d'ambiente locali o un gestore di segreti appropriato. `.env.example`
deve contenere soltanto nomi di variabili e valori di esempio non sensibili.

## Limiti della configurazione GitHub

Le regole di revisione e il divieto di push su `main` sono **convenzioni di
gruppo** finché non è stata configurata una protezione del branch. Non devono
essere descritti come controlli tecnicamente imposti da GitHub.

La repository privata al momento non dispone di un ruleset configurato tramite
l'integrazione. La disponibilità della funzione dipende anche dal piano GitHub;
un abbonamento ChatGPT Enterprise non modifica il piano GitHub.
