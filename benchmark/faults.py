from __future__ import annotations

from dataclasses import replace

from app.agent import AgentGeneration
from app.database import DatabaseResult


class FaultInjectingSQLAgent:
    """Wrapper benchmark-only: altera al massimo il primo SQL generato."""

    def __init__(self, base_agent, fault: dict | None):

        self.base_agent = base_agent
        self.fault = fault or {}
        self.used = False

    def generate(self, *args, **kwargs):

        result: AgentGeneration = self.base_agent.generate(*args, **kwargs)

        if not self.used and self.fault.get("target") == "agent_usage" and self.fault.get("type") == "token_budget_once":
            self.used = True
            # Contatori sintetici: esercitano il budget, non misurano costo/token reali.
            tokens = int(self.fault["total_tokens"])

            return replace(result, input_tokens=tokens, output_tokens=0, total_tokens=tokens)

        if self.used or self.fault.get("target") != "agent_sql":
            return result

        self.used = True
        kind = self.fault.get("type")

        if kind == "candidate_override_once":
            return replace(result, sql=str(self.fault["sql"]).strip())

        if kind == "replace_once":
            sql = result.sql.replace(str(self.fault["find"]), str(self.fault["replace"]))
            return replace(result, sql=sql)

        return result


class FaultInjectingDatabase:
    """Wrapper benchmark-only per simulare errori transitori riproducibili."""

    def __init__(self, base_database, fault: dict | None):
        self.base_database = base_database
        self.fault = fault or {}
        self.used = False

    def __getattr__(self, item):
        return getattr(self.base_database, item)

    def execute_select(self, sql: str, **kwargs):
        if (
            not self.used
            and self.fault.get("target") == "database"
            and self.fault.get("type") == "transient_error_once"
        ):
            self.used = True
            return DatabaseResult(
                success=False,
                rows=[],
                duration_seconds=0.001,
                error="Injected transient database connection error",
                retryable=True,
            )
        return self.base_database.execute_select(sql, **kwargs)
