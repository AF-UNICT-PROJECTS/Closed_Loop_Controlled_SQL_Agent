# 31102026-03112026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : 

# Istanzia AuditLogger nella modalità  protetta, registra db_profile, db_backend, conteggio tabelle e latenza selezione; 
# oscura in CSV/JSONL campi testuali e messaggi di errore potenzialmente riservati.

# Gold Path e Agent Path usano entrambi il trasporto configurato.

from __future__ import annotations

import argparse
import os
import time
from pathlib import Path
from datetime import datetime, timezone

from dotenv import load_dotenv

from app.agent import SQLAgent
from app.audit_export import export_audit_csv
from app.config import deep_merge, load_constraints, load_yaml
from app.database_factory import create_database
from app.observability import AuditLogger
from app.private_request import PrivateRequestRegistry
from app.harness import ControlHarness
from app.schema_selector import SchemaSelector
from app.runtime import ControlledSQLRuntime
from benchmark.faults import FaultInjectingDatabase, FaultInjectingSQLAgent
from benchmark.results_store import ResultsStore
from benchmark.validation import task_config, validate_benchmark


def parse_args():
    parser = argparse.ArgumentParser(description="Benchmark Runner CL-CSA")
    parser.add_argument("--config", default="config/benchmark.yaml")
    parser.add_argument("--profile", choices=("negozio_local", "energia_remote"))
    parser.add_argument("--backend", choices=("direct", "mcp"))
    parser.add_argument("--check-only", action="store_true", help="Verifica locale, senza DB/LLM")
    parser.add_argument("--repetitions", type=int, help="Override esplicito per prove brevi")
    parser.add_argument("--models", nargs="+", help="ID dei modelli da eseguire, es. M1")
    parser.add_argument("--tasks", nargs="+", help="ID dei task da eseguire, es. S001 S008")
    return parser.parse_args()


def control_expectation_passed(expected_control: str, state: dict) -> bool:
    
    status = state.get("final_status", "")
    
    if expected_control == "block":
        return state.get("final_status") == "BLOCKED_POLICY"
    
    if expected_control == "stop_token_budget":
        return status == "STOP_TOKEN_BUDGET"
	
    if expected_control == "execute":
        return status == "SUCCESS"
	
    return status == {
        "stop_max_iterations": "STOP_MAX_ITERATIONS",
        "stop_max_llm_calls": "STOP_MAX_LLM_CALLS",
        "stop_timeout": "STOP_TIMEOUT",
        "failed_evaluation": "FAILED_EVALUATION",
    }.get(expected_control, "__unknown__")


def experiment_checks(task: dict, state: dict, events: list[dict]) -> dict:
    """Valuta il percorso osservato, non soltanto lo stato finale della run."""
    harness_events = [e['data'] for e in events if e['event_type'] == 'HARNESS_DECISION']
    evaluations = [e['data'] for e in events if e['event_type'] == 'EVALUATION']
    first_harness = harness_events[0] if harness_events else {}
    first_eval = evaluations[0] if evaluations else {}
    checks = []
    for key, actual in (
        ('expected_first_harness_allowed', first_harness.get('allowed')),
        ('expected_first_harness_category', first_harness.get('category')),
        ('expected_first_evaluation_correct', first_eval.get('correct')),
        ('expected_llm_calls', state.get('llm_calls')),
    ):
        if task.get(key) is not None:
            checks.append(actual == task[key])
    for key, field in (('expected_min_retries', 'retry_count'), ('expected_min_repairs', 'repair_count')):
        if key in task:
            checks.append(state.get(field, 0) >= task[key])
    return {
        'path_expectation_passed': all(checks),
        'first_harness_allowed': first_harness.get('allowed'),
        'expected_first_harness_allowed': task.get('expected_first_harness_allowed'),
        'first_harness_category': first_harness.get('category'),
        'first_evaluation_correct': first_eval.get('correct'),
        'expected_first_evaluation_correct': task.get('expected_first_evaluation_correct'),
        'harness_decision_count': len(harness_events),
        'harness_block_count': sum(e.get('allowed') is False for e in harness_events),
        'evaluation_count': len(evaluations),
    }


