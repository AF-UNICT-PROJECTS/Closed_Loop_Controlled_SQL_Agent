# 03112026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : Adapter MCP, cioè il Client MCP

"""Un solo punto per scegliere il trasporto ClickHouse."""

from __future__ import annotations

from app.database import ClickHouseAdapter


def create_database(config: dict):
    backend = config.get("db_backend", "direct")
    if backend == "direct":
        return ClickHouseAdapter(config)
    if backend == "mcp":
        from app.mcp_database import MCPDatabaseAdapter
        return MCPDatabaseAdapter(config)
    raise ValueError("DB_BACKEND deve essere 'direct' oppure 'mcp'")