# Verifiche della patch

Data : 11 novembre 2026.

## Verifiche eseguite

- Compilazione dei moduli Python.
- Validazione preventiva delle configurazioni : 16 task Negozio e 23 Solarstream.
- 78 esecuzioni controllate della suite : 16 + 23 task, ciascuno su Direct e MCP, con LLM e DB sostitutivi. Tutti gli esiti attesi superati.
- Nel test della suite, il percorso MCP usa dispatch e serializzazione reali dell'SDK; il DB rimane sostitutivo.
- Prove aggiuntive su server MCP reale via HTTP localhost, separatamente per entrambi i profili : ping, SELECT, blocchi INSERT/UPDATE/DELETE e Reflection dopo errore DB.
- Server MCP spento : errore di connessione riconosciuto come ripetibile, senza inventare il tempo server o l'overhead.
- Adapter Direct con client sostitutivo : parametri separati, limiti di query, HTTP remoto senza flag di eccezione e rimozione delle credenziali dall'errore.
- API con servizi sostitutivi : health, query e consultazione audit per run_id.
- Controlli su arresti per token, tempo, iterazioni e chiamate LLM.
- Errori Gold e LLM : record conservati e valori incompleti segnalati.
- SQL precedente ed errore specifico presenti nel feedback di Reflection.
- Token reali separati dal valore 5001 simulato; fault DB esclusi dai tempi reali.
- Tre soli file per campagna; run_id coerenti; un solo record QoS e benchmark per run completata.
- Quote, punto e virgola, JSON e testo multilinea riletti correttamente dal CSV.
- Riepilogo facoltativo letto correttamente dai nuovi file.
- Patch applicata a una copia dei sorgenti originali : contenuti risultanti identici alla versione consegnata.

Sono verifiche funzionali, non misure di prestazione. Latenze e token dei sostituti non sono risultati sperimentali per la tesi.

## Non eseguito

Non sono state effettuate connessioni al ClickHouse reale dell'utente, interrogazioni reali Solarstream, chiamate ai provider LLM o campagne a pagamento. Non è stato eseguito Docker. I due file Compose sono mantenuti identici alla copia ricevuta.

Le verifiche reali sul proprio PC, comprese credenziali, disponibilità dei dati e comportamento dei modelli scelti, restano da eseguire con i comandi della guida. Non si dichiara un benchmark reale superato sulla base dei sostituti.

## Ambiente di verifica

Python 3.12; LangGraph 0.6.11; SQLGlot 29.0.1; clickhouse-connect 0.15.1; MCP 1.29.0; langchain-openai 0.3.35; langchain-anthropic 0.3.22; langchain-google-genai 2.1.12. Gli intervalli delle dipendenze applicative restano in requirements.txt.

Gli SDK possono stampare warning di deprecazione durante l'importazione. Questi messaggi non sono occultati e non sono trattati come errori della suite.
