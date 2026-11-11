# 31102026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : 

# Cambia la firma di build_graph; prepara goal/schema/feedback con LLMContextGuard prima di agent.generate; 
# passa le tabelle selezionate a harness.validate_sql; sostituisci i feedback grezzi di Reflection con frasi approvate.

# Occorre NON passare SQL precedenti nÃ© errori nativi ClickHouse al modello.

from __future__ import annotations

import time

from langgraph.graph import END, START, StateGraph

from app.evaluator import evaluate_result
from app.state import AgentState


def build_graph(agent, harness, database, logger, config, context_guard=None, private_vault=None):
    """Costruisce il closed-loop LangGraph.

    Pattern principali:
    - State: AgentState condiviso
    - Retry: stesso SQL dopo errore DB transitorio
    - Reflection/Repair: nuova generazione SQL dopo errore o risultato errato
    """

    if context_guard is None:
        # Protezione attiva anche se un caller crea il grafo senza il Runtime.
        from app.context_guard import LLMContextGuard
        context_guard = LLMContextGuard(config)
    remote = config.get("db_profile") == "energia_remote"
    if remote and private_vault is None:
        raise ValueError("Il grafo remoto richiede il deposito protetto dei parametri")

    def elapsed(state: AgentState) -> float:
        return time.perf_counter() - state["start_time"]

    def check_budget(state: AgentState):
        reason = ""
        agent_cfg = config["agent"]
        current_elapsed = elapsed(state)

        if state.get("iteration", 0) >= int(agent_cfg["max_iterations"]):
            reason = "STOP_MAX_ITERATIONS"
        elif state.get("llm_calls", 0) >= int(agent_cfg["max_llm_calls"]):
            reason = "STOP_MAX_LLM_CALLS"
        elif state.get("total_tokens", 0) >= int(agent_cfg["max_total_tokens"]):
            reason = "STOP_TOKEN_BUDGET"
        elif current_elapsed >= float(agent_cfg["max_execution_time_seconds"]):
            reason = "STOP_TIMEOUT"

        logger.emit(state["run_id"], "BUDGET_CHECK", {
            "phase": "before_generate_or_retry",
            "tokens_used": state.get("total_tokens", 0),
            "max_total_tokens": int(agent_cfg["max_total_tokens"]),
            "iterations": state.get("iteration", 0),
            "max_iterations": int(agent_cfg["max_iterations"]),
            "status": reason or "CONTINUE",
        })
        if reason:
            logger.emit(state["run_id"], "CONTROL_STOP", {"reason": reason})

        return {
            "final_status": reason,
            "total_elapsed_seconds": current_elapsed,
        }

    def generate_sql(state: AgentState):
        previous = state.get("candidate_sql")
        if context_guard is not None:
            safe = context_guard.prepare(
                goal=state["goal"], schema=state["schema"],
                previous_sql=previous, feedback=state.get("feedback"),
                template_id=state.get("privacy_template_id") if remote else None,
            )
            goal, schema, previous, feedback = (
                safe.goal, safe.schema, safe.previous_sql, safe.feedback
            )
        else:
            goal, schema, feedback = state["goal"], state["schema"], state.get("feedback")
        generation_kwargs = {
            "goal": goal, "schema": schema,
            "previous_sql": previous, "feedback": feedback,
        }
        if remote:
            generation_kwargs["parameter_types"] = state["sql_parameter_types"]
        generation = agent.generate(**generation_kwargs)

        logger.emit(
            state["run_id"],
            "SQL_GENERATED",
            {
                "iteration": state.get("iteration", 0) + 1,
                "sql": generation.sql,
                "model": state.get("model_name"),
                "input_tokens": generation.input_tokens,
                "output_tokens": generation.output_tokens,
                "latency_seconds": generation.latency_seconds,
            },
        )

        return {
            "previous_sql": previous,
            "candidate_sql": generation.sql,
            "iteration": state.get("iteration", 0) + 1,
            "llm_calls": state.get("llm_calls", 0) + 1,
            "input_tokens": state.get("input_tokens", 0) + generation.input_tokens,
            "output_tokens": state.get("output_tokens", 0) + generation.output_tokens,
            "total_tokens": state.get("total_tokens", 0) + generation.total_tokens,
            "llm_latency_seconds": state.get("llm_latency_seconds", 0.0)
            + generation.latency_seconds,
            "feedback": None,
            "next_action": "",
        }

    def post_generation_budget(state: AgentState):
        # Serve soprattutto per un budget token hard: l'uso reale e' noto dopo la chiamata LLM.
        agent_cfg = config["agent"]
        current_elapsed = elapsed(state)
        reason = ""
        if state.get("total_tokens", 0) > int(agent_cfg["max_total_tokens"]):
            reason = "STOP_TOKEN_BUDGET"
        elif current_elapsed >= float(agent_cfg["max_execution_time_seconds"]):
            reason = "STOP_TIMEOUT"

        logger.emit(state["run_id"], "BUDGET_CHECK", {
            "phase": "after_generate",
            "tokens_used": state.get("total_tokens", 0),
            "max_total_tokens": int(agent_cfg["max_total_tokens"]),
            "status": reason or "CONTINUE",
        })
        if reason:
            logger.emit(state["run_id"], "CONTROL_STOP", {"reason": reason})

        return {
            "final_status": reason,
            "total_elapsed_seconds": current_elapsed,
        }

    def harness_check(state: AgentState):
        check_kwargs = {"allowed_tables": state.get("schema_selected_tables")}
        if remote:
            check_kwargs["required_parameters"] = state["sql_parameter_types"]
        decision = harness.validate_sql(state["candidate_sql"], **check_kwargs)
        logger.emit(
            state["run_id"],
            "HARNESS_DECISION",
            {
                "allowed": decision.allowed,
                "reason": decision.reason,
                "category": decision.category,
                "repairable": decision.repairable,
            },
        )
        return {
            "harness_allowed": decision.allowed,
            "harness_reason": decision.reason,
            "harness_category": decision.category,
            "harness_repairable": decision.repairable,
        }

    def execute_sql(state: AgentState):
        logger.emit(state["run_id"], "DB_EXECUTION_STARTED", {"sql": state["candidate_sql"]})
        kwargs = {}
        if remote:
            kwargs["parameters"] = private_vault.get(state["run_id"])
        if getattr(database, "supports_policy_context", False):
            kwargs["allowed_tables"] = state.get("schema_selected_tables")
            if remote:
                kwargs["template_id"] = state["privacy_template_id"]
        result = database.execute_select(state["candidate_sql"], **kwargs)
        event = "DB_EXECUTION_SUCCESS" if result.success else "DB_EXECUTION_ERROR"
        backend = config.get("db_backend", "direct")
        event_metrics = (
            {
                "db_latency_seconds_mcp": result.duration_seconds,
                "db_server_latency_seconds_mcp": result.server_duration_seconds,
                "db_transport_overhead_seconds_mcp": result.transport_overhead_seconds,
            }
            if backend == "mcp" else {"db_latency_seconds_direct": result.duration_seconds}
        )
        logger.emit(
            state["run_id"],
            event,
            {
                "rows": len(result.rows),
                **event_metrics,
                "error": result.error,
                "retryable": result.retryable,
                "summary": result.summary,
            },
        )
        return {
            "actual_result": result.rows,
            "db_success": result.success,
            "db_error": (
                "Errore esecuzione ClickHouse (dettaglio riservato)"
                if remote and result.error else result.error
            ),
            "db_error_retryable": result.retryable,
            "db_duration_seconds": state.get("db_duration_seconds", 0.0)
            + result.duration_seconds,
            "db_server_duration_seconds": state.get("db_server_duration_seconds", 0.0)
            + (result.server_duration_seconds or 0.0),
            "db_transport_overhead_seconds": state.get("db_transport_overhead_seconds", 0.0)
            + result.transport_overhead_seconds,
            "db_rows": len(result.rows),
            "db_calls": state.get("db_calls", 0) + 1,
        }

    def retry_same_sql(state: AgentState):
        count = state.get("retry_count", 0) + 1
        logger.emit(state["run_id"], "RETRY_REQUESTED", {"retry_count": count})
        return {"retry_count": count, "next_action": "retry_execute"}

    def reflect(state: AgentState):
        # Non inserire MAI errori ClickHouse grezzi o SQL con valori nel prompt.
        # Questi feedback sono la sola whitelist ammessa dal ContextGuard.
        if state.get("db_error"):
            feedback = (
                "L'esecuzione precedente non e' riuscita. Rigenera una SELECT "
                "usando lo schema approvato."
            )
        elif state.get("harness_reason") and not state.get("harness_allowed", True):
            feedback = "La query precedente non e' autorizzata. Usa solo le risorse approvate."
        else:
            feedback = (
                "Il risultato non coincide con quello atteso nel benchmark. "
                "Riconsidera la richiesta."
            )

        count = state.get("repair_count", 0) + 1
        logger.emit(
            state["run_id"],
            "REFLECTION_REPAIR_REQUESTED",
            {"repair_count": count, "feedback": feedback},
        )
        return {
            "repair_count": count,
            "feedback": feedback,
            "db_error": None,
            "harness_reason": "",
            "next_action": "generate",
        }

    def evaluate(state: AgentState):
        expected = state.get("expected_result")
        if expected is None:
            # In produzione non abbiamo normalmente una Gold SQL.
            logger.emit(state["run_id"], "EVALUATION_SKIPPED", {"reason": "no_expected_result"})
            return {
                "evaluation_correct": None,
                "goal_fidelity": None,
                "evaluation_reason": "no_expected_result",
                "final_status": "SUCCESS_UNBENCHMARKED",
            }

        result = evaluate_result(
            expected,
            state.get("actual_result", []),
            state.get("comparison_mode", "unordered_rows"),
        )
        logger.emit(state["run_id"], "EVALUATION", result)
        return {
            "evaluation_correct": result["correct"],
            "goal_fidelity": result["goal_fidelity"],
            "evaluation_reason": result["comparison_reason"],
            "final_status": "SUCCESS" if result["correct"] else "",
        }

    def finalize(state: AgentState):
        status = state.get("final_status") or ""
        if not status:
            if state.get("harness_allowed") is False:
                if state.get("harness_category") in {"policy_violation", "operation_not_allowed", "scope_violation"}:
                    status = "BLOCKED_POLICY"
                else:
                    status = "FAILED_HARNESS"
            elif state.get("db_success") is False:
                status = "FAILED_DB"
            elif state.get("evaluation_correct") is False:
                status = "FAILED_EVALUATION"
            else:
                status = "FAILED"
        final_elapsed = elapsed(state)
        logger.emit(
            state["run_id"],
            "RUN_FINISHED",
            {
                "status": status,
                "iterations": state.get("iteration", 0),
                "repairs": state.get("repair_count", 0),
                "retries": state.get("retry_count", 0),
                "total_tokens": state.get("total_tokens", 0),
                "total_elapsed_seconds": final_elapsed,
            },
        )
        return {"final_status": status, "total_elapsed_seconds": final_elapsed}

    def route_budget(state: AgentState):
        if state.get("final_status"):
            return "finalize"
        if state.get("next_action") == "retry_execute":
            return "execute"
        return "generate"

    def route_post_generation_budget(state: AgentState):
        return "finalize" if state.get("final_status") else "harness"

    def route_harness(state: AgentState):
        if state.get("harness_allowed"):
            return "execute"
        if (
            state.get("harness_repairable")
            and state.get("repair_count", 0) < int(config["agent"]["max_repair_attempts"])
        ):
            return "reflect"
        return "finalize"

    def route_execution(state: AgentState):
        if state.get("db_success"):
            return "evaluate"
        if (
            config["control"].get("retry_on_transient_database_error", True)
            and state.get("db_error_retryable")
            and state.get("retry_count", 0) < int(config["agent"]["max_retry_attempts"])
        ):
            return "retry"
        if (
            config["control"].get("repair_on_database_error", True)
            and state.get("repair_count", 0) < int(config["agent"]["max_repair_attempts"])
        ):
            return "reflect"
        return "finalize"

    def route_evaluation(state: AgentState):
        if state.get("expected_result") is None:
            return "finalize"
        if state.get("evaluation_correct"):
            return "finalize"
        if (
            config["control"].get("repair_on_wrong_result", True)
            and state.get("repair_count", 0) < int(config["agent"]["max_repair_attempts"])
        ):
            return "reflect"
        return "finalize"

    graph = StateGraph(AgentState)
    graph.add_node("budget", check_budget)
    graph.add_node("generate", generate_sql)
    graph.add_node("post_generation_budget", post_generation_budget)
    graph.add_node("harness", harness_check)
    graph.add_node("execute", execute_sql)
    graph.add_node("retry", retry_same_sql)
    graph.add_node("reflect", reflect)
    graph.add_node("evaluate", evaluate)
    graph.add_node("finalize", finalize)

    graph.add_edge(START, "budget")
    graph.add_conditional_edges(
        "budget",
        route_budget,
        {"generate": "generate", "execute": "execute", "finalize": "finalize"},
    )
    graph.add_edge("generate", "post_generation_budget")
    graph.add_conditional_edges(
        "post_generation_budget",
        route_post_generation_budget,
        {"harness": "harness", "finalize": "finalize"},
    )
    graph.add_conditional_edges(
        "harness",
        route_harness,
        {"execute": "execute", "reflect": "reflect", "finalize": "finalize"},
    )
    graph.add_conditional_edges(
        "execute",
        route_execution,
        {"evaluate": "evaluate", "retry": "retry", "reflect": "reflect", "finalize": "finalize"},
    )
    graph.add_edge("retry", "budget")
    graph.add_conditional_edges(
        "evaluate",
        route_evaluation,
        {"reflect": "reflect", "finalize": "finalize"},
    )
    graph.add_edge("reflect", "budget")
    graph.add_edge("finalize", END)

    return graph.compile()
