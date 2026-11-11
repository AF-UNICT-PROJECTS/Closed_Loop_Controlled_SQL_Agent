"""Stato esplicito del workflow LangGraph. Non contiene credenziali."""

from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    run_id: str
    model_id: str
    model_name: str
    db_profile: str
    db_backend: str
    goal: str
    schema: str
    schema_selected_tables: list[str]
    schema_selection_seconds: float
    template_id: str | None
    parameters: dict
    sql_parameter_types: dict
    expected_result: list[dict[str, Any]] | None
    comparison_mode: str
    candidate_sql: str
    previous_sql: str | None
    feedback: str | None
    harness_allowed: bool
    harness_reason: str
    harness_category: str
    harness_repairable: bool
    actual_result: list[dict[str, Any]]
    db_success: bool
    db_error: str | None
    db_error_retryable: bool
    db_duration_seconds: float
    db_server_duration_seconds: float | None
    db_transport_overhead_seconds: float | None
    db_rows: int
    evaluation_correct: bool | None
    goal_fidelity: float | None
    evaluation_reason: str | None
    iteration: int
    repair_count: int
    retry_count: int
    llm_calls: int
    db_calls: int
    db_calls_simulated: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    token_usage_complete: bool
    budget_tokens_used: int
    tokens_simulated: bool
    llm_latency_seconds: float
    total_elapsed_seconds: float
    final_status: str
    next_action: str
    start_time: float
    workflow_started: bool
    metrics_complete: bool
    max_total_tokens: int
    max_iterations: int
    max_llm_calls: int
    max_execution_time_seconds: float
    error_stage: str | None
    error_message: str | None
