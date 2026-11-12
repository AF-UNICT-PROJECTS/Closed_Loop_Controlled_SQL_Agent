# Closed-Loop Controlled SQL Agent - versione semplificata

Prototipo ClickHouse SELECT-only con LangGraph, Harness, Retry, Reflection/Repair e budget.
Sono disponibili Negozio locale e Solarstream remoto, entrambi con backend Direct oppure MCP.

I dati del DB, i parametri, le SQL e gli errori sono utilizzabili nei prompt e nei CSV.
Sono rimosse soltanto le credenziali riconosciute. Non viene effettuata una chiamata LLM aggiuntiva per commentare i risultati riusciti.

## Installazione

Dalla cartella del progetto, con Python 3.12 o successivo :

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Copiare `.env.example` in `.env` soltanto per una nuova installazione. Per migrare, conservare il proprio `.env` e seguire `docs/GUIDA_PATCH.md`. Non sovrascrivere le proprie credenziali con il file di esempio.

## Esecuzione ordinaria

Negozio Direct :

```powershell
python -m app.main --profile negozio_local --backend direct "Mostra nome e prezzo dei prodotti"
```

Solarstream Direct, con un valore già presente nel proprio `.env` :

```powershell
python -m app.main --profile energia_remote --backend direct --template dispositivi_impianto --param-env plant_id=SOLAR_BENCH_PLANT_ID
```

Sono ammessi anche valori non segreti espliciti :

```powershell
python -m app.main --profile energia_remote --backend direct --template dispositivi_impianto --param plant_id=IMPIANTO_DI_ESEMPIO
```

L'ultimo identificativo è fittizio. L'utente sceglie il template; il modello genera la SQL usando segnaposto tipizzati e il runtime effettua il binding dei valori. I valori sono visibili all'LLM. La scelta del template non è una garanzia generale di autorizzazione per singola riga del DB.

Per MCP, in un primo terminale attivare la stessa venv e avviare il server con il profilo desiderato :

```powershell
$env:DB_PROFILE = "energia_remote"
python -m app.mcp_server
```

In un secondo terminale :

```powershell
python -m app.main --profile energia_remote --backend mcp --template dispositivi_impianto --param-env plant_id=SOLAR_BENCH_PLANT_ID
```

`MCP_URL` deve indicare il server avviato. Non esiste un fallback automatico a Direct. Negozio/MCP richiede analogamente un server configurato su `negozio_local`.

Ogni invocazione CLI crea una cartella sotto `logs` con `audit.csv` e `qos.csv`. `--session-id nome_sessione` permette di raccogliere più run negli stessi due file. L'API usa una cartella per processo, oppure quella indicata da `SESSION_ID`.

## API

```powershell
uvicorn app.api:app --host 127.0.0.1 --port 8000
```

`GET /health` verifica il DB senza richiedere un modello. `POST /query` esegue la richiesta. `GET /runs/{run_id}` legge gli eventi della sessione corrente.

Corpo JSON per Solarstream :

```json
{
  "template_id": "dispositivi_impianto",
  "parameters": {"plant_id": "IMPIANTO_DI_ESEMPIO"}
}
```

Il campo precedente `private_params` è sostituito da `parameters`. Il profilo e il backend dell'API sono quelli del suo `.env`. La risposta contiene stato, SQL, righe e metriche QoS.

## Benchmark

Le configurazioni contengono 16 task Negozio e 23 task Solarstream. La verifica preventiva non chiama DB o LLM :

```powershell
python -m benchmark.runner --config config/benchmark.yaml --profile negozio_local --backend direct --check-only
python -m benchmark.runner --config config/benchmark_solarstream.yaml --profile energia_remote --backend mcp --check-only
```

Esempio di prova breve remota, da eseguire quando si vogliono effettuare le chiamate reali :

```powershell
python -m benchmark.runner --config config/benchmark_solarstream.yaml --profile energia_remote --backend direct --models M1 --tasks S001 S008 --repetitions 1 --campaign-id prova_semplificata
```

Per aggiungere le prove MCP negli stessi tre file, con server attivo :

```powershell
python -m benchmark.runner --config config/benchmark_solarstream.yaml --profile energia_remote --backend mcp --models M1 --tasks S001 S008 --repetitions 1 --campaign-id prova_semplificata
```

Eseguire i comandi in sequenza. Senza `--campaign-id` si crea una nuova cartella con timestamp. Riutilizzare un ID aggiunge nuove run, non sostituisce quelle precedenti. Per una nuova campagna sperimentale scegliere un nuovo ID.

La cartella `benchmark/results/solarstream/prova_semplificata` conterrà soltanto :

- `audit.csv` : eventi e contenuti completi.
- `qos.csv` : misure aggregate di ogni run, incluse le latenze Gold separate.
- `benchmark.csv` : esiti e aspettative della prova.

Le righe sono collegate tramite `run_id`. Non mescolare gli output di questa versione con i vecchi CSV.

## Riepilogo facoltativo

```powershell
python -m benchmark.summarize benchmark/results/solarstream/prova_semplificata
```

