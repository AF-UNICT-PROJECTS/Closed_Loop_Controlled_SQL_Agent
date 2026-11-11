# 01112026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : server MCP

"""Piccolo server MCP per ClickHouse: solo ping e SELECT controllate.

Si avvia separatamente con: python -m app.mcp_server
Non deve essere esposto pubblicamente senza proxy, TLS e autenticazione.
"""

from __future__ import annotations

import os
import time
from typing import Any

from dotenv import load_dotenv
from fastapi.encoders import jsonable_encoder
from mcp.server.fastmcp import FastMCP

from app.config import load_constraints
from app.database import ClickHouseAdapter
from app.harness import ControlHarness
from app.private_request import PrivateRequestRegistry
from app.schema_selector import SchemaSelector


def create_mcp_server(config: dict, database=None) -> FastMCP:
    """Crea un servizio MCP; database iniettabile per test senza ClickHouse."""
    db = database if database is not None else ClickHouseAdapter(config)
    harness = ControlHarness(config)
    registry = PrivateRequestRegistry(config)
    selector = SchemaSelector(config)
    remote = config.get("db_profile") == "energia_remote"
    server = FastMCP(
        "Controlled ClickHouse MCP",
        host=os.environ.get("MCP_HOST", "127.0.0.1"),
        port=int(os.environ.get("MCP_PORT", "8001")),
        stateless_http=True,
        json_response=True,
    )

    @server.tool()
    def db_ping() -> dict[str, bool]:
        """Controlla la disponibilita' del database autorizzato."""
        try:
            return {"ok": bool(db.ping())}
        except Exception:
            return {"ok": False}

    @server.tool()
    def execute_select(
        sql: str,
        parameters: dict[str, Any] | None = None,
        allowed_tables: list[str] | None = None,
        template_id: str | None = None,
    ) -> dict[str, Any]:
        """Esegue una SELECT rispettando le policy del catalogo locale."""
        start = time.perf_counter()

        def blocked() -> dict[str, Any]:
            return {
                "success": False, "rows": [], "retryable": False,
                "duration_seconds": time.perf_counter() - start,
                "error": "Query rifiutata dalla policy MCP",
            }

        try:
            if remote:
                # Non fidarsi della lista tabelle/tipi fornita dal chiamante.
                approved = registry.prepare(template_id or "", parameters)
                tables = selector.select(approved.safe_goal).tables
                decision = harness.validate_sql(
                    sql, allowed_tables=tables,
                    required_parameters=approved.parameter_types,
                )
            else:
                if parameters is not None or template_id is not None:
                    return blocked()
                decision = harness.validate_sql(sql, allowed_tables=allowed_tables)
            if not decision.allowed:
                return blocked()

            result = db.execute_select(sql, parameters=parameters)
            return {
                "success": result.success,
                "rows": jsonable_encoder(result.rows) if result.success else [],
                "duration_seconds": result.duration_seconds,
                "retryable": result.retryable,
                # Niente errori grezzi o summary: potrebbero contenere valori DB.
                "error": None if result.success else "Errore di esecuzione ClickHouse",
            }
        except Exception:
            return {
                "success": False, "rows": [], "retryable": False,
                "duration_seconds": time.perf_counter() - start,
                "error": "Errore del servizio MCP",
            }

    return server


def main() -> None:
    load_dotenv()
    server = create_mcp_server(load_constraints())
    server.run(transport="streamable-http")


if __name__ == "__main__":
    main()

