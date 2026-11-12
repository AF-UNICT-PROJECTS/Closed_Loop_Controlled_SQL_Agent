"""Espande soltanto i task che richiedono gli scenari, senza modificare il workflow."""

from copy import deepcopy
import re
from app.requests import RequestRegistry, convert


def expand_scenarios(base, spec):
    """Restituisce task indipendenti; i parametri dello scenario sostituiscono quelli del task."""
    scenarios = spec["benchmark"].get("scenarios", [])
    if not isinstance(scenarios, list):
        raise ValueError("scenarios deve essere una lista")
    seen = set()
    for scenario in scenarios:
        if not isinstance(scenario, dict):
            raise ValueError("Ogni scenario deve essere una mappa")
        name = scenario.get("id")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", name) or name in seen:
            raise ValueError("Identificativo scenario non valido o duplicato")
        seen.add(name)
        if not isinstance(scenario.get("params"), dict) or not scenario["params"]:
            raise ValueError(f"Parametri scenario assenti : {name}")
        values = scenario["params"]
        for field in ("dal", "al", "giorno"):
            if field in values:
                convert(values[field], "Date")
        if "dal" in values and "al" in values:
            if convert(values["dal"], "Date") > convert(values["al"], "Date"):
                raise ValueError(f"Intervallo invertito : {name}")
    expanded = []
    for task in spec["tasks"]:
        enabled = task.get("use_scenarios", False)
        if not isinstance(enabled, bool):
            raise ValueError(f"use_scenarios deve essere booleano : {task['id']}")
        if not enabled:
            item = deepcopy(task)
            item["scenario_id"] = ""
            expanded.append(item)
            continue
        if base["db_profile"] != "energia_remote" or not scenarios:
            raise ValueError("Gli scenari richiedono il profilo remoto e una lista non vuota")
        registry = RequestRegistry(base)
        _, types = registry.definition(task.get("template_id"))
        if not types:
            raise ValueError(f"Task senza parametri : {task['id']}")
        for scenario in scenarios:
            missing = set(types) - set(scenario["params"])
            if missing:
                raise ValueError(f"Scenario {scenario['id']}, task {task['id']} : parametri mancanti {sorted(missing)}")
            values = {key: scenario["params"][key] for key in types}
            item = deepcopy(task)
            item.update(scenario_id=scenario["id"], params_env={},
                        params=registry.prepare(task["template_id"], values).parameters)
            expanded.append(item)
    return expanded
