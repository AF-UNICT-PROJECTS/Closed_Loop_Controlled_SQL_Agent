"""Template e parametri tipizzati, condivisi fra CLI, API e benchmark."""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass
from datetime import date

PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]*):([A-Za-z0-9]+)\}")
TYPES = {"String", "Date", "Int32", "Int64", "UInt32", "UInt64", "Float64"}


def convert(value, kind):
    if kind == "String":
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Parametro String vuoto o non testuale")
        return value
    if kind == "Date":
        return date.fromisoformat(str(value)).isoformat()
    if isinstance(value, bool):
        raise ValueError("Booleano non ammesso come parametro numerico")
    if kind == "Float64":
        result = float(value)
        if not math.isfinite(result):
            raise ValueError("Parametro numerico non finito")
        return result
    if kind not in TYPES:
        raise ValueError(f"Tipo parametro non supportato : {kind}")
    if not isinstance(value, (int, str)):
        raise ValueError("Parametro intero richiesto")
    result = int(value)
    bits = int(kind[-2:])
    low = 0 if kind.startswith("U") else -(2 ** (bits - 1))
    high = 2**bits - 1 if kind.startswith("U") else 2 ** (bits - 1) - 1
    if not low <= result <= high:
        raise ValueError("Parametro intero fuori intervallo")
    return result


@dataclass(frozen=True)
class PreparedRequest:
    goal: str
    schema_goal: str
    parameters: dict
    parameter_types: dict
    template_id: str | None = None


class RequestRegistry:
    def __init__(self, config):
        self.templates = config.get("templates", {}).get("templates", {})

    def definition(self, template_id):
        if template_id not in self.templates:
            raise ValueError(f"Template non riconosciuto : {template_id}")
        item = self.templates[template_id]
        goal, types = item["goal"], item["parameters"]
        if any(
            not re.fullmatch("[a-z][a-z0-9_]*", name) or kind not in TYPES for name, kind in types.items()
        ):
            raise ValueError("Definizione dei parametri non valida")
        if set(PLACEHOLDER.findall(goal)) != set(types.items()):
            raise ValueError("Segnaposto del template incoerenti")
        return goal, types

    def prepare(self, template_id, parameters=None):
        goal, types = self.definition(template_id)
        parameters = parameters or {}
        if set(parameters) != set(types):
            raise ValueError(f'Parametri richiesti : {", ".join(types) or "nessuno"}')
        values = {name: convert(parameters[name], kind) for name, kind in types.items()}
        complete = PLACEHOLDER.sub(lambda m: json.dumps(values[m[1]], ensure_ascii=False), goal)
        return PreparedRequest(complete, goal, values, dict(types), template_id)


def resolve_parameters(values=None, env_sources=None):
    result = dict(values or {})
    for name, env_name in (env_sources or {}).items():
        if name in result:
            raise ValueError(f"Parametro specificato due volte : {name}")
        if env_name not in os.environ or not os.environ[env_name].strip():
            raise ValueError(f"Variabile parametro mancante : {env_name}")
        result[name] = os.environ[env_name]
    return result