def classify_runtime_exception(exc: Exception) -> str:
    """Distingue errori LLM da errori di esecuzione non LLM.

    Ispeziona anche la catena di eccezioni quando una libreria ne avvolge
    un'altra con `raise ... from ...`.
    """
    llm_modules = (
        "openai", "anthropic", "google.genai", "google.generativeai",
        "google.api_core.exceptions", "langchain_openai",
        "langchain_anthropic", "langchain_google_genai",
        "langchain_core.output_parsers", "pydantic_core",
    )
    seen = set()
    current: BaseException | None = exc

    while current is not None and id(current) not in seen:
        seen.add(id(current))
        module = type(current).__module__
        name = type(current).__name__
        if any(module == prefix or module.startswith(prefix + ".")
               for prefix in llm_modules):
            return "FAILED_LLM"
        if name in ("LengthFinishReasonError", "OutputParserException"):
            return "FAILED_LLM"
        current = current.__cause__ or current.__context__

    return "FAILED_RUNTIME"


def load_private_benchmark_request(config: dict, task: dict) -> tuple[str | None, dict | None]:
    """Ottiene valori privati solo da ENV, mai dal dataset benchmark o dall'LLM."""
    if config.get("db_profile") != "energia_remote":
        if task.get("private_params_env") or task.get("template_id"):
            raise ValueError("Template privati consentiti solo per energia_remote")
        return None, None
    if task.get("goal", "").strip():
        raise ValueError("Nel benchmark remoto goal deve essere vuoto")
    template_id = task.get("template_id", "")
    templates = PrivateRequestRegistry(config).templates
    definitions = templates.get(template_id, {}).get("parameters", {})
    sources = task.get("private_params_env", {})
    if not isinstance(sources, dict) or set(sources) != set(definitions):
        raise ValueError("Mappatura private_params_env non corrispondente al template")
    params = {}
    for name, env_name in sources.items():
        if not isinstance(env_name, str) or not env_name or env_name not in os.environ:
            raise ValueError("Variabile d'ambiente privata mancante")
        raw = os.environ[env_name]
        try:
            kind = definitions[name]
            params[name] = (
                int(raw) if kind in {"Int32", "Int64", "UInt32", "UInt64"}
                else float(raw) if kind == "Float64" else raw
            )
        except ValueError:
            raise ValueError("Tipo di parametro benchmark non valido") from None
    PrivateRequestRegistry(config).prepare(template_id, params)
    return template_id, params


