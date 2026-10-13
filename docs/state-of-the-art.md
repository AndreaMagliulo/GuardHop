# GuardHop - Stato dell'arte

Routing adattivo dei guardrail e sicurezza delle decisioni di selezione

Politecnico di Bari  |  Software Architecture and Pattern Design  |  A.A. 2026/2027

## Sintesi

Le applicazioni basate su modelli linguistici di grandi dimensioni (LLM) utilizzano controlli sugli input e sugli output per limitare comportamenti indesiderati. Eseguire tutti i controlli per ogni richiesta può aumentare la latenza e il consumo di risorse; selezionarli in modo adattivo introduce però il rischio di una scelta errata, anche quando l’input è stato costruito appositamente per influenzare il router. Questa relazione analizza i lavori più pertinenti su guardrail, routing, attacchi alle decisioni di instradamento e policy di sicurezza. Su questa base viene delineata l’ipotesi di ricerca di GuardHop e un primo piano di valutazione.

## 1. Oggetto della ricerca e metodo

La ricerca riguarda la sicurezza a runtime di applicazioni LLM, con attenzione a come vengono scelti i controlli da eseguire. Occorre distinguere tre casi: routing tra modelli di generazione con costi e capacità differenti; scelta tra guardrail di dimensioni diverse che eseguono lo stesso tipo di classificazione; scelta tra controlli di sicurezza con funzioni differenti, ad esempio prompt injection, privacy e contenuti dannosi. GuardHop si concentra sull'ultimo caso. Gli altri due sono utili come riferimenti, ma i risultati non possono essere trasferiti automaticamente.

Sono stati presi in esame diciannove lavori [1–19], organizzati in base al problema affrontato e al ruolo che possono avere nell’architettura proposta. La rassegna è selettiva, non una revisione sistematica esaustiva. I risultati riportati dai diversi articoli non sono direttamente confrontabili quando cambiano dataset, attaccante, modelli utilizzati o definizione di sicurezza. Nel confronto distinguiamo quindi risultati sperimentali degli autori, proprietà dimostrate sotto ipotesi specifiche e aspetti ancora da verificare per GuardHop.

## 2. Guardrail e sicurezza a runtime

### 2.1 Difesa multilivello e separazione dei contesti

Shamsujjoha et al. propongono il modello Swiss Cheese come tassonomia e architettura di riferimento per la protezione di agenti basati su foundation model [1]. La tesi centrale è che un singolo punto di controllo non copra adeguatamente i rischi introdotti da input, piani, strumenti e risultati intermedi. Il contributo è soprattutto architetturale: individua dimensioni di progetto e possibili collocazioni dei guardrail lungo il ciclo operativo. Non fornisce, da solo, una politica misurata di selezione per singola richiesta, né dimostra la resistenza avversaria del componente incaricato di decidere quali controlli eseguire.

StruQ affronta invece una minaccia specifica: la prompt injection nei dati meno attendibili dell’applicazione [2]. Gli autori separano formalmente istruzioni e dati attraverso un’interfaccia strutturata e un modello addestrato a seguire soltanto il canale delle istruzioni. La distinzione tra contenuto applicativo fidato e materiale esterno non fidato è direttamente rilevante per il modello di minaccia di GuardHop. StruQ, però, non studia la scelta dinamica tra guardrail; richiede inoltre un’architettura e un modello compatibili con la propria rappresentazione strutturata.

### 2.2 Controlli flessibili e adattamento nel tempo

DynaGuard introduce un modello di moderazione che valuta testi alla luce di policy espresse in linguaggio naturale, insieme al benchmark DynaBench [3]. La flessibilità riguarda il criterio di verifica applicato dal modello: non coincide con il routing tra controlli diversi. LS-Guard adatta invece la difesa alle vulnerabilità del modello LLM protetto, mediante una fase di profiling e un classificatore con esperti multi-LoRA specifici del modello [4]. In entrambi i casi l’adattività agisce principalmente all’interno del guardrail, non nell’integrità del percorso di controllo scelto da un gateway.

AdaptiveGuard affronta il problema delle jailbreak non viste durante l’addestramento, trattandole come input fuori distribuzione e aggiornando progressivamente la difesa [5]. L’approccio è importante perché mostra che un guardrail statico può degradare con la comparsa di nuovi attacchi. Il lavoro, tuttavia, non dimostra che un router di guardrail resista a input costruiti per far omettere un controllo. Per GuardHop questi contributi aiutano a scegliere detector e strategie di evoluzione, ma non sostituiscono l’analisi dell’orchestrazione.

