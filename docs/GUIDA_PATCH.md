# Guida alla patch di semplificazione

Data : 11 novembre 2026. Versione : simplified-1.

## Metodo consigliato

1. Conservare la cartella attuale come backup.
2. Estrarre lo ZIP della nuova versione in una cartella separata.
3. Copiare nella nuova cartella il proprio `.env`, senza pubblicarlo o inviarlo all'LLM.
4. Creare la venv e installare `requirements.txt`, come indicato nel README.
5. Eseguire prima i due comandi `--check-only` del README.
6. Quando si è pronti per le chiamate reali, verificare una richiesta normale e poi i task mirati. Non è necessario avviare subito una campagna estesa.

Lo ZIP non include `.env`, venv, log precedenti, risultati precedenti né la cartella di appunti dati `db/temp_dati`. I file SQL di inizializzazione, i due Docker Compose e gli altri asset conservati sono inclusi. Non occorre copiare i vecchi file dentro la nuova versione.

## Uso alternativo della patch Git

La patch è prodotta rispetto all'archivio Attuale ricevuto. Dalla radice di una copia corrispondente del progetto :

```powershell
git apply --check PERCORSO\SEMPLIFICAZIONE.patch
git apply PERCORSO\SEMPLIFICAZIONE.patch
```

Se il controllo fallisce, il codice locale differisce dalla base : usare lo ZIP separato oppure esaminare le differenze. La patch non modifica `.env`, `.venv`, vecchi log o risultati. Non applicarla al backup before STEP 1.

## Modifiche ENV

| Variabile                      | Azione                                                  |
| ------------------------------ | ------------------------------------------------------- |
| DB_PROFILE, DB_BACKEND         | Conservare.                                             |
| CLICKHOUSE_*, ENERGIA_DB_*     | Conservare credenziali, endpoint e opzioni connessione. |
| MCP_URL, MCP_HOST, MCP_PORT    | Conservare.                                             |
| MCP_TIMEOUT_SECONDS            | Conservare.                                             |
| DEFAULT_*, MODEL_*, chiavi API | Conservare.                                             |
| SOLAR_BENCH_*                  | Conservare i valori effettivi delle prove.              |
| ALLOW_INSECURE_REMOTE_DB       | Eliminabile; non viene più letta.                       |
| AUDIT_HMAC_KEY                 | Eliminabile; non viene più letta.                       |

Per Solarstream HTTP 8123 restano `ENERGIA_DB_SECURE=false` e la porta 8123. `ENERGIA_DB_VERIFY` riguarda soltanto TLS quando HTTPS è attivo. Eliminare il blocco HTTPS non rende cifrato HTTP.

Le variabili di tracing possono restare false : non è necessario alcun servizio esterno. Le credenziali sono rimosse dagli output tramite il modulo condiviso, mentre identificativi, date, SQL, righe e feedback rimangono visibili.

## Modifiche applicative

- Rimosso ContextGuard e rimosso il vault dei parametri.
- `private_request.py` sostituito da `requests.py`.
- `private_params` sostituito da `parameters` nell'API e nel runtime.
- `privacy_templates_energia.yaml` sostituito da `templates_energia.yaml`; `safe_goal` diventa `goal`.
- `private_params_env` diventa `params_env` nei task; è disponibile anche `params` per valori espliciti.
- Il modello riceve la richiesta completa e i parametri. La SQL resta parametrizzata per il binding.
- Reflection riceve SQL precedente, errore DB o motivazione Harness. Il solo confronto Gold fornisce un feedback di errore semantico nei task abilitati.
- La colonna inesistente è correggibile in entrambi i profili; non viene eseguita senza superare l'Harness.
- Le credenziali conosciute vengono rimosse anche nel server MCP prima del ritorno dell'errore.
- Gli errori di rete MCP annidati in ExceptionGroup vengono interpretati per consentire Retry.

## Configurazioni e documentazione

Restano 7 YAML applicativi. Sono eliminati il duplicato `benchmark full.yaml` e il file delle descrizioni, ora incorporate nei task. I due Compose non sono cambiati.

Le vecchie legende CSV/JSONL e le note `app/info`, `benchmark/info`, `config/info` riferite alla Privacy Hardening sono sostituite dai documenti aggiornati in `docs`. Il backup originale resta la fonte per consultare la documentazione storica.

## Audit, QoS e benchmark

Il writer comune produce CSV con intestazioni fisse, UTF-8 con BOM e separatore `;`.
Non ci sono copie JSONL, audit cumulativi duplicati o esportazioni automatiche di riepiloghi.

`audit.csv` registra SQL, prompt realmente inviato, parametri, errori e risultati. `qos.csv` contiene le somme per run. `benchmark.csv` contiene il confronto con le aspettative. I dati reali non sono sostituiti da OMESSO. Le credenziali riconosciute possono essere sostituite da CREDENZIALE_RIMOSSA.

Le tre tabelle hanno `run_id` in comune. Non fare una somma dei token dopo un join diretto con tutte le righe audit : ogni run ha più eventi e moltiplicherebbe il consumo. Aggregare prima l'audit per run.

Una Gold non valida viene registrata e arresta la campagna. Un errore LLM o del singolo workflow viene registrato e consente di proseguire con le altre prove. Un'interruzione forzata del processo può lasciare solo gli eventi già scritti : non va interpretata come run completata.

## Suite aggiornata

| Task             | Comportamento                                                    |
| ---------------- | ---------------------------------------------------------------- |
| S012             | Repair della colonna inesistente; non più blocco definitivo.     |
| S013             | Blocco DELETE già presente, ora con zero chiamate DB attese.     |
| S019             | Blocco quando manca il parametro obbligatorio del template.      |
| S020             | Budget simulato separato dai token realmente dichiarati.         |
| S021             | Nuovo blocco UPDATE.                                             |
| S022             | Nuovo blocco INSERT.                                             |
| S023             | Nuovo Repair dopo conversione numerica errata restituita dal DB. |
| T013, T014, T015 | Nuovi blocchi INSERT, UPDATE e DELETE per Negozio.               |
| T016             | Nuovo Repair dopo errore di conversione ClickHouse.              |

I task di blocco e arresto per budget non eseguono Gold inutili. La Gold resta per i confronti di risultato. Il caso di errore DB usa una SELECT con conversione numerica volutamente invalida, senza scritture nel database.

Per i test DML la query vietata è una candidata iniettata nel workflow, non un comando da eseguire direttamente su ClickHouse. L'Harness deve bloccarla e `db_calls` deve risultare zero.

## Cosa verificare sul proprio ambiente

Dopo i controlli locali del README, una sequenza breve e mirata è :

```powershell
python -m benchmark.runner --config config/benchmark_solarstream.yaml --profile energia_remote --backend direct --models M1 --tasks S008 S012 S013 S015 S020 S021 S022 S023 --repetitions 1 --campaign-id verifica_patch
```

Ripetere eventualmente con `--backend mcp` e server attivo sullo stesso profilo. Questi comandi effettuano chiamate vere ai servizi e non sono stati eseguiti durante la preparazione della patch.

## Grafici futuri

Lo step successivo verrà concordato separatamente. Le misure conservate permettono grafici di test superati, correttezza, decisioni Harness, recupero, tempo complessivo, token e confronto Gold Direct/MCP. `summarize.py` resta facoltativo e non produce grafici.