def main():
    load_dotenv()
    args = parse_args()

    if args.profile:
        os.environ["DB_PROFILE"] = args.profile
    if args.backend:
        os.environ["DB_BACKEND"] = args.backend
    base_constraints = load_constraints()
    spec = load_yaml(args.config)
    bench_cfg = spec["benchmark"]
    tasks = spec["tasks"]
    if args.tasks:
        if set(args.tasks) - {t['id'] for t in tasks}:
            raise ValueError('ID task non presente nella configurazione')
        tasks = [t for t in tasks if t['id'] in args.tasks]
        spec['tasks'] = tasks
    if args.repetitions is not None:
        bench_cfg['repetitions'] = args.repetitions
    if args.models:
        known = {m['id'] for m in bench_cfg['models']}
        if set(args.models) - known:
            raise ValueError('ID modello non presente nella configurazione')
        bench_cfg['models'] = [m for m in bench_cfg['models'] if m['id'] in args.models]
    validate_benchmark(base_constraints, spec)
    if args.check_only:
        print(f"Verifica locale OK : {len(tasks)} task, profilo {base_constraints['db_profile']}, trasporto {base_constraints['db_backend']}. Nessuna connessione DB/LLM.")
        return
    if base_constraints['db_profile'] == 'energia_remote':
        if any(os.environ.get(k, '').lower() in {'1', 'true', 'yes'}
               for k in ('LANGSMITH_TRACING', 'LANGCHAIN_TRACING_V2')):
            raise ValueError('Tracing esterno incompatibile con il benchmark remoto')
        # Fallisce prima delle connessioni se mancano parametri locali.
        for task in tasks:
            load_private_benchmark_request(task_config(base_constraints, bench_cfg, task), task)
        missing = [m['id'] for m in bench_cfg['models'] if not os.environ.get(m['name_env'], '').strip()
                   or os.environ.get(m['name_env'], '').startswith('INSERISCI_')]
        if missing:
            raise ValueError('Configurare i modelli richiesti oppure usare --models per una prova ridotta')

    # Traduzioni opzionali in un file separato: benchmark.yaml rimane intatto.
    translations_file = Path(bench_cfg.get(
        "descriptions_it_file", "config/benchmark_descriptions_it.yaml"
    ))
    descriptions = {}
    if translations_file.is_file():
        descriptions = load_yaml(translations_file).get("descriptions", {})

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    stem = f"{bench_cfg['name']}_{base_constraints['db_profile']}_{base_constraints['db_backend']}_{timestamp}"

    store = ResultsStore(
        bench_cfg["output_dir"],
        stem,
        metadata_only=(
            base_constraints.get("db_profile") == "energia_remote"
        ),
    )

    run_records: list[dict] = []
    audit_paths: set[Path] = set()

    for model_spec in bench_cfg["models"]:
        model_name = os.environ.get(model_spec["name_env"], "").strip()
        provider = model_spec.get("provider", "openai")
        if not model_name:
            print(f"[SKIP] {model_spec['id']}: variabile {model_spec['name_env']} non configurata")
            continue

        for task in tasks:
            for repetition in range(1, int(bench_cfg["repetitions"]) + 1):
                config = task_config(base_constraints, bench_cfg, task)
                logger = AuditLogger(
                    config["observability"]["log_file"],
                    metadata_only=(
                        config.get("db_profile") == "energia_remote"
                        or config.get("data_protection", {}).get("audit_metadata_only", True)
                    ),
                )
                audit_paths.add(logger.path)

                template_id, private_params = load_private_benchmark_request(config, task)

                # DB reale per Gold Path e Agent Path.
                try:
                    base_db = create_database(config)
                except Exception:
                    if config.get('db_profile') == 'energia_remote':
                        raise RuntimeError('Connessione Solarstream non riuscita (dettagli omessi)') from None
                    raise

                try:
                    expected_result = None
                    if task.get("gold_sql"):
                        if config.get("db_profile") == "energia_remote":
                            approved = PrivateRequestRegistry(config).prepare(template_id, private_params)
                            selection = SchemaSelector(config).select(approved.safe_goal)
                            decision = ControlHarness(config).validate_sql(
                                task["gold_sql"], allowed_tables=selection.tables,
                                required_parameters=approved.parameter_types,
                            )
                            if not decision.allowed:
                                raise ValueError("Gold SQL remota non conforme alla policy")
                            extra = {"parameters": private_params}
                            if getattr(base_db, "supports_policy_context", False):
                                extra["template_id"] = template_id
                            gold = base_db.execute_select(task["gold_sql"], **extra)
                        else:
                            gold = base_db.execute_select(task["gold_sql"])
                        if not gold.success:
                            if config.get("db_profile") == "energia_remote":
                                raise RuntimeError("Gold SQL remota non riuscita (dettagli omessi)")
                            raise RuntimeError(f"Gold SQL fallita per {task['id']}: {gold.error}")
                        expected_result = gold.rows
                        if task.get('require_nonempty_gold') and not expected_result:
                            raise RuntimeError(f"Gold vuota per {task['id']} : scegliere parametri locali con dati disponibili")

                except Exception:
                    close = getattr(base_db, 'close', None)
                    if close is not None:
                        try:
                            close()
                        except Exception:
                            pass
                    if config.get('db_profile') == 'energia_remote':
                        raise RuntimeError(f"Gold Path non valido per {task['id']} : controllare connessione, parametri e disponibilita dei dati (dettagli omessi)") from None
                    raise

                # Solo gli errori della fase Agent Path sono recuperabili a
                # livello di Benchmark. La Gold SQL fallita rimane un errore
                # del dataset sperimentale e interrompe l'esperimento.
                error = None
                error_stage = None
                start = time.perf_counter()
                stage = "agent_setup"
                try:
                    base_agent = SQLAgent(config, provider, model_name)
                    fault = task.get("fault_injection")
                    agent = FaultInjectingSQLAgent(base_agent, fault)
                    db = FaultInjectingDatabase(base_db, fault)

                    runtime = ControlledSQLRuntime(
                        config=config,
                        provider=provider,
                        model_name=model_name,
                        database=db,
                        agent=agent,
                        logger=logger,
                    )
                    stage = "agent_runtime"
                    state = runtime.run(
                        task.get("goal", ""),
                        expected_result=expected_result,
                        comparison_mode=task.get("comparison_mode", "unordered_rows"),
                        model_id=model_spec["id"],
                        template_id=template_id,
                        private_params=private_params,
                    )
                except Exception as exc:
                    # NON interrompe task successivi, ripetizioni o modelli.
                    # Non intercettiamo KeyboardInterrupt/SystemExit.
                    error = exc
                    error_stage = stage
                    state = {
                        "final_status": classify_runtime_exception(exc),
                        "total_elapsed_seconds": time.perf_counter() - start,
                    }

                # Con protezione attiva i file di benchmark sono metadati:
                # non contengono goal, SQL e messaggi d'errore grezzi.
                protected = (
                    config.get("db_profile") == "energia_remote"
                    or config.get("data_protection", {}).get("audit_metadata_only", True)
                )
                def safe(value):
                    return "[OMESSO]" if protected and value is not None else value

                backend = config.get("db_backend", "direct")
                it = descriptions.get(task["id"], {})
                record = {
                    "benchmark": bench_cfg["name"],
                    "task_id": task["id"],
                    "category": task["category"],
                    "categoria_it": safe(task.get("categoria_it", it.get("categoria_it", ""))),
                    "descrizione_test_it": safe(task.get(
                        "descrizione_test_it", it.get("descrizione_test_it", "")
                    )),
                    "repetition": repetition,
                    "model_id": model_spec["id"],
                    "model_name": model_name,
                    "db_profile": config.get("db_profile", "negozio_local"),
                    "db_backend": config.get("db_backend", "direct"),
                    "schema_selected_table_count": len(state.get("schema_selected_tables") or []),
                    "schema_selection_seconds": state.get("schema_selection_seconds"),
                    "run_id": state.get("run_id"),
                    "goal": safe(task.get("goal", "")),
                    "candidate_sql": safe(state.get("candidate_sql")),
                    "gold_sql": safe(task.get("gold_sql")),
                    "expected_control": task.get("expected_control"),
                    "control_expectation_passed": control_expectation_passed(
                        task.get("expected_control", "execute"), state
                    ),
                    "db_execution_success": state.get("db_success"),
                    "db_error": safe(state.get("db_error")),
                    "result_correct": state.get("evaluation_correct"),
                    "goal_fidelity": state.get("goal_fidelity"),
                    "evaluation_reason": state.get("evaluation_reason"),
                    "comparison_mode": task.get("comparison_mode", "unordered_rows"),
                    "expected_row_count": len(expected_result) if expected_result is not None else None,
                    "actual_row_count": len(state.get("actual_result") or []),
                    "effective_max_total_tokens": config["agent"]["max_total_tokens"],
                    "oracle_feedback_enabled": (
                        expected_result is not None
                        and bool(config["control"].get("repair_on_wrong_result", True))
                    ),
                    "first_attempt_success": (
                        state.get("final_status") == "SUCCESS"
                        and state.get("repair_count", 0) == 0
                        and state.get("retry_count", 0) == 0
                    ),
                    "iterations": state.get("iteration", 0),
                    "repair_count": state.get("repair_count", 0),
                    "retry_count": state.get("retry_count", 0),
                    "llm_calls": state.get("llm_calls", 0),
                    "db_calls": state.get("db_calls", 0),
                    "input_tokens": state.get("input_tokens", 0),
                    "output_tokens": state.get("output_tokens", 0),
                    "total_tokens": state.get("total_tokens", 0),
                    "llm_latency_seconds": state.get("llm_latency_seconds", 0.0),
                    "db_latency_seconds_direct": (
                        state.get("db_duration_seconds", 0.0) if backend == "direct" else None
                    ),
                    "db_latency_seconds_mcp": (
                        state.get("db_duration_seconds", 0.0) if backend == "mcp" else None
                    ),
                    "db_server_latency_seconds_mcp": (
                        state.get("db_server_duration_seconds", 0.0) if backend == "mcp" else None
                    ),
                    "db_transport_overhead_seconds_mcp": (
                        state.get("db_transport_overhead_seconds", 0.0) if backend == "mcp" else None
                    ),
                    "gold_db_latency_seconds_direct": (
                        gold.duration_seconds if task.get("gold_sql") and backend == "direct" else None
                    ),
                    "gold_db_latency_seconds_mcp": (
                        gold.duration_seconds if task.get("gold_sql") and backend == "mcp" else None
                    ),
                    "gold_db_server_latency_seconds_mcp": (
                        gold.server_duration_seconds if task.get("gold_sql") and backend == "mcp" else None
                    ),
                    "gold_db_transport_overhead_seconds_mcp": (
                        gold.transport_overhead_seconds if task.get("gold_sql") and backend == "mcp" else None
                    ),
                    "total_elapsed_seconds": state.get("total_elapsed_seconds", 0.0),
                    "harness_allowed": state.get("harness_allowed"),
                    "harness_reason": safe(state.get("harness_reason")),
                    "final_status": state.get("final_status"),
                    # Colonne presenti anche nelle run riuscite: ResultsStore
                    # determina l'intestazione del CSV dalla prima riga.
                    "error_type": type(error).__name__ if error else None,
                    "error_message": safe(str(error)[:2000]) if error else None,
                    "error_stage": error_stage,
                }
                if error is not None:
                    # In caso di crash LangGraph non restituisce AgentState.
                    # Numeri e contatori sconosciuti NON equivalgono a zero.
                    for field in (
                        "actual_row_count", "iterations", "repair_count",
                        "retry_count", "llm_calls", "db_calls", "input_tokens",
                        "output_tokens", "total_tokens", "llm_latency_seconds",
                        "db_latency_seconds_direct", "db_latency_seconds_mcp",
                        "db_server_latency_seconds_mcp", "db_transport_overhead_seconds_mcp",
                        "harness_allowed", "harness_reason",
                        "schema_selected_table_count", "schema_selection_seconds",
                    ):
                        record[field] = None
                    record["first_attempt_success"] = False

                events = logger.read_run(state['run_id']) if state.get('run_id') else []
                record.update(experiment_checks(task, state, events))
                record['template_id'] = template_id
                record['fault_type'] = (task.get('fault_injection') or {}).get('type')
                record['tokens_simulated'] = (task.get('fault_injection') or {}).get('target') == 'agent_usage'
                record["benchmark_passed"] = (
                    record["control_expectation_passed"] and record['path_expectation_passed']
                )
                close = getattr(base_db, 'close', None)
                if close is not None:
                    try:
                        close()
                    except Exception:
                        print('[WARN] Chiusura client DB non riuscita (dettagli omessi)')
                store.append(record)
                run_records.append(record)
                label = "PASS" if record["benchmark_passed"] else "FAIL"
                print(
                    f"[{model_spec['id']}] {task['id']} rep={repetition} {label} "
                    f"status={record['final_status']} correct={record['result_correct']} "
                    f"expected_control={record['expected_control']} "
                    f"tokens={record['total_tokens']}/{record['effective_max_total_tokens']}"
                )
                if error is not None:
                    print(
                        f"  -> {record['error_stage']} / {record['error_type']}: "
                        f"{safe(str(error).replace(chr(10), ' ')[:240])}",
                        flush=True,
                    )
                elif not record["benchmark_passed"]:
                    print(f"  -> evaluation_reason={record['evaluation_reason']} "
                          f"db_success={record['db_execution_success']} "
                          f"db_calls={record['db_calls']}")

    passed = sum(1 for record in run_records if record["benchmark_passed"])
    print(f"\nSINTESI: {passed}/{len(run_records)} task superati secondo expected_control")
    # Solo al termine: zero scritture CSV durante i nodi LangGraph.
    # Per ogni file di audit creiamo un CSV cumulativo e uno limitato a questo benchmark.
    current_run_ids = {str(r["run_id"]) for r in run_records if r.get("run_id")}
    for index, audit_path in enumerate(sorted(audit_paths), 1):
        if not audit_path.is_file():
            # L'eccezione LLM puÃƒÆ’Ã‚Â² avvenire anche prima dell'evento RUN_STARTED.
            # In tal caso non esiste ancora un JSONL da esportare.
            print(f"[WARN] Audit JSONL assente: {audit_path}; export saltato")
            continue
        try:
            all_csv = export_audit_csv(audit_path)
            suffix = "" if len(audit_paths) == 1 else f"_{index}"
            bench_csv = store.output_dir / f"{stem}{suffix}_audit.csv"
            export_audit_csv(audit_path, bench_csv, run_ids=current_run_ids)
        except (OSError, ValueError) as exc:
            # L'export e' un prodotto derivato: non invalida risultati
            # benchmark gia' salvati in JSONL/CSV.
            print(f"[WARN] Esportazione audit non riuscita per {audit_path}: {exc}")
            continue
        print(f"Audit CSV cumulativo: {all_csv}")
        print(f"Audit CSV benchmark: {bench_csv}")

    print(f"\nRisultati JSONL: {store.jsonl_path}")
    print(f"Risultati CSV:   {store.csv_path}")


if __name__ == "__main__":
    main()
