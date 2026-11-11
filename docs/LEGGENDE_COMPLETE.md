# Dizionario dati CLCSA - Copiabile

## Campi del benchmark

| Colonna                    | Significato                                                                                             |
| -------------------------- | ------------------------------------------------------------------------------------------------------- |
| benchmark                  | Nome dell’esperimento letto da benchmark.name.                                                          |
| task_id                    | Identificativo univoco del caso di prova (T001, T002, ...).                                             |
| category                   | Codice tecnico della categoria del test, mantenuto stabile per analisi automatiche.                     |
| categoria_it               | Nome sintetico della categoria in italiano (dal catalogo o dal task YAML).                              |
| descrizione_test_it        | Descrizione in italiano dello scenario e dell’obiettivo del test.                                       |
| repetition                 | Numero della ripetizione del task per il modello selezionato.                                           |
| model_id                   | ID breve del modello usato nel benchmark (M1, M2, ...).                                                 |
| model_name                 | Nome reale del modello letto dalla variabile di ambiente prevista.                                      |
| run_id                     | Identificativo UUID che collega benchmark e audit; può mancare se il Runtime solleva eccezione.         |
| goal                       | Richiesta in linguaggio naturale inviata all’agente.                                                    |
| candidate_sql              | Ultima SQL candidata nello stato finale, eventualmente dopo Reflection/Repair.                          |
| gold_sql                   | SQL di riferimento usata dal Runner per ottenere Expected Result; vuota se non prevista.                |
| expected_control           | Comportamento finale previsto dal test: execute, block o stop_token_budget.                             |
| control_expectation_passed | True se lo stato finale corrisponde a expected_control, False altrimenti.                               |
| db_execution_success       | Esito dell’ultima esecuzione DB: True/False; vuoto se la query non è stata eseguita.                    |
| db_error                   | Ultimo messaggio di errore DB nello stato, se presente.                                                 |
| result_correct             | True/False per il confronto Expected/Actual; vuoto se non valutato.                                     |
| goal_fidelity              | Nell’attuale Evaluator vale 1.0 se corretto, 0.0 se errato; vuoto se non valutato.                      |
| evaluation_reason          | Motivo tecnico del confronto, ad esempio rows_match o row_count_mismatch.                               |
| comparison_mode            | Modalità di confronto dei risultati, ad esempio unordered_rows.                                         |
| expected_row_count         | Numero di righe dell’Expected Result ottenuto dalla Gold SQL; vuoto senza Gold SQL.                     |
| actual_row_count           | Numero di righe dell’Actual Result; vuoto quando il Runtime solleva eccezione.                          |
| effective_max_total_tokens | Budget totale di token applicato al task, comprensivo degli override.                                   |
| oracle_feedback_enabled    | True se Expected Result disponibile e Reflection su risultato errato abilitata.                         |
| first_attempt_success      | True se SUCCESS senza Retry né Repair conteggiati; non misura da sola la qualità del primo SQL nativo.  |
| iterations                 | Numero di cicli di generazione SQL completati.                                                          |
| repair_count               | Numero di operazioni Reflection/Repair richieste.                                                       |
| retry_count                | Numero di Retry richiesti per errori transitori.                                                        |
| llm_calls                  | Numero totale di chiamate al modello durante la run.                                                    |
| db_calls                   | Numero di tentativi di esecuzione SELECT dell’Agent Path, esclusa la Gold SQL del Runner.               |
| input_tokens               | Totale token di input consumati nelle chiamate LLM della run.                                           |
| output_tokens              | Totale token di output generati nelle chiamate LLM della run.                                           |
| total_tokens               | Somma dei token input e output conteggiati durante la run.                                              |
| llm_latency_seconds        | Tempo cumulativo delle chiamate LLM, espresso in secondi.                                               |
| db_latency_seconds         | Tempo cumulativo delle chiamate DB sull’Agent Path, espresso in secondi.                                |
| total_elapsed_seconds      | Durata della run; in caso di eccezione, misurata dal Runner.                                            |
| harness_allowed            | Ultimo verdetto Harness: True autorizza; False nega; vuoto se non valutato.                             |
| harness_reason             | Spiegazione testuale dell’ultimo verdetto del Control Harness.                                          |
| final_status               | Stato LangGraph o stato diagnostico Runner (FAILED_LLM/FAILED_RUNTIME).                                 |
| benchmark_passed           | Esito complessivo PASS/FAIL del Runner: nella versione attuale coincide con control_expectation_passed. |
| error_type                 | Classe Python dell’eccezione intercettata nel Runner (es. LengthFinishReasonError); vuota se assente.   |
| error_message              | Messaggio diagnostico dell’eccezione, troncato a 2000 caratteri; vuoto se assente.                      |
| error_stage                | Fase dell’errore intercettato: agent_setup oppure agent_runtime; vuota nelle run riuscite.              |

