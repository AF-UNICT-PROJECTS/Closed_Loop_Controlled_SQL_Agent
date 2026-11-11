# 31102026-03112026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : 

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any

import clickhouse_connect


@dataclass(frozen=True)
class DatabaseResult:
    success: bool
    rows: list[dict[str, Any]]
    duration_seconds: float
    error: str | None = None
    retryable: bool = False
    summary: dict[str, Any] | None = None
    # Tempi separati per confrontare i due trasporti nel benchmark.
    server_duration_seconds: float | None = None
    transport_overhead_seconds: float = 0.0


class ClickHouseAdapter:
    """Adapter diretto a ClickHouse tramite clickhouse-connect."""

    # def __init__(self, config: dict):
    #     self.config = config
    #     self.client = clickhouse_connect.get_client(
    #         host=os.environ.get("CLICKHOUSE_HOST", "localhost"),
    #         port=int(os.environ.get("CLICKHOUSE_PORT", "8123")),
    #         username=os.environ.get("CLICKHOUSE_USER", "agent_reader"),
    #         password=os.environ.get("CLICKHOUSE_PASSWORD", "agent_reader"),
    #         database=os.environ.get("CLICKHOUSE_DATABASE", "negozio"),
    #     )

    def __init__(self, config: dict):
        self.config = config

        self.is_remote = config.get("db_profile") == "energia_remote"

        profile = config.get("connection", {})
        prefix = profile.get("env_prefix", "CLICKHOUSE")
        env = lambda suffix, default="": os.environ.get(f"{prefix}_{suffix}", default)
        catalog_db = config["database"]["allowed_databases"][0]
        configured_db = env("DATABASE", catalog_db)
        if configured_db != catalog_db:
            raise ValueError("Database diverso dal catalogo approvato: connessione bloccata")
        remote = config.get("db_profile") == "energia_remote"
        host = env("HOST", "" if remote else "localhost")
        user = env("USER", "" if remote else "agent_reader")
        password = env("PASSWORD", "" if remote else "agent_reader")
        if not host or not user or (remote and not password):
            raise ValueError("Parametri di connessione del profilo remoto incompleti")
        secure = env("SECURE", str(profile.get("secure", False))).lower() in ("true", "1", "yes")
        verify = env("VERIFY", "true").lower() not in ("false", "0", "no")
        if remote and (not secure or not verify) and os.environ.get(
            "ALLOW_INSECURE_REMOTE_DB", "false"
        ).lower() not in ("1", "true", "yes"):
            raise ValueError("Il profilo remoto richiede HTTPS e verifica TLS")
        self.client = clickhouse_connect.get_client(
            host=host,
            port=int(env("PORT", "8443" if secure else "8123")),
            username=user,
            password=password,
            database=configured_db,
            secure=secure,
            verify=verify,
        )

    def close(self) -> None:
        """Rilascia il client dopo una run di benchmark."""
        self.client.close()

    def ping(self) -> bool:
        result = self.client.query("SELECT 1")
        return bool(result.result_rows and result.result_rows[0][0] == 1)

    # def schema_text(self) -> str:
    #     """Restituisce uno schema compatto da fornire all'agente."""
    #     db_cfg = self.config["database"]
    #     database = db_cfg["allowed_databases"][0]
    #     tables = db_cfg["allowed_tables"]

    #     table_list = ", ".join(f"'{t}'" for t in tables)
    #     sql = f"""
    #     SELECT table, name, type
    #     FROM system.columns
    #     WHERE database = '{database}'
    #       AND table IN ({table_list})
    #     ORDER BY table, position
    #     """
    #     result = self.client.query(sql)

    #     grouped: dict[str, list[str]] = {}
    #     for table, name, type_name in result.result_rows:
    #         grouped.setdefault(table, []).append(f"{name} {type_name}")

    #     parts: list[str] = []
    #     for table in tables:
    #         columns = ", ".join(grouped.get(table, []))
    #         parts.append(f"{database}.{table}({columns})")

    #     hints = self.config.get("schema_hints", [])
    #     if hints:
    #         parts.append("Relazioni logiche:\n- " + "\n- ".join(hints))

    #     return "\n".join(parts)

    def schema_text(self, goal: str | None = None) -> str:
        """Schema solo dal catalogo autorizzato, mai da system.columns grezzo.

        In un profilo selettivo l'obiettivo necessario Ã¨: nessun fallback
        automatico all'intero schema remoto.
        """
        from app.schema_selector import SchemaSelector, SchemaSelectionError

        if goal is None and not self.config.get("schema_selection", {}).get("include_all_if_small"):
            raise SchemaSelectionError("Specificare il goal per selezionare lo schema remoto")

        return SchemaSelector(self.config).select(goal or "").text

    @staticmethod
    def _is_retryable_error(message: str) -> bool:
        text = message.lower()
        transient_markers = (
            "timeout",
            "timed out",
            "connection",
            "network",
            "socket",
            "temporarily unavailable",
            "too many simultaneous queries",
        )
        return any(marker in text for marker in transient_markers)

    def execute_select(self, sql: str, parameters: dict[str, Any] | None = None) -> DatabaseResult:
        start = time.perf_counter()
        db_cfg = self.config["database"]
        settings = {
            "max_result_rows": int(db_cfg["max_rows_returned"]),
            "result_overflow_mode": "throw",
            "max_execution_time": float(db_cfg["max_query_execution_time_seconds"]),
        }

        try:
            if parameters is None:
                result = self.client.query(sql, settings=settings)
            else:
                # Binding ClickHouse {nome:Tipo}: nessuna interpolazione lato applicazione.
                result = self.client.query(sql, parameters=parameters, settings=settings)
            rows = [dict(zip(result.column_names, row)) for row in result.result_rows]
            elapsed = time.perf_counter() - start
            return DatabaseResult(
                success=True,
                rows=rows,
                duration_seconds=elapsed,
                summary=None if self.is_remote else getattr(result, "summary", None),
                server_duration_seconds=elapsed,
            )
        except Exception as exc:
            elapsed = time.perf_counter() - start
            message = str(exc)
            return DatabaseResult(
                success=False,
                rows=[],
                duration_seconds=elapsed,
                error=(
                    "Errore di esecuzione ClickHouse (dettagli riservati)"
                    if self.is_remote
                    else message
                ),
                retryable=self._is_retryable_error(message),
                server_duration_seconds=elapsed,
            )
