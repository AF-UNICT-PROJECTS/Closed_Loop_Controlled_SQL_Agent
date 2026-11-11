"""API con lo stesso runtime e gli stessi CSV della CLI."""

import os
from functools import lru_cache
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from app.config import load_constraints
from app.database_factory import create_database
from app.export import CSVOutput, collection_dir
from app.runtime import ControlledSQLRuntime
from app.secrets import SecretRedactor

load_dotenv()
app = FastAPI(title="Closed-Loop Controlled SQL Agent", version="simplified-1")


class QueryRequest(BaseModel):
    question: str = ""
    template_id: str | None = None
    parameters: dict[str, str | int | float] | None = None
    provider: str | None = None
    model: str | None = None


@lru_cache(maxsize=1)
def output():
    config = load_constraints()
    return CSVOutput(collection_dir(config["observability"]["output_dir"], os.getenv("SESSION_ID") or None))


@app.get("/health")
def health():
    db = None
    try:
        config = load_constraints()
        db = create_database(config)
        if not db.ping():
            raise RuntimeError("DB non raggiungibile o profilo MCP non corrispondente")
        return {"status": "ok", "db_profile": config["db_profile"], "db_backend": config["db_backend"]}
    except Exception as exc:
        raise HTTPException(503, SecretRedactor().text(str(exc))) from None
    finally:
        if db is not None and getattr(db, "close", None):
            db.close()


@app.post("/query")
def query(request: QueryRequest):
    model = request.model or os.getenv("DEFAULT_MODEL")
    if not model:
        raise HTTPException(500, "DEFAULT_MODEL non configurato")
    runtime = ControlledSQLRuntime(
        load_constraints(),
        request.provider or os.getenv("DEFAULT_PROVIDER", "openai"),
        model,
        output=output(),
    )
    result = runtime.run(request.question, template_id=request.template_id, parameters=request.parameters)
    return {
        "run_id": result["run_id"],
        "status": result["final_status"],
        "sql": result.get("candidate_sql"),
        "result": result.get("actual_result", []),
        "error": result.get("error_message"),
        "metrics": result["metrics"],
    }


@app.get("/runs/{run_id}")
def run_events(run_id: str):
    events = output().read_run(run_id)
    if not events:
        raise HTTPException(404, "Run non trovata nella sessione corrente")
    return {"run_id": run_id, "events": events}