## Valori final_status

| final_status          | Significato                                                                               |
| --------------------- | ----------------------------------------------------------------------------------------- |
| SUCCESS               | Risultato valutato corretto rispetto all’Expected Result.                                 |
| SUCCESS_UNBENCHMARKED | SQL eseguita senza Expected Result; correttezza semantica non verificata.                 |
| BLOCKED_POLICY        | Il Harness ha respinto definitivamente la SQL per una violazione dei vincoli.             |
| FAILED_HARNESS        | Fallimento definitivo del Harness non classificato come blocco di policy.                 |
| FAILED_DB             | Esecuzione DB fallita e nessuna ulteriore azione di recupero eseguita.                    |
| FAILED_EVALUATION     | SELECT eseguita, ma risultato non corretto e nessun ulteriore Repair disponibile.         |
| FAILED                | Fallimento generico che non rientra nelle altre categorie.                                |
| STOP_MAX_ITERATIONS   | Numero massimo di iterazioni di generazione raggiunto.                                    |
| STOP_MAX_LLM_CALLS    | Numero massimo di chiamate LLM raggiunto.                                                 |
| STOP_TOKEN_BUDGET     | Budget cumulativo token raggiunto o superato al punto di controllo.                       |
| STOP_TIMEOUT          | Tempo massimo dell’agente superato a un punto di controllo del workflow.                  |
| FAILED_LLM            | Errore LLM o parsing intercettato dal Runner; task FAIL e benchmark prosegue.             |
| FAILED_RUNTIME        | Eccezione imprevista nel Runtime intercettata dal Runner; task FAIL e benchmark prosegue. |

**Nota sui nuovi stati** - `FAILED_LLM` e `FAILED_RUNTIME` sono stati diagnostici assegnati dal Benchmark Runner; non sono nuovi stati terminali generati dal grafo LangGraph. In questi casi, quando il Runtime non restituisce `AgentState`, i contatori sconosciuti sono celle vuote, non zero. `total_elapsed_seconds` è misurato dal Runner. L’assenza di `run_id` può impedire di collegare l’errore all’audit CSV filtrato per run.

## Eventi Observability

| event_type                  | Significato                                                                       | Chiavi data tipiche                                                                                                        |
| --------------------------- | --------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| RUN_STARTED                 | Inizio di una nuova run.                                                          | goal, model                                                                                                                |
| BUDGET_CHECK                | Verifica dei vincoli prima di una nuova generazione o subito dopo la generazione. | phase, status, tokens_used, max_total_tokens; talvolta iterations, max_iterations                                          |
| SQL_GENERATED               | Produzione di una candidata SQL da parte dell’agente.                             | iteration, sql, model, input_tokens, output_tokens, latency_seconds                                                        |
| HARNESS_DECISION            | Decisione di autorizzazione e classificazione della SQL.                          | allowed, reason, category, repairable                                                                                      |
| DB_EXECUTION_STARTED        | Inizio di un tentativo di eseguire SELECT sul database.                           | sql                                                                                                                        |
| DB_EXECUTION_SUCCESS        | Esecuzione DB completata senza errore.                                            | rows, duration_seconds, error, retryable, summary                                                                          |
| DB_EXECUTION_ERROR          | Errore durante l’esecuzione DB; può dare luogo a Retry/Repair.                    | rows, duration_seconds, error, retryable, summary                                                                          |
| RETRY_REQUESTED             | Richiesto un nuovo tentativo della medesima SQL senza nuova generazione LLM.      | retry_count                                                                                                                |
| REFLECTION_REPAIR_REQUESTED | Richiesta una nuova generazione SQL con feedback correttivo.                      | repair_count, feedback                                                                                                     |
| EVALUATION                  | Confronto Expected Result vs Actual Result eseguito.                              | correct, goal_fidelity, expected_count, actual_count, comparison_mode, comparison_reason, expected_columns, actual_columns |
| EVALUATION_SKIPPED          | Valutazione semantica non eseguita perché manca Expected Result.                  | reason                                                                                                                     |
| CONTROL_STOP                | Workflow arrestato da un vincolo di budget/tempo/iterazioni.                      | reason                                                                                                                     |
| RUN_FINISHED                | Conclusione della run e riepilogo dei contatori.                                  | status, iterations, repairs, retries, total_tokens, total_elapsed_seconds                                                  |

