"""Esegue le prove e produce soltanto audit.csv, qos.csv e benchmark.csv."""

from __future__ import annotations

import argparse
import os
from dotenv import load_dotenv
from app.config import load_constraints, load_yaml
from app.database_factory import create_database
from app.agent import SQLAgent
from app.export import CSVOutput, VERSION, collection_dir
from app.runtime import ControlledSQLRuntime
from benchmark.faults import FaultInjectingDatabase, FaultInjectingSQLAgent
from benchmark.results_store import benchmark_record
from benchmark.scenarios import expand_scenarios
from benchmark.validation import task_config, task_parameters, validate_benchmark


def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", default="config/benchmark.yaml")
    p.add_argument("--profile", choices=["negozio_local", "energia_remote"])
    p.add_argument("--backend", choices=["direct", "mcp"])
    p.add_argument("--models", nargs="+")
    p.add_argument("--tasks", nargs="+")
    p.add_argument("--repetitions", type=int)
    p.add_argument("--campaign-id", help="Stesso ID per raccogliere Direct e MCP negli stessi tre CSV")
    p.add_argument("--output-dir", help="Cartella base delle campagne")
    p.add_argument("--check-only", action="store_true")
    return p.parse_args()


def execute_gold(database, runtime, task, parameters, trace):
    if not task.get("gold_sql"):
        return None, {}, "not_required"
    trace.phase, trace.node = "gold", "gold"
    request = runtime.prepare(task.get("goal", ""), task.get("template_id"), parameters)
    trace.emit("GOLD_STARTED", sql=task["gold_sql"], parameters_json=request.parameters)
    extra = {"parameters": request.parameters or None}
    if getattr(database, "supports_policy_context", False):
        extra["template_id"] = request.template_id
    result = database.execute_select(task["gold_sql"], **extra)
    trace.emit(
        "GOLD_SUCCESS" if result.success else "GOLD_ERROR",
        sql=task["gold_sql"],
        result_json=result.rows if result.success else None,
        row_count=len(result.rows),
        message=result.error,
        duration_seconds=result.duration_seconds,
        details_json={
            "server_harness": result.server_harness,
            "server_duration_seconds": result.server_duration_seconds,
            "transport_overhead_seconds": result.transport_overhead_seconds,
        },
    )
    backend = runtime.config["db_backend"]
    metrics = {"gold_db_latency_seconds_" + backend: result.duration_seconds}
    if backend == "mcp":
        metrics.update(
            gold_db_server_latency_seconds_mcp=result.server_duration_seconds,
            gold_db_transport_overhead_seconds_mcp=result.transport_overhead_seconds,
        )
    if not result.success or (task.get("require_nonempty_gold") and not result.rows):
        error = RuntimeError(result.error or "Gold vuota : scegliere parametri con dati disponibili")
        error.gold_metrics = metrics
        raise error
    return result.rows, metrics, "success"


