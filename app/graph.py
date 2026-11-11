"""Closed loop : budget, generazione, Harness, DB, Retry e Reflection."""

from __future__ import annotations

import time
from langgraph.graph import END, START, StateGraph
from app.evaluator import evaluate_result
from app.state import AgentState


def build_graph(agent, harness, database, trace, config):
    limits = config["agent"]
    remote = config["db_profile"] == "energia_remote"

    def elapsed(state):
        return time.perf_counter() - state["start_time"]

    def budget(state, after=False):
        reason = ""
        tokens = state["budget_tokens_used"]
        if tokens > limits["max_total_tokens"] if after else tokens >= limits["max_total_tokens"]:
            reason = "STOP_TOKEN_BUDGET"
        elif elapsed(state) >= limits["max_execution_time_seconds"]:
            reason = "STOP_TIMEOUT"
        elif not after and state["iteration"] >= limits["max_iterations"]:
            reason = "STOP_MAX_ITERATIONS"
        elif not after and state["llm_calls"] >= limits["max_llm_calls"]:
            reason = "STOP_MAX_LLM_CALLS"
        trace.emit(
            "BUDGET_CHECK",
            status=reason or "CONTINUE",
            iteration=state["iteration"],
            details_json={
                "position": "after_generate" if after else "before_generate_or_retry",
                "budget_tokens_used": tokens,
                "max_total_tokens": limits["max_total_tokens"],
            },
        )
        if reason:
            trace.emit("CONTROL_STOP", status=reason)
        return {"final_status": reason}

    def generate(state):
        calls = state["llm_calls"] + 1
        trace.snapshot["llm_calls"] = calls
        start = time.perf_counter()
        try:
            generation = agent.generate(
                goal=state["goal"],
                schema=state["schema"],
                previous_sql=state.get("candidate_sql"),
                feedback=state.get("feedback"),
                parameter_types=state["sql_parameter_types"],
                parameters=state["parameters"],
                trace=trace,
            )
        except Exception as exc:
            usage = getattr(exc, "usage", {})
            for name in ("input_tokens", "output_tokens", "total_tokens"):
                trace.snapshot[name] = state[name] + int(usage.get(name, 0) or 0)
            trace.snapshot.update(
                llm_latency_seconds=state["llm_latency_seconds"] + time.perf_counter() - start,
                token_usage_complete=state["token_usage_complete"]
                and all(usage.get(k) is not None for k in ("input_tokens", "output_tokens", "total_tokens")),
                budget_tokens_used=state["budget_tokens_used"] + int(usage.get("total_tokens", 0) or 0),
                error_stage="llm",
            )
            raise
        iteration = state["iteration"] + 1
        trace.emit(
            "SQL_GENERATED",
            sql=generation.sql if generation.original_sql is None else generation.original_sql,
            iteration=iteration,
            duration_seconds=generation.latency_seconds,
            details_json={
                "input_tokens": generation.input_tokens,
                "output_tokens": generation.output_tokens,
                "total_tokens": generation.total_tokens,
                "usage_complete": generation.usage_complete,
            },
        )
        if generation.fault_type:
            trace.emit(
                "FAULT_INJECTED",
                sql=generation.sql,
                iteration=iteration,
                simulated=True,
                category=generation.fault_type,
                details_json={"budget_tokens": generation.budget_tokens},
            )
        return {
            "previous_sql": state.get("candidate_sql"),
            "candidate_sql": generation.sql,
            "iteration": iteration,
            "llm_calls": calls,
            "input_tokens": state["input_tokens"] + generation.input_tokens,
            "output_tokens": state["output_tokens"] + generation.output_tokens,
            "total_tokens": state["total_tokens"] + generation.total_tokens,
            "token_usage_complete": state["token_usage_complete"] and generation.usage_complete,
            "budget_tokens_used": state["budget_tokens_used"]
            + (generation.total_tokens if generation.budget_tokens is None else generation.budget_tokens),
            "tokens_simulated": state["tokens_simulated"] or generation.budget_tokens is not None,
            "llm_latency_seconds": state["llm_latency_seconds"] + generation.latency_seconds,
            "feedback": None,
            "next_action": "",
        }

    def check_harness(state):
        decision = harness.validate_sql(
            state["candidate_sql"],
            allowed_tables=state["schema_selected_tables"],
            required_parameters=state["sql_parameter_types"] if remote else None,
        )
        trace.emit(
            "HARNESS_DECISION",
            sql=state["candidate_sql"],
            iteration=state["iteration"],
            allowed=decision.allowed,
            category=decision.category,
            repairable=decision.repairable,
            message=decision.reason,
        )
        return {
            "harness_allowed": decision.allowed,
            "harness_reason": decision.reason,
            "harness_category": decision.category,
            "harness_repairable": decision.repairable,
        }

    def execute(state):
        trace.emit(
            "DB_EXECUTION_STARTED",
            sql=state["candidate_sql"],
            parameters_json=state["parameters"],
            iteration=state["iteration"],
        )
        kwargs = {"parameters": state["parameters"] or None}
        if getattr(database, "supports_policy_context", False):
            kwargs.update(allowed_tables=state["schema_selected_tables"], template_id=state["template_id"])
        trace.snapshot["db_calls"] = state["db_calls"] + 1
        start = time.perf_counter()
        try:
            result = database.execute_select(state["candidate_sql"], **kwargs)
        except Exception:
            trace.snapshot.update(
                db_duration_seconds=state["db_duration_seconds"] + time.perf_counter() - start,
                db_server_duration_seconds=None,
                db_transport_overhead_seconds=None,
                error_stage="database",
            )
            raise
        if result.server_harness:
            decision = result.server_harness
            trace.emit(
                "MCP_HARNESS_DECISION",
                allowed=decision["allowed"],
                category=decision["category"],
                message=decision["reason"],
                repairable=decision["repairable"],
                iteration=state["iteration"],
            )
        trace.emit(
            "DB_EXECUTION_SUCCESS" if result.success else "DB_EXECUTION_ERROR",
            result_json=result.rows if result.success else None,
            row_count=len(result.rows),
            message=result.error,
            retryable=result.retryable,
            simulated=result.simulated,
            iteration=state["iteration"],
            duration_seconds=None if result.simulated else result.duration_seconds,
            details_json={
                "server_duration_seconds": result.server_duration_seconds,
                "transport_overhead_seconds": result.transport_overhead_seconds,
                "summary": result.summary,
            },
        )

        def accumulate(field, value):
            if result.simulated:
                return state[field]
            return state[field] + value if state[field] is not None and value is not None else None

        return {
            "actual_result": result.rows,
            "db_success": result.success,
            "db_error": result.error,
            "db_error_retryable": result.retryable,
            "db_rows": len(result.rows),
            "db_calls": state["db_calls"] + 1,
            "db_calls_simulated": state["db_calls_simulated"] + int(result.simulated),
            "db_duration_seconds": state["db_duration_seconds"]
            + (0 if result.simulated else result.duration_seconds),
            "db_server_duration_seconds": accumulate(
                "db_server_duration_seconds", result.server_duration_seconds
            ),
            "db_transport_overhead_seconds": accumulate(
                "db_transport_overhead_seconds", result.transport_overhead_seconds
            ),
        }

    def retry(state):
        trace.emit("RETRY_REQUESTED", iteration=state["iteration"], message=state.get("db_error"))
        return {"retry_count": state["retry_count"] + 1, "next_action": "retry_execute"}

    def reflect(state):
        if state.get("db_error"):
            feedback = "Errore restituito da ClickHouse o dal servizio DB : " + state["db_error"]
        elif state.get("harness_allowed") is False:
            feedback = "SQL rifiutata dal Control Harness : " + state["harness_reason"]
        else:
            feedback = "Il risultato non coincide con quello atteso nel benchmark : " + str(
                state.get("evaluation_reason")
            )
        feedback += ". Correggi la SELECT usando la richiesta e lo schema forniti."
        trace.emit(
            "REFLECTION_REPAIR_REQUESTED",
            message=feedback,
            sql=state["candidate_sql"],
            iteration=state["iteration"],
        )
        return {
            "repair_count": state["repair_count"] + 1,
            "feedback": feedback,
            "db_error": None,
            "harness_reason": "",
            "next_action": "generate",
        }

    def evaluate(state):
        if state.get("expected_result") is None:
            trace.emit("EVALUATION_SKIPPED", message="Nessun risultato Gold disponibile")
            return {
                "evaluation_correct": None,
                "goal_fidelity": None,
                "final_status": "SUCCESS_UNBENCHMARKED",
            }
        result = evaluate_result(
            state["expected_result"], state.get("actual_result", []), state["comparison_mode"]
        )
        trace.emit("EVALUATION", details_json=result, iteration=state["iteration"])
        return {
            "evaluation_correct": result["correct"],
            "goal_fidelity": result["goal_fidelity"],
            "evaluation_reason": result["comparison_reason"],
            "final_status": "SUCCESS" if result["correct"] else "",
        }

    def finalize(state):
        status = state.get("final_status")
        if not status:
            if state.get("harness_allowed") is False:
                status = "BLOCKED_POLICY" if not state.get("harness_repairable") else "FAILED_HARNESS"
            elif state.get("db_success") is False:
                status = "FAILED_DB"
            elif state.get("evaluation_correct") is False:
                status = "FAILED_EVALUATION"
            else:
                status = "FAILED"
        return {"final_status": status, "total_elapsed_seconds": elapsed(state)}

    def route_budget(state):
        return (
            "finalize"
            if state.get("final_status")
            else "execute" if state.get("next_action") == "retry_execute" else "generate"
        )

    def route_harness(state):
        if state["harness_allowed"]:
            return "execute"
        return (
            "reflect"
            if state["harness_repairable"] and state["repair_count"] < limits["max_repair_attempts"]
            else "finalize"
        )

    def route_execute(state):
        if state["db_success"]:
            return "evaluate"
        if (
            config["control"]["retry_on_transient_database_error"]
            and state["db_error_retryable"]
            and state["retry_count"] < limits["max_retry_attempts"]
        ):
            return "retry"
        return (
            "reflect"
            if config["control"]["repair_on_database_error"]
            and state["repair_count"] < limits["max_repair_attempts"]
            else "finalize"
        )

    def route_evaluate(state):
        if state.get("expected_result") is None or state.get("evaluation_correct"):
            return "finalize"
        return (
            "reflect"
            if config["control"]["repair_on_wrong_result"]
            and state["repair_count"] < limits["max_repair_attempts"]
            else "finalize"
        )

    def observed(name, function):
        def call(state):
            trace.node = name
            trace.snapshot.update(state)
            update = function(state)
            trace.snapshot.update(update)
            return update

        return call

    graph = StateGraph(AgentState)
    for name, function in {
        "budget": budget,
        "generate": generate,
        "post_generation_budget": lambda s: budget(s, True),
        "harness": check_harness,
        "execute": execute,
        "retry": retry,
        "reflect": reflect,
        "evaluate": evaluate,
        "finalize": finalize,
    }.items():
        graph.add_node(name, observed(name, function))
    graph.add_edge(START, "budget")
    graph.add_conditional_edges(
        "budget", route_budget, {"generate": "generate", "execute": "execute", "finalize": "finalize"}
    )
    graph.add_edge("generate", "post_generation_budget")
    graph.add_conditional_edges(
        "post_generation_budget",
        lambda s: "finalize" if s.get("final_status") else "harness",
        {"finalize": "finalize", "harness": "harness"},
    )
    graph.add_conditional_edges(
        "harness", route_harness, {"execute": "execute", "reflect": "reflect", "finalize": "finalize"}
    )
    graph.add_conditional_edges(
        "execute",
        route_execute,
        {"evaluate": "evaluate", "retry": "retry", "reflect": "reflect", "finalize": "finalize"},
    )
    graph.add_conditional_edges("evaluate", route_evaluate, {"reflect": "reflect", "finalize": "finalize"})
    graph.add_edge("retry", "budget")
    graph.add_edge("reflect", "budget")
    graph.add_edge("finalize", END)
    return graph.compile()