## 3. Selezione adattiva dei controlli di sicurezza

### 3.1 RouteGuard: il precedente più vicino

RouteGuard è il lavoro più vicino all'idea di selezionare guardrail specializzati in funzione del tipo di rischio [6]. Gli autori introducono GUARDZOO, un benchmark con 32.460 esempi e 15 categorie di rischio. Secondo i dati riportati, il 35,17% degli esempi non sicuri presenta più categorie contemporaneamente. Questo giustifica una selezione multi-etichetta: la stessa richiesta può richiedere più controlli. RouteGuard usa un router per individuare gli esperti pertinenti, con la possibilità di non attivarne alcuno quando l'input è valutato come sicuro. Nei benchmark considerati dagli autori, il sistema ottiene risultati migliori rispetto ai confronti proposti.

RouteGuard dimostra che il routing verso guardrail specializzati è già un problema affrontato in letteratura. Questa parte, da sola, non può quindi essere presentata come una novità di GuardHop. Resta invece da esaminare, per il nostro scenario, che cosa succede se un attaccante cerca di modificare la route scelta e se una policy indipendente riesce a impedire l'omissione dei controlli obbligatori. Il paper non fornisce una valutazione completa di questo preciso scenario d'attacco.

### 3.2 SafeRoute: efficienza della selezione

SafeRoute addestra un router che sceglie tra un guardrail più piccolo e uno più grande in base alla difficoltà della richiesta [7]. L'obiettivo è ridurre il costo mantenendo una buona accuratezza nello stesso compito di classificazione di sicurezza. Non si tratta quindi di scegliere un insieme di guardrail con responsabilità differenti. Il metodo richiede anche dati rappresentativi per imparare quando affidarsi al modello meno costoso.

SafeRoute mostra che non è necessario usare sempre il controllo più costoso per ottenere buone prestazioni sul compito considerato. Tuttavia, l’accuratezza osservata su richieste ordinarie non prova la resistenza a input costruiti per manipolare il router. In GuardHop un’eventuale soglia di confidenza avrà senso soltanto se valutata e, quando possibile, calibrata su dati separati da quelli usati per scegliere la soglia. Anche un errore ad alta confidenza rimane possibile.

## 4. Il router come superficie di attacco

### 4.1 Vulnerabilità e attacchi alla selezione dei modelli

Kassem et al. mostrano, tramite il benchmark DSC, che router progettati per scegliere il modello generatore più adatto possono prendere decisioni fragili rispetto alla tipologia di richiesta: nello studio, alcuni input di jailbreak vengono inoltrati a modelli meno forti [8]. L’osservazione è rilevante per la sicurezza, ma riguarda il percorso verso modelli di generazione, non direttamente la scelta dei guardrail da eseguire.

RerouteGuard studia in modo diretto gli attacchi che alterano le decisioni dei router per LLM [9]. Gli autori distinguono aumento dei costi, peggioramento della qualità e safety bypass; mostrano che trigger anteposti a una query possono cambiare il modello selezionato e propongono un detector per identificarli. Il lavoro riporta risultati elevati sugli attacchi valutati, ma anche una riduzione dell’efficacia in test adattivi con maggiore conoscenza del difensore. Non è quindi corretto trasferire automaticamente le percentuali ottenute a un router che seleziona guardrail eterogenei.

Route to Rome Attack (R²A) considera un obiettivo differente: orientare un router verso modelli di generazione più costosi mediante suffissi adversariali [10]. L’attacco è studiato anche in contesto black-box, attraverso router surrogati e ottimizzazione dei suffissi; non richiede di conoscere i gradienti del router bersaglio. Questa evidenza rende ragionevole studiare un analogo effetto di aumento dei costi quando vengono selezionati troppi guardrail. Non dimostra però che un suffisso di R²A possa rimuovere i controlli di un gateway di sicurezza.

### 4.2 Under-routing e over-routing: due obiettivi diversi

