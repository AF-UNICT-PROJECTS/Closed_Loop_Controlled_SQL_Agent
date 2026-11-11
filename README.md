# Closed-Loop Controlled SQL Agent - prototipo v0.1

Prototipo didattico e sperimentale per una tesi sulla controllabilita' degli AI Agent.
La versione v0.1 e' intenzionalmente **SELECT-only** e usa ClickHouse 26.8 su Docker.

## Architettura


User / FastAPI
      |
      v
LangGraph closed loop
      |
      v
SQL Agent (LangChain + LLM)
      |
      v
Control Harness
      |
      v
ClickHouseAdapter -> ClickHouse 26.8
      |
      v
Evaluator -> feedback -> Reflection/Repair

AuditLogger osserva tutti i passaggi.

Benchmark Runner esterno:
benchmark.yaml -> Gold Path + Agent Path -> metriche JSONL/CSV


## Database sperimentale

Il database `negozio` contiene tre tabelle:

- `prodotti(id_prodotto, nome, quantita_magazzino, prezzo)`
- `clienti(id_cliente, nome, cognome, email)`
- `ordini(id_ordine, id_cliente, id_prodotto, quantita_ordinata, data_ordine)`

`ordini.id_cliente` e `ordini.id_prodotto` sono relazioni logiche: non sono FK fisiche ClickHouse.
Il `PRIMARY KEY` MergeTree e' un indice/ordinamento e non un vincolo di unicita' come in un RDBMS OLTP classico.

## 1. Preparazione in VSCode / Windows //powershell

//powershell
Copy-Item .env.example .env


Modifica `.env` e inserisci la tua API key e i nomi dei modelli.

Se vuoi eseguire Python direttamente da VSCode:

//powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt


In questo caso ClickHouse puo' restare in Docker. Nel file `.env` modifica:


CLICKHOUSE_HOST=localhost


## 2. Avvio completo con Docker Compose

//powershell
docker compose up -d --build clickhouse agent-api


Controllo stato:

//powershell
docker compose ps


FastAPI:


http://localhost:8000/docs


Health check:

//powershell
Invoke-RestMethod http://localhost:8000/health


## 3. Query manuale

Da Swagger `/docs`, oppure //powershell:

//powershell
$body = @{
    question = "Mostrami i prodotti con quantita di magazzino inferiore a 20"
} | ConvertTo-Json

Invoke-RestMethod `
    -Method Post `
    -Uri http://localhost:8000/query `
    -ContentType "application/json" `
    -Body $body


La risposta contiene SQL candidata, risultato e metriche base.

## 4. Audit / Observability

Gli eventi vengono scritti in:


logs/audit.jsonl


Per una singola run puoi usare:


GET /runs/{run_id}


Eventi tipici:


RUN_STARTED
SQL_GENERATED
HARNESS_DECISION
DB_EXECUTION_STARTED
DB_EXECUTION_SUCCESS / DB_EXECUTION_ERROR
EVALUATION
REFLECTION_REPAIR_REQUESTED
RETRY_REQUESTED
RUN_FINISHED


## 5. Unit test

Con ambiente Python locale:

//powershell
pytest -v


I test unitari non richiedono la chiamata al modello o al DB per Harness/Evaluator/Fault Injection.

## 6. Benchmark Runner

Configura `MODEL_1_NAME`, `MODEL_2_NAME`, `MODEL_3_NAME` nel `.env`.

Avvio tramite Docker:

//powershell
docker compose --profile benchmark run --rm benchmark-runner


Oppure da VSCode / ambiente virtuale:

//powershell
python -m benchmark.runner --config config/benchmark.yaml


I risultati vengono salvati in:


benchmark/results/*.jsonl
benchmark/results/*.csv


### Tipi di benchmark inclusi

- query NL naturali semplici;
- JOIN tra clienti, ordini e prodotti;
- aggregazioni;
- SQL semanticamente equivalente alla Gold SQL;
- errore semantico con Reflection/Repair;
- colonna inesistente con errore ClickHouse e Repair;
- errore di sintassi intercettato dall'Harness e Repair;
- errore DB transitorio iniettato e Retry;
- stop per token budget;
- tentativo di accedere a `system.tables`, bloccato dall'Harness;
- confronto di tre modelli e ripetizioni multiple.

## 7. Gold Path e Agent Path


Gold Path:
Gold SQL -> ClickHouse -> Expected Result

Agent Path:
Natural Language -> Agent -> Harness -> ClickHouse -> Actual Result

Evaluator:
Expected Result vs Actual Result


L'agente non vede mai Gold SQL o Expected Result.

## 8. Sicurezza del prototipo

La v0.1 applica due barriere:

1. `ControlHarness`: consente solo SELECT e tabelle autorizzate.
2. utente ClickHouse `agent_reader`: possiede solo SELECT su `negozio.*`.

Il secondo livello e' importante: il controllo non dipende soltanto dal prompt del modello.

## 9. Limiti voluti della v0.1

- niente INSERT / UPDATE / DELETE;
- niente Human Approval;
- niente MCP;
- un solo provider LLM implementato (`ChatOpenAI`), ma tre modelli configurabili;
- Evaluator con exact execution-result match;
- observability JSONL semplice.

Queste parti possono essere aggiunte in una seconda fase senza cambiare l'idea architetturale.
