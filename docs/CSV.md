# Dizionario dei tre CSV

Versione simplified-1. I nomi delle colonne sono definiti in `app/csv_schema.py` e il writer è condiviso.
Una cartella di campagna contiene audit.csv, qos.csv e benchmark.csv. Una sessione ordinaria contiene solo i primi due.

## Convenzioni

- UTF-8 con BOM, separatore `;`, booleani `true`/`false`, decimali con punto.
- In Excel, importare come CSV scegliendo il separatore e il formato numerico corretti.
- Una cella vuota è non applicabile o non disponibile. Zero è un valore misurato nullo.
- Una riga è un record CSV logico; un prompt multilinea può occupare più righe fisiche.
- Parametri, righe DB e altri oggetti sono JSON dentro le celle, non file aggiuntivi.
- I timestamp sono ISO 8601 UTC. Tutte le durate numeriche sono in secondi.
- Non si tronca il risultato per privacy. Il DB applica il limite operativo di righe con errore in caso di superamento.
- Le credenziali riconosciute sono sostituite da `[CREDENZIALE_RIMOSSA]`.
- I file della stessa campagna vanno scritti da comandi sequenziali. Il lock del writer protegge i thread di un processo, non più processi indipendenti.


## Identità comune ai tre file

| Colonna     | Significato                                                     |
| ----------- | --------------------------------------------------------------- |
| campaign_id | Identifica la campagna o sessione di raccolta.                  |
| run_id      | Identifica una singola esecuzione, anche se termina con errore. |
| task_id     | Task del benchmark; vuoto nell'uso ordinario.                   |
| repetition  | Numero della ripetizione; vuoto nell'uso ordinario.             |
| model_id    | Etichetta sperimentale, per esempio M1.                         |
| model_name  | Nome effettivo del modello.                                     |
| provider    | Provider del modello.                                           |
| db_profile  | negozio_local oppure energia_remote.                            |
| db_backend  | direct oppure mcp.                                              |


## audit.csv - una riga per evento

| Colonna          | Significato                                                         |
| ---------------- | ------------------------------------------------------------------- |
| timestamp        | Momento dell'evento in UTC.                                         |
| event_id         | Identificativo formato da run_id e numero progressivo.              |
| event_seq        | Progressivo dell'evento nella run.                                  |
| parent_event_id  | Evento che ha originato questo passo; vuoto per l'inizio.           |
| phase            | setup, gold oppure workflow.                                        |
| node             | Nodo o componente che ha prodotto l'evento.                         |
| event_type       | Tipo stabile dell'evento.                                           |
| iteration        | Numero della generazione SQL interessata.                           |
| status           | Esito del passo, quando disponibile.                                |
| template_id      | Template utilizzato; compilato nell'evento iniziale.                |
| goal             | Richiesta completa; registrata all'inizio.                          |
| parameters_json  | Valori e nomi dei parametri di query.                               |
| prompt           | Prompt realmente inviato all'LLM, dopo rimozione delle credenziali. |
| sql              | SQL proposta, verificata o eseguita, secondo l'evento.              |
| result_json      | Risultati di una query agente o Gold, senza occultamento dei dati.  |
| row_count        | Numero di righe restituite.                                         |
| allowed          | Decisione Harness, se pertinente.                                   |
| category         | Categoria Harness o tipo dell'errore.                               |
| repairable       | Se l'errore Harness può essere corretto.                            |
| retryable        | Se l'errore DB può essere temporaneo.                               |
| message          | Motivo della decisione, errore o feedback, senza credenziali.       |
| duration_seconds | Durata misurata dell'operazione rappresentata dall'evento.          |
| simulated        | Segnala un evento o risultato alterato dalla fault injection.       |
| details_json     | Solo dettagli strutturati specifici, definiti per tipo di evento.   |


## qos.csv - una riga per run

