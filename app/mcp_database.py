"""Client MCP : una sessione per chiamata, senza fallback a Direct."""

from __future__ import annotations

import asyncio
import json
import math
import os
import time
from datetime import timedelta
from urllib.parse import urlsplit
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from app.database import DatabaseResult
from app.secrets import SecretRedactor, exception_leaves


class MCPDatabaseAdapter:
    supports_policy_context = True

    def __init__(self, config):
        self.config = config
        self.redactor = SecretRedactor()
        self.url = os.getenv("MCP_URL", "http://127.0.0.1:8001/mcp").strip()
        address = urlsplit(self.url)
        if (
            address.scheme not in {"http", "https"}
            or not address.hostname
            or address.username
            or address.password
            or address.fragment
        ):
            raise ValueError("MCP_URL non valido; non inserire credenziali nella URL")
        self.timeout = float(os.getenv("MCP_TIMEOUT_SECONDS", "15"))
        if not 0 < self.timeout <= 300:
            raise ValueError("MCP_TIMEOUT_SECONDS deve essere compreso tra 0 e 300")

    async def _call(self, tool, arguments):
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout, connect=min(5, self.timeout)), trust_env=False
        ) as client:
            async with streamable_http_client(self.url, http_client=client) as (read, write, _):
                async with ClientSession(
                    read, write, read_timeout_seconds=timedelta(seconds=self.timeout)
                ) as session:
                    await session.initialize()
                    response = await session.call_tool(tool, arguments=arguments)
        if response.isError:
            message = " ".join(getattr(item, "text", "") for item in response.content)
            raise ValueError(message or "Il server MCP ha rifiutato la chiamata")
        data = response.structuredContent
        if isinstance(data, dict) and isinstance(data.get("result"), dict):
            data = data["result"]
        if not isinstance(data, dict):
            data = json.loads(response.content[0].text)
        if not isinstance(data, dict):
            raise ValueError("Risposta MCP non valida")
        return data

    def ping(self):
        response = asyncio.run(self._call("db_ping", {}))
        return response.get("ok") is True and response.get("db_profile") == self.config["db_profile"]

    def execute_select(self, sql, parameters=None, *, allowed_tables=None, template_id=None):
        start = time.perf_counter()
        try:
            response = asyncio.run(
                self._call(
                    "execute_select",
                    {
                        "sql": sql,
                        "parameters": parameters,
                        "allowed_tables": list(allowed_tables) if allowed_tables is not None else None,
                        "template_id": template_id,
                        "requested_profile": self.config["db_profile"],
                    },
                )
            )
            elapsed = time.perf_counter() - start
            if not isinstance(response.get("success"), bool) or not isinstance(response.get("rows"), list):
                raise ValueError("Risposta MCP incompleta")
            server_time = response.get("duration_seconds")
            if server_time is not None and (
                isinstance(server_time, bool)
                or not isinstance(server_time, (int, float))
                or not math.isfinite(server_time)
                or server_time < 0
            ):
                raise ValueError("Durata server MCP non valida")
            return DatabaseResult(
                response["success"],
                response["rows"],
                elapsed,
                error=self.redactor.clean(response.get("error")),
                retryable=response.get("retryable") is True,
                summary=response.get("summary"),
                server_duration_seconds=server_time,
                transport_overhead_seconds=max(0, elapsed - server_time) if server_time is not None else None,
                server_harness=response.get("server_harness"),
            )
        except Exception as exc:
            causes = exception_leaves(exc)
            message = "; ".join(f"{type(item).__name__} : {item}" for item in causes)
            retryable = any(
                isinstance(item, (httpx.TransportError, TimeoutError, OSError)) for item in causes
            )
            retryable = retryable or "timeout" in message.lower()
            return DatabaseResult(
                False, [], time.perf_counter() - start, error=self.redactor.text(message), retryable=retryable
            )