Trasponendo questi risultati al nostro scenario, distinguiamo due effetti da misurare. Nell’under-routing l’attaccante cerca di far escludere un controllo che, in base a una classificazione indipendente del caso, sarebbe necessario. Nell’over-routing cerca invece di attivare controlli aggiuntivi o fallback costosi su richieste che non li richiedono. Il primo riguarda l’integrità della protezione, il secondo la disponibilità e l’efficienza. Gli attacchi discussi in [8–10] rendono plausibile questa distinzione, ma non costituiscono una dimostrazione sperimentale su GuardHop.

### 4.3 Osservabilità delle difese dal punto di vista dell’attaccante

Peering Behind the Shield analizza la possibilità di identificare i guardrail presenti dietro un'interfaccia black-box tramite richieste costruite per riconoscerli [19]. Questo risultato suggerisce che GuardHop non dovrebbe dipendere dalla segretezza della propria configurazione. Nella valutazione occorrerà decidere quali informazioni mostrare al client e quali tenere nei log interni. Il paper non valuta direttamente il nostro scenario di routing.

## 5. Policy indipendenti, garanzie locali e controllo runtime

### 5.1 Governed APA: vincoli deterministici alla decisione

Governed Agentic Process Automation propone un meccanismo a quattro stadi per vincolare decisioni LLM entro un insieme chiuso di azioni, con input validati, livello minimo di escalation imposto da policy e fallback deterministico [11]. Nel caso di studio sull’onboarding, valutato su 166 profili (43 sensibili), il controllo impedisce che la decisione finale scenda sotto la soglia di approvazione umana prescritta. Il risultato stabilisce un precedente importante: separare la proposta di un modello dalla decisione che può essere effettivamente eseguita non è, di per sé, una novità.

La proprietà dimostrata dagli autori di Governed APA è locale e condizionata: presuppone input strutturati attendibili, policy corrette e un insieme chiuso di azioni. Non comprende prompt injection, manomissione dell’input o sicurezza dell’intero workflow. Per GuardHop una regola deterministica può impedire che la route pianificata ometta un controllo dichiarato obbligatorio; una seconda verifica deve accertare che quel controllo sia stato davvero eseguito e che non sia fallito. Neppure questo assicura che il detector riconosca ogni attacco.

### 5.2 Garanzie statistiche e loro ambito

Conformal LLM Routing with Distribution-Free Safety Guarantees propone una soglia di selezione calibrata con una garanzia probabilistica sul tasso di perdita di qualità quando si invia una richiesta a un modello più economico [12]. La garanzia richiede ipotesi di scambiabilità tra dati di calibrazione e di test e opera su una definizione di “safety” legata alla correttezza del modello piccolo rispetto a quello grande. Non è una garanzia contro prompt injection, fuga di dati o manipolazione adversarial del router. Il lavoro è utile per ragionare su soglie, rischio misurabile e ipotesi statistiche, purché non se ne trasferiscano impropriamente le conclusioni alla sicurezza dei contenuti.

### 5.3 Adattamento e controllo di sistemi agentici

Huang et al. discutono architetture di cyber-resilience basate su osservazione, feedback e apprendimento per rinforzo [13]. Jalalvand et al. propongono invece Learning to Defer with Human Feedback (L2DHF) per assegnare la priorità agli alert di un Security Operations Center, usando decisioni validate dagli analisti e un meccanismo di deferral appreso [14]. L’archivio delle decisioni validate e il feedback umano sono spunti interessanti, ma il problema studiato è la priorità degli alert SOC, non la selezione di guardrail davanti a un LLM. Analogamente, il survey di Ndichu et al. riguarda lo screening degli alert [15]. Non abbiamo elementi per considerare L2DHF, un agente DRL o un archivio AVAR componenti già necessari al prototipo di GuardHop.

Altri studi mostrano che il controllo a runtime degli agenti è già un filone di ricerca attivo. AGrail costruisce verifiche adattive per applicazioni agentiche [16]; SafeAgent controlla lo stato e le decisioni di workflow agentici [17]; Safety Sidecar inserisce un livello esterno di monitoraggio e intervento [18]. Non sarebbe quindi corretto presentare come originale, senza ulteriori confronti, il solo uso di un controller esterno o di guardrail dinamici. Il contributo eventuale di GuardHop va formulato rispetto al routing di controlli eterogenei sotto attacco e verificato con un protocollo riproducibile.

## 6. Sintesi critica della letteratura

I lavori analizzati affrontano problemi collegati, ma non identici. La tabella riassume il contributo di ciascun filone e ciò che rimane fuori dalle valutazioni riportate. Un limite indicato nella tabella non significa che un lavoro non possa essere esteso: significa soltanto che quel risultato specifico non è stato dimostrato nell'articolo citato.

