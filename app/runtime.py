# 31102026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : 

# Aggiungi SchemaSelector e LLMContextGuard al runtime, un controllo esplicito DB_BACKEND=direct
# , la selezione delle tabelle allâ€™inizio della run e i campi aggiuntivi nello stato iniziale.
# SchemaSelectionError e UnsafeLLMContext producono stato BLOCKED senza chiamate LLM.

from __future__ import annotations

import time
import uuid
import os
from dataclasses import dataclass
from typing import Any

from app.agent import SQLAgent
from app.database_factory import create_database
from app.schema_selector import SchemaSelector, SchemaSelectionError
from app.context_guard import LLMContextGuard, UnsafeLLMContext
from app.graph import build_graph
from app.harness import ControlHarness
from app.observability import AuditLogger
from app.private_request import PrivateRequestRejected, PrivateRequestRegistry, PrivateParameterVault


@dataclass
class ControlledSQLRuntime:
    config: dict
    provider: str
    model_name: str
    database: Any | None = None
    agent: Any | None = None
    logger: AuditLogger | None = None

    def __post_init__(self):
        if self.config.get("db_backend", "direct") not in {"direct", "mcp"}:
            raise ValueError("DB_BACKEND deve essere 'direct' oppure 'mcp'")
        self.is_remote = self.config.get("db_profile") == "energia_remote"
        if self.is_remote and any(os.environ.get(key, "").lower() in {"1", "true", "yes"}
                                  for key in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2")):
            raise ValueError("Tracing esterno incompatibile con il profilo privato")
        self.logger = self.logger or AuditLogger(
            self.config["observability"]["log_file"],
            metadata_only=(
                self.config.get("db_profile") == "energia_remote"
                or self.config.get("data_protection", {}).get("audit_metadata_only", True)
            ),
        )
        if self.is_remote:
            if not isinstance(self.logger, AuditLogger):
                raise ValueError("Il profilo remoto richiede l'AuditLogger protetto")
            self.logger.metadata_only = True
            self.logger.disable_fingerprints()
        self.private_request_registry = PrivateRequestRegistry(self.config)
        self.private_vault = PrivateParameterVault()
        self.selector = SchemaSelector(self.config)
        self.context_guard = LLMContextGuard(self.config)
        self.database = self.database or create_database(self.config)
        self.agent = self.agent or SQLAgent(self.config, self.provider, self.model_name)
        self.harness = ControlHarness(self.config)
        self.graph = build_graph(
            self.agent,
            self.harness,
            self.database,
            self.logger,
            self.config,
            self.context_guard,
            self.private_vault,
        )

    def run(
        self,
        goal: str,
        expected_result: list[dict[str, Any]] | None = None,
        comparison_mode: str = "unordered_rows",
        model_id: str = "default",
        template_id: str | None = None,
        private_params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:

        run_id = str(uuid.uuid4())

        try:
            if self.is_remote:
                if goal and goal.strip():
                    raise PrivateRequestRejected("Il profilo remoto non accetta goal liberi")
                approved = self.private_request_registry.prepare(template_id or "", private_params)
                goal = approved.safe_goal
                sql_parameter_types = approved.parameter_types
                self.private_vault.put(run_id, approved.private_parameters)
            else:
                if template_id is not None or private_params is not None:
                    raise PrivateRequestRejected("Parametri privati riservati al profilo remoto")
                sql_parameter_types = {}
            self.context_guard.check_goal(goal)
            selection = self.selector.select(goal)
        except (UnsafeLLMContext, SchemaSelectionError, PrivateRequestRejected) as exc:
            self.private_vault.clear(run_id)
            # Fail closed senza una chiamata LLM e senza un'eccezione di runtime.
            status = (
                "BLOCKED_CONTEXT" if isinstance(exc, (UnsafeLLMContext, PrivateRequestRejected))
                else "BLOCKED_SCHEMA_SELECTION"
            )
            self.logger.emit(run_id, "CONTEXT_BLOCKED", {"status": status})
            return {
                "run_id": run_id, "model_id": model_id, "model_name": self.model_name,
                "db_profile": self.config.get("db_profile", "negozio_local"),
                "db_backend": self.config.get("db_backend", "direct"),
                "final_status": status, "actual_result": [],
                "llm_calls": 0, "db_calls": 0, "input_tokens": 0,
                "output_tokens": 0, "total_tokens": 0,
                "schema_selected_tables": [], "schema_selection_seconds": 0.0,
                "total_elapsed_seconds": 0.0,
            }

        schema = selection.text
        
        self.logger.emit(run_id, "RUN_STARTED", {
            "goal": goal, "model": self.model_name,
            "db_profile": self.config.get("db_profile", "negozio_local"),
            "db_backend": self.config.get("db_backend", "direct"),
        })
        self.logger.emit(run_id, "SCHEMA_SELECTED", {
            "tables": list(selection.tables), "table_count": len(selection.tables),
            "duration_seconds": selection.latency_seconds,
        })

        initial_state = {
            "run_id": run_id,
            "model_id": model_id,
            "model_name": self.model_name,
            "goal": goal,
            "schema": schema,

            "db_profile": self.config.get("db_profile", "negozio_local"),
            "db_backend": self.config.get("db_backend", "direct"),
            "schema_selected_tables": list(selection.tables),
            "schema_selection_seconds": selection.latency_seconds,
            "privacy_template_id": template_id if self.is_remote else None,
            "sql_parameter_types": sql_parameter_types,
            
            "expected_result": expected_result,
            "comparison_mode": comparison_mode,
            "iteration": 0,
            "repair_count": 0,
            "retry_count": 0,
            "llm_calls": 0,
            "db_calls": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "llm_latency_seconds": 0.0,
            "db_duration_seconds": 0.0,
            "db_server_duration_seconds": 0.0,
            "db_transport_overhead_seconds": 0.0,
            "final_status": "",
            "start_time": time.perf_counter(),
        }

        try:
            return self.graph.invoke(initial_state)
        finally:
            # Anche se il grafo solleva eccezioni, i valori non rimangono nel runtime.
            self.private_vault.clear(run_id)