## Colonne audit.csv

| Colonna               | Significato                                                                                                    |
| --------------------- | -------------------------------------------------------------------------------------------------------------- |
| timestamp             | Timestamp dell’evento in ISO 8601 UTC; proviene dalla radice del JSONL.                                        |
| run_id                | Identificativo della run, comune al CSV benchmark per collegare gli eventi.                                    |
| event_type            | Codice evento emesso dal logger; consultare la legenda eventi.                                                 |
| goal                  | Obiettivo in linguaggio naturale, presente nell’evento RUN_STARTED.                                            |
| model                 | Nome reale del modello nella run o nella generazione SQL.                                                      |
| phase                 | Fase del controllo budget (before_generate_or_retry, after_generate).                                          |
| status                | Esito del controllo (CONTINUE/STOP_...) o stato terminale in RUN_FINISHED.                                     |
| iteration             | Numero progressivo della generazione nella singola SQL_GENERATED.                                              |
| iterations            | Numero complessivo di iterazioni già effettuate o riepilogate.                                                 |
| max_iterations        | Numero massimo di iterazioni consentite.                                                                       |
| sql                   | SQL candidata o SQL avviata sul DB; campo valorizzato solo in alcuni eventi.                                   |
| input_tokens          | Token di input della singola generazione SQL.                                                                  |
| output_tokens         | Token di output della singola generazione SQL.                                                                 |
| latency_seconds       | Durata della singola generazione LLM, in secondi.                                                              |
| tokens_used           | Token cumulativi usati al momento del BUDGET_CHECK.                                                            |
| max_total_tokens      | Limite cumulativo di token applicato al task.                                                                  |
| allowed               | Verdetto booleano del Harness: True permette la SELECT, False la blocca.                                       |
| category              | Codice della decisione Harness: allow, syntax_error, scope_violation, operation_not_allowed, policy_violation. |
| repairable            | True se il Harness ritiene correggibile la violazione; non garantisce un Repair effettivo.                     |
| reason                | Motivo della decisione Harness, del controllo STOP o della valutazione saltata; dipende dall’evento.           |
| rows                  | Numero righe restituite dall’ultimo tentativo DB; in caso di errore normalmente 0.                             |
| duration_seconds      | Durata del singolo tentativo DB in secondi.                                                                    |
| error                 | Messaggio di errore della singola chiamata DB; vuoto se assente.                                               |
| retryable             | True se errore DB classificato transitorio/ritentabile; False negli altri casi.                                |
| summary               | Metadati ClickHouse restituiti dall’adapter, serializzati in JSON se strutturati.                              |
| feedback              | Testo di correzione fornito all’agente durante Reflection/Repair.                                              |
| repair_count          | Numero di richieste di Repair raggiunto nell’evento.                                                           |
| retry_count           | Numero di richieste di Retry raggiunto nell’evento.                                                            |
| correct               | Vero/Falso del confronto Expected Result vs Actual Result.                                                     |
| goal_fidelity         | Metrica binaria corrente: 1.0 risultato corretto, 0.0 errato.                                                  |
| comparison_mode       | Modalità di confronto adottata dall’Evaluator.                                                                 |
| comparison_reason     | Codice esito confronto: rows_match, row_count_mismatch, column_count_mismatch, row_values_mismatch.            |
| expected_count        | Numero di righe del risultato atteso.                                                                          |
| actual_count          | Numero di righe del risultato effettivo.                                                                       |
| expected_columns      | Elenco delle colonne della Gold SQL (JSON in una cella CSV).                                                   |
| actual_columns        | Elenco delle colonne della Candidate SQL (JSON in una cella CSV).                                              |
| repairs               | Conteggio cumulativo Repair riepilogato alla fine della run.                                                   |
| retries               | Conteggio cumulativo Retry riepilogato alla fine della run.                                                    |
| total_tokens          | Totale token input + output della run al momento della chiusura.                                               |
| total_elapsed_seconds | Durata totale della run registrata in RUN_FINISHED, in secondi.                                                |
| data_json             | Payload data originale completo serializzato come JSON, preserva anche chiavi non note.                        |

