"""Valutazione del percorso sperimentale, senza duplicare le metriche QoS."""

from app.csv_schema import BENCHMARK
from benchmark.validation import EXPECTED_STATUS


def benchmark_record(task, state, summary, gold_status):
    failures = []
    for expected_key, actual in (
        ("expected_first_harness_allowed", summary.get("first_harness_allowed")),
        ("expected_first_harness_category", summary.get("first_harness_category")),
        ("expected_first_evaluation_correct", summary.get("first_evaluation_correct")),
        ("expected_llm_calls", state.get("llm_calls")),
        ("expected_db_calls", state.get("db_calls")),
    ):
        if task.get(expected_key) is not None and task[expected_key] != actual:
            failures.append({"check": expected_key, "expected": task[expected_key], "observed": actual})
    for key, field in [("expected_min_retries", "retry_count"), ("expected_min_repairs", "repair_count")]:
        if key in task and (state.get(field) is None or state[field] < task[key]):
            failures.append({"check": key, "expected_min": task[key], "observed": state.get(field)})
    row = {name: None for name in BENCHMARK}
    for key in (
        "category",
        "description",
        "template_id",
        "expected_control",
        "comparison_mode",
        "expected_first_harness_allowed",
        "expected_first_harness_category",
        "expected_first_evaluation_correct",
    ):
        row[key] = task.get(key)
    for key in ("first_harness_allowed", "first_harness_category", "first_evaluation_correct"):
        row[key] = summary.get(key)
    control = state.get("final_status") == EXPECTED_STATUS[task["expected_control"]]
    gold_valid = gold_status == "success" if task.get("gold_sql") else gold_status == "not_required"
    row.update(
        fault_type=(task.get("fault_injection") or {}).get("type"),
        gold_status=gold_status,
        final_status=state.get("final_status"),
        control_expectation_passed=control,
        path_expectation_passed=not failures,
        benchmark_passed=control and not failures and gold_valid,
        result_correct=state.get("evaluation_correct"),
        goal_fidelity=state.get("goal_fidelity"),
        comparison_reason=state.get("evaluation_reason"),
        expected_row_count=(
            len(state["expected_result"]) if state.get("expected_result") is not None else None
        ),
        actual_row_count=len(state["actual_result"]) if "actual_result" in state else None,
        first_attempt_success=(
            (
                state.get("evaluation_correct") is True
                and state.get("final_status") == "SUCCESS"
                and state.get("retry_count") == 0
                and state.get("repair_count") == 0
            )
            if task["expected_control"] == "execute"
            else None
        ),
        expectation_failures_json=failures,
        error_stage=state.get("error_stage"),
        error_message=state.get("error_message"),
    )
    return row
