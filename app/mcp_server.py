"""Server MCP con Harness locale al servizio e diagnostica senza credenziali."""

from __future__ import annotations

import os
from dataclasses import asdict
from dotenv import load_dotenv
from fastapi.encoders import jsonable_encoder
from mcp.server.fastmcp import FastMCP

from app.config import load_constraints
from app.database import ClickHouseAdapter
from app.harness import ControlHarness
from app.requests import RequestRegistry
from app.schema_selector import SchemaSelector
from app.secrets import SecretRedactor


def create_mcp_server(config, database=None):
    db = database if database is not None else ClickHouseAdapter(config)
    harness, registry, selector = ControlHarness(config), RequestRegistry(config), SchemaSelector(config)
    redactor = getattr(db, "redactor", SecretRedactor())
    server = FastMCP(
        "Controlled ClickHouse MCP",
        host=os.getenv("MCP_HOST", "127.0.0.1"),
        port=int(os.getenv("MCP_PORT", "8001")),
        stateless_http=True,
        json_response=True,
    )

    @server.tool()
    def db_ping() -> dict:
        """Disponibilità del DB e profilo servito."""
        try:
            return {"ok": bool(db.ping()), "db_profile": config["db_profile"]}
        except Exception as exc:
            return {"ok": False, "error": redactor.text(str(exc)), "db_profile": config["db_profile"]}

    @server.tool()
    def execute_select(
        sql: str,
        parameters: dict | None = None,
        allowed_tables: list[str] | None = None,
        template_id: str | None = None,
        requested_profile: str | None = None,
    ) -> dict:
        """Controlla la SELECT e restituisce dati, errore e tempo dell'adapter."""
        decision = None
        try:
            if requested_profile and requested_profile != config["db_profile"]:
                raise ValueError("Profilo del server MCP diverso dal profilo richiesto")
            if config["db_profile"] == "energia_remote":
                request = registry.prepare(template_id, parameters)
                tables = selector.select(request.schema_goal).tables
                types = request.parameter_types
                parameters = request.parameters
            else:
                if template_id or parameters:
                    raise ValueError("Template e parametri non previsti per questo profilo")
                tables, types = allowed_tables, None
            decision = harness.validate_sql(sql, allowed_tables=tables, required_parameters=types)
            if not decision.allowed:
                return redactor.clean(
                    {
                        "success": False,
                        "rows": [],
                        "duration_seconds": None,
                        "error": decision.reason,
                        "retryable": False,
                        "server_harness": asdict(decision),
                    }
                )
            result = db.execute_select(sql, parameters=parameters)
            return redactor.clean(
                jsonable_encoder(
                    {
                        "success": result.success,
                        "rows": result.rows,
                        "duration_seconds": result.duration_seconds,
                        "error": result.error,
                        "retryable": result.retryable,
                        "summary": result.summary,
                        "server_harness": asdict(decision),
                    }
                )
            )
        except Exception as exc:
            return {
                "success": False,
                "rows": [],
                "duration_seconds": None,
                "error": redactor.text(str(exc)),
                "retryable": False,
                "server_harness": asdict(decision) if decision else None,
            }

    return server


def main():
    load_dotenv()
    create_mcp_server(load_constraints()).run(transport="streamable-http")


if __name__ == "__main__":
    main()
