# 31102026-03112026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : 

# Nel GET /health sostituisci i dettagli dellâ€™eccezione con un messaggio generico per evitare di esporre informazioni di rete o database.
# Controlla che il controllo di salute restituisca comunque 503 se il DB non Ã¨ disponibile.

# 31102026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : 

# Nel GET /health sostituisci i dettagli dellâ€™eccezione con un messaggio generico per evitare di esporre informazioni di rete o database.
# Controlla che il controllo di salute restituisca comunque 503 se il DB non Ã¨ disponibile.

from __future__ import annotations

import os
from functools import lru_cache

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.config import load_constraints
from app.runtime import ControlledSQLRuntime

load_dotenv()

app = FastAPI(
    title="Closed-Loop Controlled SQL Agent",
    version="0.1.0",
    description="Prototipo SELECT-only su ClickHouse con Harness, Observability e feedback LangGraph.",
)


class QueryRequest(BaseModel):
    question: str | None = Field(default=None, description="Solo per negozio_local")
    template_id: str | None = Field(default=None, description="Template approvato per energia_remote")
    private_params: dict[str, str | int | float] | None = Field(
        default=None, description="Valori per binding ClickHouse, mai inviati all'LLM"
    )
    provider: str | None = None
    model: str | None = None


@lru_cache(maxsize=8)
def get_runtime(provider: str, model_name: str) -> ControlledSQLRuntime:
    config = load_constraints()
    return ControlledSQLRuntime(config=config, provider=provider, model_name=model_name)


@app.get("/health")
def health():
    try:
        provider = os.environ.get("DEFAULT_PROVIDER", "openai")
        model = os.environ.get("DEFAULT_MODEL", "")
        if not model:
            return {"status": "degraded", "database": "not_checked", "detail": "DEFAULT_MODEL non configurato"}
        runtime = get_runtime(provider, model)
        if not runtime.database.ping():
            raise HTTPException(status_code=503, detail="Database non raggiungibile")
        return {"status": "ok", "database": "ok", "db_backend": runtime.config.get("db_backend", "direct")}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Servizio database non disponibile") from exc


@app.post("/query")
def query(request: QueryRequest):
    provider = request.provider or os.environ.get("DEFAULT_PROVIDER", "openai")
    model = request.model or os.environ.get("DEFAULT_MODEL")
    if not model:
        raise HTTPException(status_code=500, detail="DEFAULT_MODEL non configurato")

    runtime = get_runtime(provider, model)
    if not runtime.is_remote and (not request.question or len(request.question.strip()) < 2):
        raise HTTPException(status_code=422, detail="question deve contenere almeno due caratteri")
    result = runtime.run(
        request.question or "", template_id=request.template_id,
        private_params=request.private_params,
    )
    backend = runtime.config.get("db_backend", "direct")
    return {
        "run_id": result.get("run_id"),
        "status": result.get("final_status"),
        "sql": result.get("candidate_sql"),
        "result": result.get("actual_result", []),
        "metrics": {
            "iterations": result.get("iteration", 0),
            "repairs": result.get("repair_count", 0),
            "retries": result.get("retry_count", 0),
            "input_tokens": result.get("input_tokens", 0),
            "output_tokens": result.get("output_tokens", 0),
            "total_tokens": result.get("total_tokens", 0),
            "llm_latency_seconds": result.get("llm_latency_seconds", 0.0),
            "db_latency_seconds_direct": (
                result.get("db_duration_seconds", 0.0) if backend == "direct" else None
            ),
            "db_latency_seconds_mcp": (
                result.get("db_duration_seconds", 0.0) if backend == "mcp" else None
            ),
            "db_server_latency_seconds_mcp": (
                result.get("db_server_duration_seconds", 0.0) if backend == "mcp" else None
            ),
            "db_transport_overhead_seconds_mcp": (
                result.get("db_transport_overhead_seconds", 0.0) if backend == "mcp" else None
            ),
            "total_elapsed_seconds": result.get("total_elapsed_seconds", 0.0),
        },
    }


@app.get("/runs/{run_id}")
def run_events(run_id: str):
    provider = os.environ.get("DEFAULT_PROVIDER", "openai")
    model = os.environ.get("DEFAULT_MODEL")
    if not model:
        raise HTTPException(status_code=500, detail="DEFAULT_MODEL non configurato")
    runtime = get_runtime(provider, model)
    events = runtime.logger.read_run(run_id)
    if not events:
        raise HTTPException(status_code=404, detail="run_id non trovato")
    return {"run_id": run_id, "events": events}
