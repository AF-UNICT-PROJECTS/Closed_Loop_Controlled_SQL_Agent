# 01112026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : 

# Nuovo componente per le richieste private
# Introduce PrivateRequestRegistry, che verifica la conformità dei template e dei parametri, e PrivateParameterVault, che custodisce temporaneamente i valori riservati.
# Consente di separare completamente le informazioni destinate all'LLM da quelle utilizzate esclusivamente per interrogare ClickHouse.
#

"""Richieste approvate e parametri privati per il profilo energia_remote.

Nessun valore riservato viene aggiunto al goal o allo stato LangGraph.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from threading import Lock
from typing import Any, Mapping


class PrivateRequestRejected(ValueError):
    """Richiesta non conforme alla policy, senza riportare valori privati."""


_PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]*):([A-Za-z0-9]+)\}")
_SUPPORTED_TYPES = frozenset({"String", "UInt32", "UInt64", "Int32", "Int64", "Float64", "Date"})


@dataclass(frozen=True)
class ApprovedRequest:
    safe_goal: str
    parameter_types: dict[str, str]
    private_parameters: dict[str, Any]
    template_id: str


class PrivateRequestRegistry:
    """Le frasi inviate al modello vengono SOLO dal catalogo amministrato.

L'utente sceglie un template_id e passa i valori in un canale distinto.
Il testo libero non e' accettato nel profilo remoto rigoroso.
"""

    def __init__(self, config: dict):
        self.templates = config.get("privacy_templates", {}).get("templates", {})
        if not isinstance(self.templates, dict):
            raise ValueError("Catalogo delle richieste private non valido")

    def approved_goal(self, template_id: str) -> str:
        item = self.templates.get(template_id)
        if not isinstance(item, dict) or not isinstance(item.get("safe_goal"), str):
            raise PrivateRequestRejected("Template di richiesta non autorizzato")
        return item["safe_goal"]

    def prepare(self, template_id: str, parameters: Mapping[str, Any] | None) -> ApprovedRequest:
        item = self.templates.get(template_id)
        if not isinstance(item, dict):
            raise PrivateRequestRejected("Template di richiesta non autorizzato")
        safe_goal = item.get("safe_goal")
        types = item.get("parameters")
        if not isinstance(safe_goal, str) or not safe_goal.strip() or not isinstance(types, dict):
            raise PrivateRequestRejected("Template incompleto")
        if not all(re.fullmatch(r"[a-z][a-z0-9_]*", str(k)) and v in _SUPPORTED_TYPES
                   for k, v in types.items()):
            raise PrivateRequestRejected("Definizioni dei parametri non autorizzate")
        expected = {name: (name, type_name) for name, type_name in types.items()}
        found = set(_PLACEHOLDER.findall(safe_goal))
        if found != set(expected.values()) or safe_goal.count("{") != len(found) or safe_goal.count("}") != len(found):
            raise PrivateRequestRejected("Segnaposto del template non coerenti")
        if (parameters is None and types) or (
            parameters is not None and (not isinstance(parameters, Mapping) or set(parameters) != set(types))
        ):
            raise PrivateRequestRejected("Parametri obbligatori mancanti o inattesi")
        parameters = parameters or {}
        clean: dict[str, Any] = {}
        for name, type_name in types.items():
            value = parameters[name]
            if type_name in {"UInt32", "UInt64", "Int32", "Int64"}:
                if isinstance(value, bool) or not isinstance(value, int):
                    raise PrivateRequestRejected("Tipo parametro non valido")
                bits = 32 if "32" in type_name else 64
                low = 0 if type_name.startswith("U") else -(2 ** (bits - 1))
                high = 2 ** bits - 1 if type_name.startswith("U") else 2 ** (bits - 1) - 1
                if not low <= value <= high:
                    raise PrivateRequestRejected("Valore parametro fuori intervallo")
            elif type_name == "Float64":
                import math
                if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
                    raise PrivateRequestRejected("Tipo parametro non valido")
            elif type_name == "Date":
                import datetime
                if not isinstance(value, str):
                    raise PrivateRequestRejected("Tipo parametro non valido")
                try:
                    datetime.date.fromisoformat(value)
                except ValueError as exc:
                    raise PrivateRequestRejected("Formato data non valido") from None
            else:
                if not isinstance(value, str) or not value or len(value) > 512:
                    raise PrivateRequestRejected("Tipo o dimensione parametro non valido")
            clean[name] = value
        return ApprovedRequest(safe_goal, dict(types), clean, template_id)


class PrivateParameterVault:
    """Deposito temporaneo solo nel runtime, fuori da AgentState e audit."""

    def __init__(self):
        self._values: dict[str, dict[str, Any]] = {}
        self._lock = Lock()

    def put(self, run_id: str, parameters: Mapping[str, Any]) -> None:
        with self._lock:
            if run_id in self._values:
                raise PrivateRequestRejected("Identificativo esecuzione duplicato")
            self._values[run_id] = dict(parameters)

    def get(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            if run_id not in self._values:
                raise PrivateRequestRejected("Parametri privati non disponibili")
            return dict(self._values[run_id])

    def clear(self, run_id: str) -> None:
        with self._lock:
            self._values.pop(run_id, None)
