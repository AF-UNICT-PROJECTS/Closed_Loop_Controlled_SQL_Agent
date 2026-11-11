# 30102026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : 
# file interamente rivisto per gestire profilo db ecc.
from __future__ import annotations

import os
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml


def load_yaml(path: str | Path) -> dict[str, Any]:
    """Carica un YAML, esigendo un dizionario key-value come radice.Es.:
    modello : "gpt-4"
    temperatura : 0.0
    """
    with Path(path).open("r", encoding="utf-8") as file:
        data = yaml.safe_load(file) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Il file YAML deve contenere una mappa: {path}")
    return data


def deep_merge(base: dict[str, Any], override: dict[str, Any] | None) -> dict[str, Any]:
    """Merge ricorsivo usato anche dagli override del benchmark."""
    result = deepcopy(base)
    if not override:
        return result
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def load_constraints(path: str | Path = "config/constraints.yaml") -> dict[str, Any]:
    """Carica vincoli e profilo database; non legge credenziali nel catalogo.

    Le policy di autorizzazione derivano SEMPRE dal catalogo approvato, mai
    dalle variabili d'ambiente o da un override del benchmark.
    """
    base = load_yaml(path)

    profiles_path = Path(os.environ.get("DB_PROFILES_FILE", "config/db_profiles.yaml"))
    profiles = load_yaml(profiles_path).get("profiles", {})
    profile_name = os.environ.get("DB_PROFILE", "negozio_local").strip()

    if profile_name not in profiles:
        raise ValueError(f"DB_PROFILE non riconosciuto: {profile_name}")
    profile = profiles[profile_name]
    catalog = load_yaml(profile["catalog"])
    if profile_name == "energia_remote":
        # Il catalogo contiene tutte le tabelle note, ma l'agente puo'
        # interrogare solo quelle abilitate esplicitamente.
        source_tables = catalog.get("tables", {})
        if not isinstance(source_tables, dict) or any(
            not isinstance(item, dict) or type(item.get("query_enabled")) is not bool
            for item in source_tables.values()
        ):
            raise ValueError("Il catalogo remoto richiede query_enabled esplicito per ogni tabella")
        catalog = deepcopy(catalog)
        catalog["tables"] = {
            name: item for name, item in source_tables.items()
            if item["query_enabled"] is True
        }
    privacy_templates = load_yaml(profile["privacy_templates"]) if profile_name == "energia_remote" else {"templates": {}}
    db_name = catalog.get("database")
    tables = catalog.get("tables", {})

    if not isinstance(tables, dict) or not isinstance(db_name, str):
        raise ValueError("Catalogo non valido: database e tables sono obbligatori")

    if not db_name or db_name == "DA_CONFIGURARE" or not tables:
        raise ValueError(f"Catalogo del profilo '{profile_name}' non configurato: accesso negato")

    for table, info in tables.items():
        if not isinstance(info, dict) or not isinstance(info.get("columns"), dict) or not info["columns"]:
            raise ValueError(f"Nessuna colonna approvata per {table}")

    # la funzione deep_merge fonde le impostazioni di base con i dati appena estratti e validati.
    base = deep_merge(base, {
        "db_profile": profile_name,
        "db_backend": os.environ.get("DB_BACKEND", "direct").strip().lower(),
        "connection": {
            "env_prefix": profile["env_prefix"],
            "secure": bool(profile.get("secure", False)),
        },
        "catalog": catalog,
        "privacy_templates": privacy_templates,
        "schema_selection": profile.get("schema_selection", {}),
        "database": {
            "allowed_databases": [db_name],
            "allowed_tables": list(tables),
            "allowed_columns": {name: list(info["columns"]) for name, info in tables.items()},
        },
    })

    return base