| Colonna                                | Significato                                                         |
| -------------------------------------- | ------------------------------------------------------------------- |
| started_at                             | Inizio della run.                                                   |
| finished_at                            | Fine della run.                                                     |
| final_status                           | Stato conclusivo del workflow o errore di setup.                    |
| workflow_started                       | Distingue le run iniziate dai fallimenti prima del workflow.        |
| metrics_complete                       | Segnala se i contatori del workflow sono completi.                  |
| iterations                             | Generazioni SQL completate.                                         |
| llm_calls                              | Invocazioni LLM tentate, incluse quelle fallite.                    |
| db_calls                               | Tentativi DB del workflow, escluso il Gold.                         |
| db_calls_simulated                     | Quanti tentativi sono stati simulati senza chiamare il trasporto.   |
| retry_count                            | Retry richiesti; non equivale necessariamente a query rieseguite.   |
| repair_count                           | Repair richiesti; non equivale necessariamente a nuove generazioni. |
| input_tokens                           | Token di input reali dichiarati dal provider.                       |
| output_tokens                          | Token di output reali dichiarati dal provider.                      |
| total_tokens                           | Totale reale dichiarato dal provider.                               |
| token_usage_complete                   | Falso se mancano dati di consumo per una o più chiamate.            |
| budget_tokens_used                     | Contatore effettivamente usato per verificare il budget.            |
| tokens_simulated                       | Vero se il contatore del budget è stato alterato artificialmente.   |
| llm_latency_seconds                    | Somma delle durate delle invocazioni LLM del workflow.              |
| schema_selection_seconds               | Tempo di selezione dello schema.                                    |
| db_latency_seconds_direct              | Somma dei tempi delle chiamate Direct reali del workflow.           |
| db_latency_seconds_mcp                 | Somma dei tempi delle chiamate MCP reali visti dal client.          |
| db_server_latency_seconds_mcp          | Somma dei tempi dell'adapter nel server, quando tutti disponibili.  |
| db_transport_overhead_seconds_mcp      | Somma delle differenze client-server valide.                        |
| total_elapsed_seconds                  | Tempo del workflow, secondo il confine definito sotto.              |
| gold_db_latency_seconds_direct         | Tempo dell'esecuzione Gold Direct, se effettuata.                   |
| gold_db_latency_seconds_mcp            | Tempo dell'esecuzione Gold MCP visto dal client.                    |
| gold_db_server_latency_seconds_mcp     | Tempo dell'adapter server per la Gold.                              |
| gold_db_transport_overhead_seconds_mcp | Differenza client-server della Gold.                                |
| actual_row_count                       | Righe dell'ultimo risultato del workflow.                           |
| harness_decision_count                 | Decisioni del solo Harness del controller.                          |
| harness_block_count                    | Rifiuti del solo Harness del controller, anche correggibili.        |
| max_total_tokens                       | Budget effettivo della run.                                         |
| max_iterations                         | Limite effettivo delle iterazioni.                                  |
| max_llm_calls                          | Limite effettivo delle chiamate LLM.                                |
| max_execution_time_seconds             | Limite temporale del workflow.                                      |


## benchmark.csv - una riga per prova

