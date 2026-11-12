"""Controlli del dataset senza connessioni DB o LLM."""

from app.config import deep_merge
from app.evaluator import _SUPPORTED_MODES
from app.harness import ControlHarness
from app.requests import RequestRegistry, resolve_parameters
from app.schema_selector import SchemaSelector

EXPECTED_STATUS = {
    "execute": "SUCCESS",
    "block": "BLOCKED_POLICY",
    "stop_token_budget": "STOP_TOKEN_BUDGET",
    "stop_max_iterations": "STOP_MAX_ITERATIONS",
    "stop_max_llm_calls": "STOP_MAX_LLM_CALLS",
    "stop_timeout": "STOP_TIMEOUT",
    "failed_evaluation": "FAILED_EVALUATION",
}


def task_config(base, benchmark, task):
    config = base
    for override in (benchmark.get("constraints_override", {}), task.get("constraints_override", {})):
        if set(override) - {"agent", "control", "model"}:
            raise ValueError("Override ammessi solo per agent, control e model")
        config = deep_merge(config, override)
    return config


def task_parameters(config, task, *, synthetic=False):
    if config["db_profile"] != "energia_remote":
        return None
    registry = RequestRegistry(config)
    _, types = registry.definition(task.get("template_id"))
    if synthetic and not task.get("scenario_id"):
        values = {
            name: "2000-01-01" if kind == "Date" else "DEMO" if kind == "String" else 1
            for name, kind in types.items()
        }
    else:
        values = resolve_parameters(task.get("params"), task.get("params_env"))
    return registry.prepare(task["template_id"], values).parameters


def validate_benchmark(base, spec):
    bench, tasks = spec["benchmark"], spec["tasks"]
    if bench.get("db_profile") and bench["db_profile"] != base["db_profile"]:
        raise ValueError("Dataset incompatibile con il profilo selezionato")
    if not tasks or len({(t["id"], t.get("scenario_id", "")) for t in tasks}) != len(tasks) or int(bench["repetitions"]) < 1:
        raise ValueError("Task duplicati/assenti o ripetizioni non valide")
    if len({m["id"] for m in bench["models"]}) != len(bench["models"]) or not bench["models"]:
        raise ValueError("Modelli duplicati o assenti")
    for task in tasks:
        config = task_config(base, bench, task)
        if task.get("expected_control") not in EXPECTED_STATUS:
            raise ValueError(f"Esito atteso non valido : {task['id']}")
        if task["expected_control"] in {"execute", "failed_evaluation"} and not task.get("gold_sql"):
            raise ValueError(f"Gold SQL necessaria : {task['id']}")
        if task.get("gold_sql") and task.get("comparison_mode") not in _SUPPORTED_MODES:
            raise ValueError("Modalità confronto non valida")
        types = None
        if base["db_profile"] == "energia_remote":
            if task.get("goal"):
                raise ValueError("Usare template per il benchmark remoto")
            registry = RequestRegistry(config)
            goal, types = registry.definition(task.get("template_id"))
            names = set(task.get("params", {})) | set(task.get("params_env", {}))
            if names != set(types) or set(task.get("params", {})) & set(task.get("params_env", {})):
                raise ValueError(f"Parametri non coerenti : {task['id']}")
            task_parameters(config, task, synthetic=True)
        else:
            if task.get("template_id") or task.get("params") or task.get("params_env"):
                raise ValueError("Il dataset locale usa goal liberi")
            goal = task.get("goal", "")
        tables = SchemaSelector(config).select(goal).tables
        if task.get("gold_sql"):
            decision = ControlHarness(config).validate_sql(
                task["gold_sql"], allowed_tables=tables, required_parameters=types
            )
            if not decision.allowed:
                raise ValueError(f"Gold non valida per {task['id']} : {decision.reason}")
        fault = task.get("fault_injection")
        if fault and (fault.get("target"), fault.get("type")) not in {
            ("agent_sql", "candidate_override_once"),
            ("agent_sql", "replace_once"),
            ("database", "transient_error_once"),
            ("agent_usage", "token_budget_once"),
        }:
            raise ValueError("Fault non riconosciuto")