| Filone / lavoro | Contributo documentato | Limite rilevante per GuardHop |
| --- | --- | --- |
| Swiss Cheese [1]; StruQ [2] | Architettura multilivello; separazione delle istruzioni dai dati. | Non valutano attacchi alla selezione dei guardrail. |
| DynaGuard [3]; LS-Guard [4]; AdaptiveGuard [5] | Controlli dinamici per policy, modelli protetti o nuove jailbreak. | L’adattamento riguarda soprattutto il detector, non la route. |
| RouteGuard [6] | Smistamento multi-dominio verso esperti di sicurezza specializzati. | Non fornisce una misura completa dell’under-routing adversarial con policy indipendente. |
| SafeRoute [7] | Selezione tra due guardrail con costi e capacità differenti. | Compito di classificazione omogeneo; non seleziona controlli di sicurezza eterogenei. |
| Router-LLMs [8]; RerouteGuard [9]; R²A [10] | Fragilità e manipolazione della scelta fra modelli generatori. | Oggetto instradato diverso: modello di generazione anziché insieme di controlli. |
| Governed APA [11] | Vincoli deterministici e fallback sulla decisione. | Garanzia locale con input e policy fidati; non difesa generale dalla prompt injection. |
| Conformal Routing [12] | Limite probabilistico su errori di qualità del routing. | La “safety” misurata non coincide con la sicurezza dei contenuti. |
| AGrail / SafeAgent / Sidecar [16–18] | Controllo/adattamento runtime per workflow agentici. | Non equivalgono a una valutazione comparativa identica del routing fra guardrail in questo scenario. |

L’assenza di un sistema identico a GuardHop negli studi considerati non dimostra che un sistema simile non esista. Prima della consegna finale sarà necessario aggiornare il confronto anche rispetto a framework e prodotti già disponibili.

## 7. Posizionamento possibile di GuardHop

Per GuardHop proponiamo di confrontare un gateway nel quale un router suggerisce i controlli da eseguire e un modulo di policy separato decide se la proposta è ammissibile. La domanda di ricerca è se questa separazione riduca l’omissione dei controlli richiesti durante tentativi di manipolazione del router, mantenendo un vantaggio di costo o latenza rispetto a una pipeline statica. Si tratta, al momento, di un’ipotesi architetturale: la sua utilità deve ancora essere verificata sperimentalmente.

Il caso d’uso iniziale più controllabile è un servizio LLM di analisi e riassunto di documenti, anche provenienti da fonti esterne. La superficie di attacco comprende testo della richiesta e contenuti dei documenti non fidati; non comprende, nell’MVP, l’accesso al codice del gateway o la modifica delle policy server-side. La provenienza di un documento deve essere stabilita dall’integrazione applicativa, non da un’asserzione presente nel testo inviato dall’utente. Questa distinzione determina quali vincoli possano essere imposti deterministicamente.

Occorre distinguere tre livelli: la route proposta, la route approvata dalla policy e i controlli realmente eseguiti. Se una policy impone un controllo a tutti i documenti esterni, il gateway può impedire che il router lo ometta solo se la provenienza è stabilita da una componente attendibile. Il testo del documento non può dichiararsi autonomamente affidabile. Il controllo obbligatorio, anche quando viene eseguito correttamente, può non riconoscere un attacco; inoltre un classificatore può sbagliare con confidenza elevata. Il livello minimo garantibile dalle regole riguarda dunque la conformità della route alle policy note, non la sicurezza complessiva dell’applicazione.

### 7.1 Collocazione del controllo e adattamento

Il validatore deve operare prima dell’esecuzione dei guardrail e prima dell’inoltro al modello generativo: controllare la route solo dopo l’esecuzione non impedirebbe l’omissione. I vincoli minimi della policy possono essere definiti in fase iniziale, mentre il router decide quali verifiche ulteriori aggiungere. L’esecutore deve registrare se ogni controllo selezionato ha prodotto un esito, un blocco oppure un errore. Se un controllo obbligatorio non è disponibile, il comportamento predefinito dovrebbe essere il blocco o un fallback esplicitamente previsto, non il proseguimento silenzioso.