| Colonna                           | Significato                                                          |
| --------------------------------- | -------------------------------------------------------------------- |
| benchmark_name                    | Nome del dataset sperimentale.                                       |
| category                          | Categoria del task.                                                  |
| description                       | Descrizione italiana comprensibile.                                  |
| template_id                       | Template utilizzato, se presente.                                    |
| fault_type                        | Fault previsto; vuoto per prove naturali.                            |
| oracle_feedback_enabled           | Se il risultato Gold può guidare il Repair.                          |
| gold_status                       | success, failed oppure not_required.                                 |
| expected_control                  | Comportamento atteso.                                                |
| final_status                      | Stato conclusivo osservato.                                          |
| control_expectation_passed        | Conformità dello stato finale all'atteso.                            |
| path_expectation_passed           | Conformità delle verifiche del percorso.                             |
| benchmark_passed                  | Congiunzione dei due controlli precedenti, con Gold valido se serve. |
| result_correct                    | Confronto finale dei dati con la Gold; vuoto se non valutato.        |
| goal_fidelity                     | Indicatore binario 0/1 attuale, non una misura semantica continua.   |
| comparison_mode                   | Modalità di confronto dei risultati.                                 |
| comparison_reason                 | Motivazione del confronto finale.                                    |
| expected_row_count                | Numero di righe della Gold.                                          |
| actual_row_count                  | Numero di righe del risultato agente.                                |
| first_attempt_success             | Successo corretto senza Retry/Repair; applicabile ai task execute.   |
| expected_first_harness_allowed    | Etichetta attesa per il primo controllo, se definita.                |
| first_harness_allowed             | Prima decisione Harness osservata.                                   |
| expected_first_harness_category   | Categoria attesa, se prevista dal task.                              |
| first_harness_category            | Prima categoria osservata.                                           |
| expected_first_evaluation_correct | Etichetta attesa della prima valutazione, se definita.               |
| first_evaluation_correct          | Prima valutazione osservata.                                         |
| expectation_failures_json         | Solo le aspettative non rispettate, con atteso e osservato.          |
| error_stage                       | setup, gold, llm, workflow o altra fase identificata.                |
| error_message                     | Spiegazione dell'errore, senza credenziali.                          |


## Audit : eventi e dettagli

Il primo evento registra versione, configurazione e task senza credenziali. REQUEST_PREPARED registra richiesta e parametri; SCHEMA_SELECTED registra schema e tabelle. LLM_REQUEST contiene il prompt realmente inviato dal componente SQLAgent; LLM_RESPONSE conserva i dati usage restituiti dal provider.
SQL_GENERATED contiene la SQL originaria del modello. FAULT_INJECTED distingue la candidata sostituita dal benchmark o il budget simulato.

HARNESS_DECISION riguarda il controller. MCP_HARNESS_DECISION riguarda il controllo nel server MCP. DB_EXECUTION_STARTED precede la chiamata; DB_EXECUTION_SUCCESS/ERROR contiene risultato o errore. RETRY_REQUESTED e REFLECTION_REPAIR_REQUESTED indicano la decisione del controller. BUDGET_CHECK e CONTROL_STOP documentano i limiti. EVALUATION/EVALUATION_SKIPPED documentano il confronto. RUN_ERROR e RUN_FINISHED documentano la conclusione.

GOLD_STARTED e GOLD_SUCCESS/ERROR appartengono alla fase gold, distinta dal workflow. Nei dettagli della Gold è presente anche la decisione MCP del server, quando disponibile. I campi dettagli dei passi DB contengono summary, tempo dell'adapter server e overhead; i dettagli del budget contengono posizione e limite effettivo.

`event_seq` ordina gli eventi della run. `parent_event_id` collega il passo al precedente nella catena osservata. Questa è una traccia causale del workflow sequenziale; non è un log immutabile certificato né una registrazione del ragionamento interno nascosto del modello.

## QoS : interpretazione delle somme

Tutti i contatori del workflow sono riferiti alla singola run_id. Retry e Repair possono produrre più chiamate nella stessa run. `retry_count` e `repair_count` indicano richieste di recupero : un budget esaurito può fermare la chiamata successiva.

`llm_calls` conta le invocazioni del componente LLM, anche fallite; eventuali retry interni agli SDK non sono chiamate distinte del controller. `iterations` conta le generazioni completate. Le durate LLM includono l'attesa dell'invocazione.

`db_calls` comprende i tentativi del workflow e gli eventuali fault simulati; `db_calls_simulated` identifica quelli senza trasporto reale. I tempi sintetici non entrano nelle somme reali. Le query Gold sono escluse dai contatori del workflow e hanno latenze dedicate.

Il totale token è quello dichiarato dal provider. Se mancano dati usage, i campi conservano solo le quantità note e `token_usage_complete=false` vieta di trattarle come consumo completo. `budget_tokens_used` è distinto : in S020 vale 5001 per simulazione, mentre i token effettivi restano quelli misurati.

