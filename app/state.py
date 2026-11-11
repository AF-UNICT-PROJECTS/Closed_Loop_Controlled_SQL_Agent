# 31102026-03112026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : 

# Aggiunti 4 campi al TypedDict AgentState: db_profile, db_backend, schema_selected_tables, schema_selection_seconds.
# Questi metadati accompagnano la run e i risultati del benchmark.

from __future__ import annotations

from typing import Any, TypedDict

# eredita da TypedDict (cioÃ¨ da un dizionario) e con total = false tutte le chiavi del dizionario sono opzionali
class AgentState(TypedDict, total=False):
    # IdentitÃ  dell'esecuzione
    run_id: str
    model_id: str
    model_name: str

    # Goal e contesto
    goal: str
    schema: str
    #new fields for remote database handling
    db_profile: str
    db_backend: str
    schema_selected_tables: list[str]
    schema_selection_seconds: float
    privacy_template_id: str | None
    sql_parameter_types: dict[str, str]
    # 
    expected_result: list[dict[str, Any]] | None
    comparison_mode: str

    # SQL e feedback
    candidate_sql: str
    previous_sql: str | None
    feedback: str | None

    # Harness
    harness_allowed: bool
    harness_reason: str
    harness_category: str
    harness_repairable: bool

    # DB
    actual_result: list[dict[str, Any]]
    db_success: bool
    db_error: str | None
    db_error_retryable: bool
    db_duration_seconds: float
    db_server_duration_seconds: float
    db_transport_overhead_seconds: float
    db_rows: int

    # Evaluator
    evaluation_correct: bool | None
    goal_fidelity: float | None
    evaluation_reason: str | None

    # Contatori e QoS
    iteration: int
    repair_count: int
    retry_count: int
    llm_calls: int
    db_calls: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    llm_latency_seconds: float
    total_elapsed_seconds: float

    # Stato del controller
    final_status: str
    next_action: str
    start_time: float