L’architettura si può descrivere attraverso le fasi Monitor, Analyze, Plan, Execute e Knowledge del modello MAPE-K: raccolta della telemetria, stima dei rischi, proposta di route, esecuzione verificata e conservazione di policy e risultati. Questa corrispondenza è utile per SAPD, ma non basta per affermare che il gateway sia già self-adaptive: un sistema che modifica soltanto i controlli selezionati per singola richiesta non implementa necessariamente un ciclo di apprendimento o riconfigurazione autonomo delle policy.

## 8. Protocollo di valutazione suggerito

Le tre configurazioni dovranno usare gli stessi input, gli stessi guardrail e lo stesso LLM finale, quando presente. Nella baseline statica vengono eseguiti tutti i controlli; in quella adattiva semplice decide il router; in quella robusta una policy indipendente verifica la proposta e decide se aggiungere controlli, bloccare o attivare un fallback. I test dovranno separare errori del router, errori dei guardrail e rifiuti prodotti dall’LLM finale. Non sarebbe corretto attribuire al gateway la protezione fornita autonomamente dal provider.

Il dataset dovrebbe contenere richieste innocue, contenuti esterni, input rischiosi e varianti adversariali comparabili. Per ogni caso va stabilito, prima della valutazione e indipendentemente dal router, quali controlli sarebbero richiesti e perché. L’under-routing si verifica quando la route selezionata omette uno di questi controlli; non basta che due varianti producano route differenti. Serviranno anche test con proposte deliberatamente errate, per verificare l’applicazione delle policy indipendentemente dalla qualità del classificatore.

Le prestazioni devono essere misurate su richieste con distribuzioni dichiarate, distinguendo casi normali e attacchi. Non si può applicare a un gateway LLM una frequenza prefissata degli attacchi ricavata dai SOC. Riporteremo latenza end-to-end (almeno mediana e p95), numero e durata dei guardrail realmente eseguiti, errori, false escalation ed esiti del modello finale. Le misure di routing vanno mantenute separate dall’efficacia di rilevamento e dai rifiuti del modello generativo.

| Dimensione | Indicatore | Come interpretarlo |
| --- | --- | --- |
| Integrità della route | Frequenza di under-routing; controlli obbligatori mancanti. | Misura l’errore di selezione rispetto a requisiti etichettati indipendentemente. |
| Robustezza all’attacco | Successo di manipolazioni su coppie originali/adversariali. | Misura il degrado del routing imputabile alla variante avversaria. |
| Sicurezza effettiva | Rilevamento, false positive, bypass end-to-end. | Richiede detector realmente eseguiti; non è deducibile dalla sola route. |
| Efficienza | Guardrail effettivamente eseguiti, latenza p50/p95, costo/richiesta. | Mostra il prezzo della protezione e i risparmi rispetto alla baseline statica. |
| Affidabilità | Timeout, guardrail mancanti, fallback e motivi di blocco. | Verifica che un errore di esecuzione non venga interpretato come controllo superato. |

Per un primo prototipo sono sufficienti due o tre tipi di controllo (ad esempio prompt injection, dati sensibili e contenuti dannosi), un router e un’interfaccia comune verso il modello generativo. FastAPI, Docker, Hugging Face e il sistema scelto per l’inferenza sono strumenti di implementazione, non contributi scientifici. Il primo obiettivo sperimentale rimane il confronto controllato tra le tre strategie di routing.

## 9. Scelte per l’ambiente sperimentale

L’inferenza del modello generativo è un servizio distinto dal router e dai controlli di sicurezza. Per questo conviene prevedere un adattatore sostituibile: gli esperimenti sul routing possono essere eseguiti anche con un modello simulato, mentre i test end-to-end useranno una singola configurazione di LLM mantenuta costante tra le baseline. Le opzioni più pratiche sono riassunte di seguito.

| Soluzione | Vantaggi per il progetto | Aspetti da controllare |
| --- | --- | --- |
| Ollama con modello locale | Esecuzione sul computer o su una macchina del gruppo, senza dipendere da una API esterna. Scelta e versione del modello sotto controllo. | Prestazioni e memoria dipendono dall’hardware; quantizzazione e carico modificano la latenza. Ollama è il runtime, non il modello. [T1] |
| Gemini API | Integrazione rapida senza ospitare il modello. Utile per una dimostrazione end-to-end. | Filtri del provider, limiti d’uso, costi e latenza di rete possono influire sui risultati. I blocchi del provider non vanno attribuiti a GuardHop. [T2] |
| vLLM (opzionale) | Servizio di inferenza per modelli open-weight, adatto a carichi più strutturati e a esperimenti di throughput. | Configurazione e requisiti hardware più impegnativi; non necessario per il primo prototipo. [T3] |

