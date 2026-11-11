# SCRIPT per testare il DB remoto solarstream
# Per eseguire lo script da Terminale, segui questi passaggi :

# 	1. Salva il codice in un file testuale con estensione Python, ad esempio `test_connessione.py`.
# 	2. Assicurati che nella stessa cartella sia presente il tuo file `.env` contenente le credenziali remote (`ENERGIA_DB_HOST`, `ENERGIA_DB_PORT`, `ENERGIA_DB_USER`, `ENERGIA_DB_PASSWORD`, `ENERGIA_DB_DATABASE`).
# 	3. Attiva l'ambiente virtuale nel quale hai installato i pacchetti `clickhouse-connect` e `python-dotenv`.
# 	4. Lancia l'esecuzione digitando il seguente comando :
# 		(.venv) PS C:\Path_progetto> python test_connessione_energia.py

import os
import clickhouse_connect
from dotenv import load_dotenv

load_dotenv()

try:
    client = clickhouse_connect.get_client(
        host=os.environ["ENERGIA_DB_HOST"],
        port=int(os.getenv("ENERGIA_DB_PORT", "8123")),
        username=os.environ["ENERGIA_DB_USER"],
        password=os.environ["ENERGIA_DB_PASSWORD"],
        database=os.environ["ENERGIA_DB_DATABASE"],
        secure=False,
    )

    # Verifica Health
    result = client.query("SELECT 1")

    if result.result_rows[0][0] == 1:
        print("Connessione ClickHouse riuscita!")
    else:
        print("Connessione ClickHouse NON riuscita!")

    print('\n')

    # # Verifica versione server remoto clickhouse
    # result = client.query("SELECT version()")
    # print("Versione ClickHouse:", result.result_rows[0][0])
    # print('\n')

    # # Estrazione Elenco Tabelle e colonne del DB
    # tables = client.query("SHOW TABLES").result_rows

    # for row in tables:
    #     table_name = row[0]
        
    #     print(f"\nTABELLA: {table_name}")

    #     result = client.query(f"DESCRIBE TABLE `{table_name}`")

    #     for col in result.result_rows:
    #         print(f"  {col[0]} : {col[1]}")

    # print('\n')

    # Esecuzione della query
    # Estrae al massimo 10 righe per ogni valore diverso di set_type, fino a un totale di 100 righe
    # query = """
    # SELECT * 
    # FROM measurements_long 
    # LIMIT 5 BY set_type 
    # LIMIT 100
    # """
    query = "SELECT * FROM measurements_long WHERE toDate(ts) >= '2024-10-01' AND toDate(ts) <= '2024-10-12' LIMIT 5 BY toDate(ts) LIMIT 100"
    #query = "SELECT * FROM coverage_daily WHERE date = '2024-10-21' LIMIT 100"
    #query = "SELECT * FROM efficiency_daily WHERE date = '2024-10-21' LIMIT 100"

    result = client.query(query)

    # 1. Stampa dell'elenco dei nomi delle colonne
    print("Colonne :", result.column_names)

    print("-" * 50)

    # 2. Stampa di ciascuna riga
    print("Righe :")
    for row in result.result_rows:
        print(row)








    client.close()

except NameError as exc:
    print("Errore NameError:", exc)

except KeyError as exc:
    print("Variabile .env mancante:", exc.args[0])

except Exception as exc:
    print("Connessione fallita:", type(exc).__name__)