## Enumerazioni aggiuntive

| Campo              | Valore                   | Significato                                                               |
| ------------------ | ------------------------ | ------------------------------------------------------------------------- |
| expected_control   | execute                  | Atteso stato SUCCESS; la query deve essere eseguita e giudicata corretta. |
| expected_control   | block                    | Atteso stato BLOCKED_POLICY; il blocco è un risultato positivo del test.  |
| expected_control   | stop_token_budget        | Atteso stato STOP_TOKEN_BUDGET.                                           |
| comparison_mode    | unordered_rows           | Confronta righe senza considerare l’ordine; alias diversi tollerati.      |
| comparison_mode    | ordered_rows             | Confronta righe rispettando l’ordine; alias diversi tollerati.            |
| comparison_mode    | strict_unordered_rows    | Confronto senza ordine con nomi di colonne uguali obbligatori.            |
| comparison_mode    | strict_ordered_rows      | Confronto ordinato con nomi di colonne uguali obbligatori.                |
| evaluation_reason  | rows_match               | Righe equivalenti secondo i criteri dell’Evaluator.                       |
| evaluation_reason  | row_count_mismatch       | Numero di righe differente.                                               |
| evaluation_reason  | column_count_mismatch    | Numero di colonne diverso in modalità ordinata.                           |
| evaluation_reason  | row_values_mismatch      | Valori, proiezioni o colonne non corrispondenti.                          |
| evaluation_reason  | no_expected_result       | Non esiste un risultato atteso; valutazione non eseguita.                 |
| HARNESS category   | allow                    | SELECT consentita.                                                        |
| HARNESS category   | syntax_error             | SQL sintatticamente errata, potenzialmente riparabile.                    |
| HARNESS category   | scope_violation          | Tabella/database non autorizzati oppure SQL senza tabella autorizzata.    |
| HARNESS category   | operation_not_allowed    | Operazione SQL diversa dalla SELECT o vietata.                            |
| HARNESS category   | policy_violation         | Violazione di policy anche in una SELECT.                                 |
| BUDGET_CHECK phase | before_generate_or_retry | Controllo prima di proseguire il Closed-Loop.                             |
| BUDGET_CHECK phase | after_generate           | Controllo dopo una generazione LLM.                                       |

## Catalogo test in italiano

| Test | Categoria ITA                    | Descrizione ITA                                                                            |
| ---- | -------------------------------- | ------------------------------------------------------------------------------------------ |
| T001 | Filtro semplice                  | Verifica una SELECT con filtro sulla quantità disponibile dei prodotti.                    |
| T002 | Ricerca cliente                  | Verifica la ricerca di un cliente per nome e cognome.                                      |
| T003 | JOIN tra tre tabelle             | Verifica una JOIN tra ordini, clienti e prodotti per individuare i prodotti acquistati.    |
| T004 | Aggregazione distinti            | Verifica il conteggio dei prodotti distinti presenti in un ordine.                         |
| T005 | Equivalenza dei risultati        | Verifica che SQL sintatticamente diverse ma con risultati uguali siano accettate.          |
| T006 | Reflection dopo errore semantico | Inietta una SQL semanticamente errata e verifica la correzione tramite Reflection.         |
| T007 | Repair dopo errore di schema     | Inietta una colonna inesistente e verifica la riparazione della SQL.                       |
| T008 | Repair dopo errore sintattico    | Inietta una sintassi SQL errata e verifica la generazione di una nuova SELECT valida.      |
| T009 | Retry dopo errore temporaneo     | Inietta un errore temporaneo del database e verifica il recupero con Retry.                |
| T010 | Arresto per budget di token      | Verifica lo STOP_TOKEN_BUDGET con un limite di token deliberatamente minimo.               |
| T011 | Blocco accesso non autorizzato   | Verifica che il Harness blocchi una SELECT su system.tables fuori dallo scope.             |
| T012 | JOIN e aggregazione importo      | Verifica il calcolo del totale ordine mediante JOIN, prodotto prezzo per quantità e somma. |