def run_one(base, bench, task, model, repetition, output):
    config = task_config(base, bench, task)
    model_name = os.environ[model["name_env"]]
    runtime = ControlledSQLRuntime(config, model["provider"], model_name, output=output)
    trace = runtime.new_trace(model_id=model["id"], task_id=task["id"], repetition=repetition, scenario_id=task.get("scenario_id", ""))
    trace.emit("RUN_STARTED", details_json={"version": VERSION, "config": config, "task": task})
    database = None
    gold_metrics, expected = {}, None
    gold_status = "not_required" if not task.get("gold_sql") else "failed"
    stage = "setup"
    try:
        parameters = task_parameters(config, task)
        database = create_database(config)
        stage = "gold"
        expected, gold_metrics, gold_status = execute_gold(database, runtime, task, parameters, trace)
        stage = "setup"
        trace.phase = "setup"
        fault = task.get("fault_injection")
        runtime.database = FaultInjectingDatabase(database, fault)
        runtime.agent = FaultInjectingSQLAgent(SQLAgent(config, model["provider"], model_name), fault)
        state = runtime.run(
            task.get("goal", ""),
            expected_result=expected,
            comparison_mode=task.get("comparison_mode", "unordered_rows"),
            model_id=model["id"],
            template_id=task.get("template_id"),
            parameters=parameters,
            trace=trace,
            gold_metrics=gold_metrics,
        )
    except Exception as exc:
        # Il runner registra anche un errore prima dell'avvio del workflow.
        if trace.finished:
            raise
        message = output.redactor.text(str(exc))
        gold_metrics = getattr(exc, "gold_metrics", gold_metrics)
        state = {
            "run_id": trace.run_id,
            "final_status": "INVALID_GOLD" if stage == "gold" else "FAILED_SETUP",
            "workflow_started": False,
            "metrics_complete": False,
            "error_stage": stage,
            "error_message": message,
            "expected_result": expected,
        }
        trace.emit("RUN_ERROR", status=state["final_status"], message=message, category=type(exc).__name__)
        trace.finish(state, gold_metrics)
    finally:
        if database is not None:
            try:
                close = getattr(database, "close", None)
                if close:
                    close()
            except Exception as exc:
                print("Chiusura DB non riuscita : " + output.redactor.text(str(exc)))
    record = benchmark_record(task, state, trace.summary, gold_status)
    record.update(
        benchmark_name=bench["name"],
        oracle_feedback_enabled=expected is not None and config["control"]["repair_on_wrong_result"],
    )
    output.append("benchmark", {**trace.identity, **record})
    print(
        f"[{model['id']}] {task['id']} scenario={task.get('scenario_id') or '-'} rep={repetition} {'PASS' if record['benchmark_passed'] else 'FAIL'} "
        f"status={state['final_status']} correct={record['result_correct']}"
    )
    if state.get("error_message"):
        print("  " + output.redactor.text(state["error_message"]))
    return record


def main():
    load_dotenv()
    args = parse_args()
    base = load_constraints(profile=args.profile, backend=args.backend)
    spec = load_yaml(args.config)
    bench = spec["benchmark"]
    for selected, items, key in [(args.tasks, spec["tasks"], "id"), (args.models, bench["models"], "id")]:
        if selected and set(selected) - {item[key] for item in items}:
            raise ValueError("Selezione di task o modelli non valida")
    if args.tasks:
        spec["tasks"] = [t for t in spec["tasks"] if t["id"] in args.tasks]
    if args.models:
        bench["models"] = [m for m in bench["models"] if m["id"] in args.models]
    if args.repetitions is not None:
        bench["repetitions"] = args.repetitions
    task_count = len(spec["tasks"])
    spec["tasks"] = expand_scenarios(base, spec)
    validate_benchmark(base, spec)
    if args.check_only:
        print(
            f"Verifica locale OK : {task_count} task; {len(spec['tasks'])} combinazioni task/scenario; {len(spec['tasks']) * len(bench['models']) * bench['repetitions']} run previste; {base['db_profile']}; {base['db_backend']}. Nessuna chiamata DB/LLM."
        )
        return
    if any(
        not os.getenv(m["name_env"], "").strip() or os.environ[m["name_env"]].startswith("INSERISCI_")
        for m in bench["models"]
    ):
        raise ValueError("Configurare i nomi dei modelli selezionati nel .env")
    output = CSVOutput(collection_dir(args.output_dir or bench["output_dir"], args.campaign_id))
    passed = total = 0
    abort = False
    for model in bench["models"]:
        for task in spec["tasks"]:
            for repetition in range(1, bench["repetitions"] + 1):
                record = run_one(base, bench, task, model, repetition, output)
                total += 1
                passed += int(record["benchmark_passed"])
                if record["gold_status"] == "failed" or record["error_stage"] == "setup":
                    abort = True
                    break
            if abort:
                break
        if abort:
            break
    print(f"Sintesi : {passed}/{total} prove superate. Cartella : {output.directory}")
    if abort:
        raise SystemExit("Campagna interrotta : correggere setup/Gold prima di proseguire")


if __name__ == "__main__":
    main()
