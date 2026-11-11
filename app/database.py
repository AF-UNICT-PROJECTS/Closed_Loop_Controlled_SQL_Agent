"""Accesso Direct a ClickHouse via HTTP/HTTPS, con limiti e binding."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any
import clickhouse_connect
from app.secrets import SecretRedactor


@dataclass(frozen=True)
class DatabaseResult:
    success: bool
    rows: list[dict[str, Any]]
    duration_seconds: float
    error: str | None = None
    retryable: bool = False
    summary: dict | None = None
    server_duration_seconds: float | None = None
    transport_overhead_seconds: float | None = None
    server_harness: dict | None = None
    simulated: bool = False


class ClickHouseAdapter:
    def __init__(self, config):
        self.config = config
        profile = config["connection"]
        prefix = profile["env_prefix"]
        env = lambda name, default="": os.getenv(f"{prefix}_{name}", default)
        remote = config["db_profile"] == "energia_remote"
        host = env("HOST", "" if remote else "localhost")
        user = env("USER", "" if remote else "agent_reader")
        password = env("PASSWORD", "" if remote else "agent_reader")
        database = env("DATABASE", config["catalog"]["database"])
        if not host or not user or (remote and not password):
            raise ValueError("Credenziali o indirizzo DB incompleti")
        if database != config["catalog"]["database"]:
            raise ValueError("Database di connessione diverso dal catalogo")
        secure = env("SECURE", str(profile.get("secure", False))).lower() in {"true", "1", "yes"}
        verify = env("VERIFY", "true").lower() not in {"false", "0", "no"}
        self.redactor = SecretRedactor((user, password))
        try:
            self.client = clickhouse_connect.get_client(
                host=host,
                port=int(env("PORT", "8443" if secure else "8123")),
                username=user,
                password=password,
                database=database,
                secure=secure,
                verify=verify,
                connect_timeout=float(env("CONNECT_TIMEOUT_SECONDS", "5")),
                send_receive_timeout=float(env("READ_TIMEOUT_SECONDS", "30")),
            )
        except Exception as exc:
            raise RuntimeError(self.redactor.text(str(exc))) from None

    def close(self):
        self.client.close()

    def ping(self):
        return bool(self.client.query("SELECT 1").result_rows)

    @staticmethod
    def _is_retryable_error(message):
        return any(
            word in message.lower()
            for word in (
                "timeout",
                "timed out",
                "connection",
                "network",
                "socket",
                "temporarily unavailable",
                "too many simultaneous queries",
            )
        )

    def execute_select(self, sql, parameters=None):
        start = time.perf_counter()
        cfg = self.config["database"]
        try:
            result = self.client.query(
                sql,
                parameters=parameters,
                settings={
                    "max_result_rows": int(cfg["max_rows_returned"]),
                    "result_overflow_mode": "throw",
                    "max_execution_time": float(cfg["max_query_execution_time_seconds"]),
                },
            )
            rows = [dict(zip(result.column_names, row)) for row in result.result_rows]
            elapsed = time.perf_counter() - start
            return DatabaseResult(
                True, rows, elapsed, summary=getattr(result, "summary", None), server_duration_seconds=elapsed
            )
        except Exception as exc:
            elapsed = time.perf_counter() - start
            return DatabaseResult(
                False,
                [],
                elapsed,
                error=self.redactor.text(str(exc)),
                retryable=self._is_retryable_error(str(exc)),
                server_duration_seconds=elapsed,
            )
