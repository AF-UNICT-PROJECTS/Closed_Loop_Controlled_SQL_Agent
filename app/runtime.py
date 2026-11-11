"""Orchestrazione comune a CLI, API e benchmark."""

from __future__ import annotations

import time
from dataclasses import dataclass
from app.agent import SQLAgent
from app.database_factory import create_database
from app.export import CSVOutput, VERSION, collection_dir
from app.graph import build_graph
from app.harness import ControlHarness
from app.observability import RunLog
from app.requests import PreparedRequest, RequestRegistry
from app.schema_selector import SchemaSelector


@dataclass
class ControlledSQLRuntime:
    config: dict
    provider: str
    model_name: str
    database: object = None
    agent: object = None
    output: CSVOutput | None = None

    def __post_init__(self):
        self.is_remote = self.config["db_profile"] == "energia_remote"
        if self.output is None:
            self.output = CSVOutput(collection_dir(self.config["observability"]["output_dir"]))

    def prepare(self, goal="", template_id=None, parameters=None):
        if self.is_remote:
            if goal.strip():
                raise ValueError("Sul profilo remoto scegliere un template, senza goal libero")
            return RequestRegistry(self.config).prepare(template_id, parameters)
        if template_id or parameters:
            raise ValueError("Template e parametri sono previsti per il profilo remoto")
        if not goal.strip():
            raise ValueError("Richiesta vuota")
        return PreparedRequest(goal, goal, {}, {})

    def new_trace(self, **identity):
        return RunLog(
            self.output,
            provider=self.provider,
            model_name=self.model_name,
            db_profile=self.config["db_profile"],
            db_backend=self.config["db_backend"],
            **identity,
        )

    def run(
        self,
        goal="",
        expected_result=None,
        comparison_mode="unordered_rows",
        model_id="default",
        template_id=None,
        parameters=None,
        *,
        trace=None,
        gold_metrics=None,
    ):
        trace = trace or self.new_trace(model_id=model_id)
        if trace.sequence == 0:
            trace.emit("RUN_STARTED", details_json={"version": VERSION, "config": self.config})
        state = {
            "run_id": trace.run_id,
            "model_id": model_id,
            "model_name": self.model_name,
            "db_profile": self.config["db_profile"],
            "db_backend": self.config["db_backend"],
            "workflow_started": False,
            "metrics_complete": False,
        }
        owns_db = self.database is None
        database = self.database
        started = None
        try:
            # Setup fuori dal tempo del workflow; il modello viene creato una volta per run.
            database = database if database is not None else create_database(self.config)
            agent = (
                self.agent
                if self.agent is not None
                else SQLAgent(self.config, self.provider, self.model_name)
            )
            started = time.perf_counter()
            trace.phase = "workflow"
            state.update(
                workflow_started=True,
                metrics_complete=True,
                start_time=started,
                iteration=0,
                repair_count=0,
                retry_count=0,
                llm_calls=0,
                db_calls=0,
                db_calls_simulated=0,
                input_tokens=0,
                output_tokens=0,
                total_tokens=0,
                budget_tokens_used=0,
                tokens_simulated=False,
                token_usage_complete=True,
                llm_latency_seconds=0.0,
                db_duration_seconds=0.0,
                db_server_duration_seconds=0.0,
                db_transport_overhead_seconds=0.0,
                final_status="",
                **{
                    k: self.config["agent"][k]
                    for k in (
                        "max_total_tokens",
                        "max_iterations",
                        "max_llm_calls",
                        "max_execution_time_seconds",
                    )
                },
            )
            trace.snapshot.update(state)
            request = self.prepare(goal, template_id, parameters)
            selection = SchemaSelector(self.config).select(request.schema_goal)
            trace.emit(
                "REQUEST_PREPARED",
                goal=request.goal,
                template_id=request.template_id,
                parameters_json=request.parameters,
            )
            trace.emit(
                "SCHEMA_SELECTED",
                duration_seconds=selection.latency_seconds,
                details_json={"tables": selection.tables, "schema": selection.text},
            )
            state.update(
                goal=request.goal,
                schema=selection.text,
                schema_selected_tables=list(selection.tables),
                schema_selection_seconds=selection.latency_seconds,
                template_id=request.template_id,
                parameters=request.parameters,
                sql_parameter_types=request.parameter_types,
                expected_result=expected_result,
                comparison_mode=comparison_mode,
            )
            trace.snapshot.update(state)
            graph = build_graph(agent, ControlHarness(self.config), database, trace, self.config)
            # Sufficiente anche quando Retry/Repair fanno attraversare più nodi per iterazione.
            recursion = 20 + 10 * (
                self.config["agent"]["max_iterations"]
                + self.config["agent"]["max_retry_attempts"]
                + self.config["agent"]["max_repair_attempts"]
            )
            state = graph.invoke(state, {"recursion_limit": recursion})
        except Exception as exc:
            state.update(trace.snapshot)
            stage = state.get("error_stage") or ("setup" if not state["workflow_started"] else trace.node)
            message = self.output.redactor.text(str(exc))
            state.update(
                final_status="FAILED_LLM" if stage == "llm" else "FAILED_RUNTIME",
                metrics_complete=False,
                error_stage=stage,
                error_message=message,
            )
            if started is not None:
                state["total_elapsed_seconds"] = time.perf_counter() - started
            trace.emit(
                "RUN_ERROR", category=type(exc).__name__, message=message, status=state["final_status"]
            )
        finally:
            if owns_db and database is not None:
                try:
                    close = getattr(database, "close", None)
                    if close:
                        close()
                except Exception as exc:
                    trace.emit("RESOURCE_CLOSE_ERROR", message=self.output.redactor.text(str(exc)))
        qos = trace.finish(state, gold_metrics)
        return self.output.redactor.clean({**state, "metrics": qos, "checks": dict(trace.summary)})
