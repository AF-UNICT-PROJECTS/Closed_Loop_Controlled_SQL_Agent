"""Verifica manuale della connessione remota, senza LLM."""

from dotenv import load_dotenv
from app.config import load_constraints
from app.database_factory import create_database
from app.secrets import SecretRedactor

import csv
from pathlib import Path

if __name__ == "__main__":
    load_dotenv()
    db = None
    try:
        db = create_database(
            load_constraints(profile="energia_remote", backend="direct")
        )
        print("Connessione riuscita" if db.ping() else "Connessione non riuscita")

        # Ricognizione sullo stato dei dati nella tabella solarstream.coverage_daily di ClickHouse

        # 1. Individuare le coppie impianto/dispositivo e la copertura temporale
        # sql = """
        # SELECT
        #     plant_id,
        #     device_id,
        #     min(date) AS primo_giorno,
        #     max(date) AS ultimo_giorno,
        #     uniqExact(date) AS giorni_presenti,
        #     sum(actual_points) AS punti_registrati,
        #     round(avg(coverage_pct), 2) AS copertura_media_pct,
        #     countIf(has_full_coverage) AS righe_copertura_completa
        # FROM solarstream.coverage_daily
        # GROUP BY plant_id, device_id
        # ORDER BY punti_registrati DESC, plant_id, device_id
        # """
        
        # 2. Verificare quali dispositivi hanno anche dati di efficienza
        # sql = """
        # SELECT
        #     device_id,
        #     min(date) AS primo_giorno,
        #     max(date) AS ultimo_giorno,
        #     uniqExact(date) AS giorni_presenti,
        #     sum(total_points) AS punti_totali,
        #     sum(valid_eff_points) AS punti_efficienza_validi
        # FROM solarstream.efficiency_daily
        # GROUP BY device_id
        # ORDER BY punti_efficienza_validi DESC, device_id
        # """

        # 3. ricognizione misure maggio
        # sql = """
        # SELECT
        #     plant_id,
        #     device_id,
        #     toDate(ts) AS giorno,
        #     count(*) AS righe_misure,
        #     count(value) AS valori_non_nulli,
        #     uniqExact(metric) AS metriche_distinte,
        #     min(ts) AS prima_misura,
        #     max(ts) AS ultima_misura
        # FROM solarstream.measurements_long
        # WHERE (plant_id, device_id) IN (
        #     ('10477436', '10477562'),
        #     ('10760592', '10760599'),
        #     ('12853468', '12854198')
        # )
        # AND ts >= toDateTime('2025-05-01 00:00:00')
        # AND ts < toDateTime('2025-06-01 00:00:00')
        # GROUP BY plant_id, device_id, giorno
        # ORDER BY plant_id, device_id, giorno
        # """

        # 4. 
        # sql = """
        # SELECT
        #     plant_id,
        #     device_id,
        #     date AS giorno,
        #     expected_points,
        #     actual_points,
        #     coverage_pct,
        #     has_full_coverage
        # FROM solarstream.coverage_daily
        # WHERE (plant_id, device_id) IN (
        #     ('10477436', '10477562'),
        #     ('10760592', '10760599'),
        #     ('12853468', '12854198')
        # )
        # AND date = toDate('2025-05-15')
        # ORDER BY plant_id, device_id
        # """

        # 5. 
        sql = """
        SELECT
            device_id,
            date AS giorno,
            total_points,
            valid_eff_points,
            mean_inv_eff
        FROM solarstream.efficiency_daily
        WHERE device_id IN (
            '10477562',
            '10760599',
            '12854198'
        )
        AND date = toDate('2025-05-15')
        ORDER BY device_id
        """


        risultato = db.execute_select(sql)

        if not risultato.success:
            raise RuntimeError(risultato.error)

        if not risultato.rows:
            print("La query non ha restituito righe.")
        else:
            #percorso = Path("db/temp_dati/ricognizione_copertura.csv")
            #percorso = Path("db/temp_dati/ricognizione_efficienza.csv")
            #percorso = Path("db/temp_dati/ricognizione_misure_maggio2025.csv")
            #percorso = Path("db/temp_dati/ricognizione_copertura_15maggio.csv")
            percorso = Path("db/temp_dati/ricognizione_efficienza_15maggio.csv")

            percorso.parent.mkdir(parents=True, exist_ok=True)

            with percorso.open(
                "w", encoding="utf-8-sig", newline=""
            ) as file:
                writer = csv.DictWriter(
                    file,
                    fieldnames=list(risultato.rows[0]),
                    delimiter=";",
                )
                writer.writeheader()
                writer.writerows(risultato.rows)

            print(f"Righe esportate : {len(risultato.rows)}")
            print(f"File salvato : {percorso.resolve()}")




    except Exception as exc:
        print(SecretRedactor().text(str(exc)))
    finally:
        if db is not None and getattr(db, "close", None):
            db.close()