Per l’MVP la scelta preferibile è usare Ollama con un modello piccolo, se l’hardware disponibile lo consente, e conservare Gemini API come opzione di confronto o demo. I detector possono essere provati separatamente tramite modelli Hugging Face: il modello protetto e i modelli usati come guardrail non sono necessariamente gli stessi. L’impiego di un modello locale non implica assenza di filtri o garanzie di sicurezza particolari; anche questi aspetti vanno verificati sul modello concreto scelto.

Per rendere riproducibili le misure indicheremo nome e versione del modello, configurazione di generazione, hardware, quantizzazione, lunghezza degli input, timeout e presenza di eventuali filtri esterni. L’inferenza locale evita alcuni fattori legati al provider, ma non elimina la variabilità delle prestazioni; viceversa, con Gemini sarà necessario tenere conto anche dei possibili rifiuti del servizio e delle policy d’uso. Lo scopo non è confrontare la qualità assoluta di Gemini e di un modello locale, ma isolare l’effetto delle scelte di routing.

## 10. Conclusioni

I contributi principali dei lavori esaminati sono complementari ma non completamente sovrapponibili: RouteGuard seleziona esperti di sicurezza [6]; SafeRoute riduce il costo di un compito di classificazione [7]; RerouteGuard e R²A analizzano la manipolazione del routing tra modelli generativi [9, 10]; Governed APA mostra come imporre un vincolo minimo a decisioni apprese [11]. DynaGuard, LS-Guard e AdaptiveGuard migliorano l’adattabilità dei singoli controlli, ma non risolvono automaticamente il problema dell’integrità della route [3–5].

GuardHop può quindi essere impostato come una valutazione architetturale della scelta di controlli diversi sotto tentativi di manipolazione, con enforcement separato e gestione esplicita dei fallimenti. Prima di sostenere che la soluzione sia più efficace o efficiente, dovremo dimostrarlo con test, costi e risultati misurati. Nessuna delle scelte architetturali esaminate consente di dichiarare l’azzeramento degli attacchi o una sicurezza assoluta.

## Riferimenti bibliografici

I riferimenti sono riportati con l’anno e la sede di pubblicazione quando disponibili. I lavori non ancora pubblicati in atti o riviste sono indicati come preprint.

