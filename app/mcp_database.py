# 01112026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : Adapter MCP, cioè il Client MCP

"""Client MCP minimo: stessa interfaccia del client ClickHouse nativo.

Il trasporto MCP viene usato solo dal controller; non e' un tool dato all'LLM.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.database import DatabaseResult


class MCPDatabaseAdapter:
    """Trasporto HTTP/MCP senza fallback automatico al client diretto."""

    supports_policy_context = True

    def __init__(self, config: dict):
        self.config = config
        self.url = os.environ.get("MCP_URL", "http://127.0.0.1:8001/mcp").strip()
        address = urlsplit(self.url)
        if (address.scheme not in {"http", "https"} or not address.hostname
                or address.username or address.password or address.fragment):
            raise ValueError("MCP_URL non valido")
        # I parametri privati non devono attraversare HTTP in chiaro su Internet.
        if address.scheme == "http" and address.hostname not in {
            "127.0.0.1", "localhost", "mcp-server"
        }:
            raise ValueError("MCP_URL remoto richiede HTTPS")
        self.timeout = float(os.environ.get("MCP_TIMEOUT_SECONDS", "15"))
        if not 0 < self.timeout <= 300:
            raise ValueError("MCP_TIMEOUT_SECONDS deve essere tra 0 e 300")

    async def _call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        timeout = httpx.Timeout(self.timeout, connect=min(5.0, self.timeout))
        # Non ereditiamo proxy ambientali: potrebbero intercettare parametri privati.
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as http_client:
            async with streamable_http_client(self.url, http_client=http_client) as (read, write, _):
                async with ClientSession(
                    read, write, read_timeout_seconds=timedelta(seconds=self.timeout)
                ) as session:
                    await session.initialize()
                    response = await session.call_tool(tool, arguments=arguments)

        if response.isError:
            raise ValueError("Il server MCP ha rifiutato la chiamata")
        data = response.structuredContent
        if isinstance(data, dict) and isinstance(data.get("result"), dict):
            data = data["result"]
        if not isinstance(data, dict):
            # Compatibilita' con tool MCP che serializzano soltanto TextContent.
            if not response.content or not hasattr(response.content[0], "text"):
                raise ValueError("Risposta MCP non valida")
            data = json.loads(response.content[0].text)
        if not isinstance(data, dict):
            raise ValueError("Risposta MCP non valida")
        return data

    def _sync_call(self, tool: str, arguments: dict[str, Any]) -> tuple[dict, float]:
        start = time.perf_counter()
        result = asyncio.run(self._call(tool, arguments))
        return result, time.perf_counter() - start

    def ping(self) -> bool:
        try:
            response, _ = self._sync_call("db_ping", {})
            return response.get("ok") is True
        except Exception:
            return False

    def execute_select(
        self,
        sql: str,
        parameters: dict[str, Any] | None = None,
        *,
        allowed_tables: list[str] | tuple[str, ...] | None = None,
        template_id: str | None = None,
    ) -> DatabaseResult:
        start = time.perf_counter()
        try:
            response, elapsed = self._sync_call("execute_select", {
                "sql": sql,
                "parameters": parameters,
                "allowed_tables": list(allowed_tables) if allowed_tables is not None else None,
                "template_id": template_id,
            })
            if (not isinstance(response.get("success"), bool)
                    or not isinstance(response.get("rows"), list)
                    or not isinstance(response.get("duration_seconds"), (int, float))):
                raise ValueError("Risposta MCP incompleta")
            server_time = max(0.0, float(response["duration_seconds"]))
            return DatabaseResult(
                success=response["success"],
                rows=response["rows"],
                duration_seconds=elapsed,
                error=("Errore database remoto" if self.config.get("db_profile") == "energia_remote"
                       and not response["success"] else response.get("error")),
                retryable=response.get("retryable") is True,
                server_duration_seconds=server_time,
                transport_overhead_seconds=max(0.0, elapsed - server_time),
            )
        except Exception:
            # Se il server o il canale MCP non rispondono, il loop puo' fare Retry.
            # Nessuna eccezione HTTP con dati/credenziali viene inoltrata al grafo.
            elapsed = time.perf_counter() - start
            return DatabaseResult(
                success=False,
                rows=[],
                duration_seconds=elapsed,
                error="Comunicazione MCP non riuscita",
                retryable=True,
                server_duration_seconds=None,
                transport_overhead_seconds=elapsed,
            )