Questo comando legge i CSV e stampa una sintesi; non genera altri file. Per salvare volontariamente una tabella aggregata :

```powershell
python -m benchmark.summarize benchmark/results/solarstream/prova_semplificata --output analisi/riepilogo.csv
```

La sintesi distingue prove valide, correttezza e test superati; le medie delle prestazioni riguardano i task naturali senza fault. Non produce grafici.

## Dove leggere le informazioni

| Documento           | Contenuto                                        |
| ------------------- | ------------------------------------------------ |
| docs/GUIDA_PATCH.md | Migrazione, modifiche e nuove prove.             |
| docs/CSV.md         | Dizionario delle colonne e confini delle misure. |
| docs/VERIFICHE.md   | Verifiche eseguite e limiti della validazione.   |

## Organizzazione del codice

- `app/requests.py` : template e conversione dei parametri.
- `app/secrets.py` : rimozione delle credenziali.
- `app/runtime.py` e `app/graph.py` : preparazione ed esecuzione del workflow.
- `app/agent.py`, `harness.py`, `database.py` : generazione, controllo e accesso Direct.
- `app/mcp_database.py` e `mcp_server.py` : percorso MCP.
- `app/observability.py`, `export.py`, `csv_schema.py` : eventi, writer condiviso e colonne.
- `benchmark/runner.py`, `validation.py`, `faults.py`, `results_store.py` : prove e valutazione.

I cataloghi di schema restano separati dai template e dai vincoli. Il controllo delle colonne non supporta ancora CTE, sottoquery o SELECT *, mentre COUNT(*) è ammesso. Il limite globale di tempo è controllato tra i nodi; i timeout di DB/rete restano distinti.

I due Docker Compose sono invariati. Con il Compose locale, `CLICKHOUSE_HOST=clickhouse` vale nei container; sul PC si usa normalmente `localhost`.

## Step successivo, da discutere insieme

Dopo la verifica della patch sul proprio ambiente, verranno concordati strumenti e grafici per test superati, correttezza, Harness, recupero dagli errori, tempo, token e confronto Direct/MCP. Nessun grafico è introdotto da questa patch.

## Benchmark con scenari

La configurazione Solarstream include sei scenari (tre coppie impianto/dispositivo,
ciascuna sul 15 maggio 2025 e sull'intero maggio 2025). Le date `dal` e `al` sono inclusive.
La sezione `benchmark.scenarios` contiene `id` e `params`. Gli ID di impianto e dispositivo
vanno scritti tra virgolette, perché i template richiedono stringhe.

`use_scenarios: true` nei task S002-S007 ripete ciascun task per tutti gli scenari.
Il runner usa solo i parametri richiesti dal template e sostituisce interamente
`params`/`params_env` del task con quelli dello scenario. Non legge il `.env` per quei parametri.
Gli stessi valori sono passati alla Gold e al workflow. La Gold non viene per questo mostrata all'LLM.
Con `use_scenarios: false` o campo assente rimane il comportamento precedente,
compresa la lettura di `SOLAR_BENCH_*`; `scenario_id` resta vuoto.

S003 e S006 variano realmente intervallo giorno/mese. S002, S004, S005 e S007 ripetono
per giorno/mese gli stessi parametri del rispettivo impianto: sono ripetizioni,
non condizioni diverse né evidenze di scalabilità temporale. S003 restituisce al massimo
100 righe; S006 aggrega le misure dell'intero intervallo. Il riepilogo distingue gli scenari,
ma raggruppa più task: per confronti temporali usare lo stesso task (in particolare S006).

I 23 task diventano 53 combinazioni task/scenario per modello, backend e ripetizione
(6 task per 6 scenari, più 17 task ordinari). Con tutti i tre modelli: 159 run per backend.
`--check-only` mostra i conteggi e valida i parametri degli scenari senza collegarsi al DB.
Non verifica l'esistenza degli ID, i dati disponibili o l'esito reale della Gold.

Prima prova, un solo task e modello, sei scenari:

```powershell
python -m benchmark.runner --config config/benchmark_solarstream.yaml --profile energia_remote --backend direct --models M1 --tasks S006 --repetitions 1 --check-only
python -m benchmark.runner --config config/benchmark_solarstream.yaml --profile energia_remote --backend direct --models M1 --tasks S006 --repetitions 1 --campaign-id scenari_pilota
```

Per MCP, con server aggiornato attivo su energia_remote, ripetere il secondo comando
con `--backend mcp` e lo stesso `--campaign-id`, dopo il completamento di Direct.
Il riepilogo si ottiene con:

```powershell
python -m benchmark.summarize benchmark/results/solarstream/scenari_pilota
```

I tre file audit.csv, qos.csv e benchmark.csv includono ora `scenario_id`.
Usare una NUOVA cartella di campagna: le vecchie intestazioni non sono compatibili con
l'aggiunta di righe nuove. I vecchi CSV restano leggibili dal riepilogo, con scenario vuoto.
CLI e API ordinarie non usano scenari; la nuova colonna resta vuota.
Nessuna modifica a workflow, Harness, budget, timeout, credenziali, template o Docker Compose.