[1] Shamsujjoha, M.; Lu, Q.; Zhao, D.; Zhu, L. (2025). Swiss Cheese Model for AI Safety: A Taxonomy and Reference Architecture for Multi-Layered Guardrails of Foundation Model Based Agents. IEEE ICSA 2025, pp. 37–48.  [Fonte](https://doi.org/10.1109/ICSA65012.2025.00014)

[2] Chen, S.; Piet, J.; Sitawarin, C.; Wagner, D. (2025). StruQ: Defending Against Prompt Injection with Structured Queries. 34th USENIX Security Symposium, pp. 2383–2400.  [Fonte](https://www.usenix.org/conference/usenixsecurity25/presentation/chen-sizhe)

[3] Hoover, M. et al. (2026). DynaGuard: A Dynamic Guardian Model with User-Defined Policies. International Conference on Learning Representations (ICLR 2026).  [Fonte](https://proceedings.iclr.cc/paper_files/paper/2026/hash/8d2aad53fa148791ffd004a7c9cce5ad-Abstract-Conference.html)

[4] Liang, J.; Liao, L. (2026). LS-Guard: Adaptive Safety Guardrails Tailored to Individual LLMs. Findings of ACL 2026, pp. 19759–19772.  [Fonte](https://aclanthology.org/2026.findings-acl.989/)

[5] Yang, R.; Fu, M.; Tantithamthavorn, C.; Arora, C.; Gulmammadova, G.; Chua, J. (2025). AdaptiveGuard: Towards Adaptive Runtime Safety for LLM-Powered Software. IEEE/ACM ASE 2025, pp. 3381–3391.  [Fonte](https://arxiv.org/abs/2509.16861)

[6] Mo, W. J. et al. (2026). Triaging Threats to Specialized Guardrails (RouteGuard). Preprint, arXiv:2605.30693.  [Fonte](https://arxiv.org/abs/2605.30693)

[7] Lee, S. et al. (2025). SafeRoute: Adaptive Model Selection for Efficient and Accurate Safety Guardrails in Large Language Models. Findings of ACL 2025, pp. 2053–2069.  [Fonte](https://aclanthology.org/2025.findings-acl.105/)

[8] Kassem, A. M.; Schölkopf, B.; Jin, Z. (2026). How Robust Are Router-LLMs? Analysis of the Fragility of LLM Routing Capabilities. EACL 2026, pp. 7496–7507.  [Fonte](https://aclanthology.org/2026.eacl-long.351/)

[9] Zhang, W. et al. (2026). RerouteGuard: Understanding and Mitigating Adversarial Risks for LLM Routing. Preprint, arXiv:2601.21380.  [Fonte](https://arxiv.org/abs/2601.21380)

[10] Tang, H.; Yan, Y.; Lu, J.; Liu, H.; Dai, E. (2026). Route to Rome Attack: Directing LLM Routers to Expensive Models via Adversarial Suffix Optimization. ACL 2026, pp. 44333–44347.  [Fonte](https://aclanthology.org/2026.acl-long.2051/)

[11] Pacella, M.; Papadia, G.; Giliberti, V. (2026). Governed Agentic Process Automation: A Floor-Safety Guarantee for Compliance-Critical LLM Routing. Algorithms, 19(8), 627.  [Fonte](https://doi.org/10.3390/a19080627)

[12] Uddin, I.; Bauer, A. (2026). Conformal LLM Routing with Distribution-Free Safety Guarantees. ACL Student Research Workshop 2026, pp. 791–799.  [Fonte](https://aclanthology.org/2026.acl-srw.70/)

[13] Huang, Y.; Huang, L.; Zhu, Q. (2021). Reinforcement Learning for Feedback-Enabled Cyber Resilience. Preprint, arXiv:2107.00783.  [Fonte](https://arxiv.org/abs/2107.00783)

[14] Jalalvand, F.; Chhetri, M. B.; Nepal, S.; Paris, C. (2025). Adaptive Alert Prioritisation in Security Operations Centres via Learning to Defer with Human Feedback. Preprint, arXiv:2506.18462.  [Fonte](https://arxiv.org/abs/2506.18462)

[15] Ndichu, S.; Ban, T.; Ozawa, S.; Takahashi, T.; Inoue, D. (2026). AI-Driven Security Alert Screening and Alert Fatigue Mitigation in Security Operations Centers: A Survey. Preprint, arXiv:2605.08316.  [Fonte](https://arxiv.org/abs/2605.08316)

[16] Luo, W. et al. (2025). AGrail: A Lifelong Agent Guardrail with Effective and Adaptive Safety Detection. ACL 2025, pp. 8104–8139.  [Fonte](https://aclanthology.org/2025.acl-long.399/)

[17] Liu, H.; Ilyushin, E.; Ni, J.; Zhu, M. (2026). SafeAgent: A Runtime Protection Architecture for Agentic Systems. Preprint, arXiv:2604.17562.  [Fonte](https://arxiv.org/abs/2604.17562)

[18] Bin, W. et al. (2026). Safety Sidecar: Reflection-Driven Runtime Control for Safer Agents. Findings of ACL 2026, pp. 30842–30856.  [Fonte](https://aclanthology.org/2026.findings-acl.1542/)

[19] Yang, Z.; Wu, Y.; Wen, R.; Backes, M.; Zhang, Y. (2026). Peering Behind the Shield: Guardrail Identification in Large Language Models. Findings of ACL 2026, pp. 11663–11676.  [Fonte](https://aclanthology.org/2026.findings-acl.566/)

### Documentazione tecnica

[T1] Ollama, API Introduction, https://docs.ollama.com/api/introduction (consultato il 10/10/2026).

[T2] Google AI for Developers, Gemini API - Safety settings, https://ai.google.dev/gemini-api/docs/safety-settings (consultato il 10/10/2026).

[T3] vLLM, OpenAI-Compatible Server, https://docs.vllm.ai/en/latest/serving/openai_compatible_server/ (consultato il 10/10/2026).

[T4] Hugging Face, Transformers - Pipelines, https://huggingface.co/docs/transformers/main_classes/pipelines (consultato il 10/10/2026).