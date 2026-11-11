"""Fault isolati al benchmark; i consumi effettivi non vengono sovrascritti."""

from dataclasses import replace
from app.database import DatabaseResult


class FaultInjectingSQLAgent:
    def __init__(self, base_agent, fault=None):
        self.base_agent, self.fault, self.used = base_agent, fault or {}, False

    def generate(self, *args, **kwargs):
        result = self.base_agent.generate(*args, **kwargs)
        if self.used or self.fault.get("target") not in {"agent_sql", "agent_usage"}:
            return result
        self.used = True
        kind = self.fault["type"]
        if kind == "token_budget_once":
            return replace(result, budget_tokens=int(self.fault["total_tokens"]), fault_type=kind)
        sql = (
            str(self.fault["sql"]).strip()
            if kind == "candidate_override_once"
            else result.sql.replace(self.fault["find"], self.fault["replace"])
        )
        return replace(result, sql=sql, original_sql=result.sql, fault_type=kind)


class FaultInjectingDatabase:
    def __init__(self, base_database, fault=None):
        self.base_database, self.fault, self.used = base_database, fault or {}, False

    def __getattr__(self, name):
        return getattr(self.base_database, name)

    def execute_select(self, sql, **kwargs):
        if not self.used and self.fault.get("target") == "database":
            self.used = True
            return DatabaseResult(
                False, [], 0.0, error="Errore transitorio DB simulato", retryable=True, simulated=True
            )
        return self.base_database.execute_select(sql, **kwargs)