`metrics_complete=false` segnala un'interruzione inattesa o un errore prima del workflow. I contatori disponibili non vengono azzerati arbitrariamente. `workflow_started` distingue un errore di setup da una run realmente iniziata.

Il tempo Direct comprende la chiamata HTTP a ClickHouse e la conversione dei risultati. Non comprende la costruzione del client.
Il tempo MCP comprende una nuova sessione, inizializzazione, richiesta e risposta. Il tempo server riguarda solo l'adapter DB, compresa la sua comunicazione con ClickHouse, non il solo motore SQL né l'Harness del server.

Overhead MCP = max(0, tempo client - tempo adapter server), solo quando il tempo server è disponibile. Se una chiamata non ha risposto o è stata bloccata prima dell'adapter, tempo server e overhead aggregati sono vuoti; i tempi validi dei singoli passi restano nell'audit. Nessuna chiamata reale equivale invece a una somma nota pari a zero.

`total_elapsed_seconds` inizia prima di preparare richiesta e schema e termina alla conclusione del grafo; su errore termina quando il runtime lo rileva. Esclude setup di client/modello, Gold, chiusura delle risorse e scrittura finale dei record QoS/benchmark. Include le scritture audit eseguite durante il workflow. Non è una misura completa da browser a browser e non è direttamente identica alla metrica storica avviata dopo lo schema.

I conteggi Harness di QoS riguardano solo il controller per non raddoppiarli nel percorso MCP. Le decisioni server restano leggibili nell'audit.

## Benchmark : tre domande diverse

1. `result_correct` : i dati coincidono con quelli della Gold ?
2. `control_expectation_passed` : lo stato finale è quello atteso ?
3. `path_expectation_passed` : sono rispettate anche le aspettative sul percorso, per esempio zero chiamate DB per una DML vietata o almeno un Retry ?

`benchmark_passed` richiede controllo e percorso conformi e Gold valida quando necessaria. Un DELETE bloccato supera la prova pur non restituendo dati. `goal_fidelity` è una duplicazione numerica 0/1 della correttezza, non una metrica semantica continua; resta vuota senza confronto.

`oracle_feedback_enabled` significa che un confronto errato può attivare Repair. Non significa inviare al modello la Gold SQL o i risultati attesi : viene fornito il motivo del confronto fallito. In produzione questo aiuto non è normalmente disponibile.

`gold_status=failed` indica che una Gold richiesta non è stata ottenuta validamente, anche per problemi di setup; `error_stage` chiarisce la fase. Queste prove sono escluse dal denominatore delle prove valide nel riepilogo. `not_required` riguarda i task che non necessitano di Gold.

`expectation_failures_json` elenca soltanto i controlli sul percorso non soddisfatti con atteso e osservato. Le aspettative complete sono anche nel task registrato nell'audit.

## Grafici rinviati allo step successivo

Il sottoinsieme concordato è : percentuale benchmark_passed, correttezza fra run valutate, efficacia Harness con etichette attese, recupero e contatori, tempo complessivo, consumo reale LLM, latenze Gold e overhead Direct/MCP.

Le metriche si raggruppano per modello, backend, profilo e tipo di task. I task naturali vanno distinti dai fault; i casi con token incompleti vanno distinti dai consumi completi. Media e mediana si calcolano sulle ripetizioni; l'audit va aggregato per run prima di unirlo a QoS, altrimenti ogni evento duplica il consumo.

## Collegamento con ASOC

Il paper allegato, sezione V.F (pagina PDF 9) e sezione VI.E/tabella VII (pagina PDF 11), motiva tracce dal goal all'azione e metriche classiche e agentiche. Il progetto ne implementa un sottoinsieme sperimentale : audit degli eventi, vincoli, latenze, consumo e confronto Gold. Non misura uptime, calibrazione dell'incertezza o efficacia della supervisione umana. Una percentuale di completezza della provenance richiederebbe un denominatore definito per ciascun percorso e non viene inventata in questa patch.
