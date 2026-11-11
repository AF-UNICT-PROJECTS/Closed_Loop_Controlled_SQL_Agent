"""Verifica manuale della connessione remota, senza LLM."""

from dotenv import load_dotenv
from app.config import load_constraints
from app.database_factory import create_database
from app.secrets import SecretRedactor

if __name__ == "__main__":
    load_dotenv()
    db = None
    try:
        db = create_database(load_constraints(profile="energia_remote"))
        print("Connessione riuscita" if db.ping() else "Connessione non riuscita")
    except Exception as exc:
        print(SecretRedactor().text(str(exc)))
    finally:
        if db is not None and getattr(db, "close", None):
            db.close()
