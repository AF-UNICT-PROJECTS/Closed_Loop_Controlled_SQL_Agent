"""Carica vincoli comuni e profilo DB; le credenziali restano nell'ambiente."""

from __future__ import annotations

import os
from copy import deepcopy
from pathlib import Path
import yaml


def load_yaml(path):
    with Path(path).open(encoding="utf-8") as stream:
        data = yaml.safe_load(stream) or {}
    if not isinstance(data, dict):
        raise ValueError(f"YAML non valido : {path}")
    return data


def deep_merge(base, override=None):
    result = deepcopy(base)
    for key, value in (override or {}).items():
        result[key] = (
            deep_merge(result[key], value)
            if isinstance(value, dict) and isinstance(result.get(key), dict)
            else deepcopy(value)
        )
    return result


def load_constraints(path="config/constraints.yaml", *, profile=None, backend=None):
    base = load_yaml(path)
    profiles = load_yaml(os.getenv("DB_PROFILES_FILE", "config/db_profiles.yaml"))["profiles"]
    name = profile or os.getenv("DB_PROFILE", "negozio_local")
    transport = backend or os.getenv("DB_BACKEND", "direct")
    if name not in profiles or transport not in {"direct", "mcp"}:
        raise ValueError("Profilo DB o backend non valido")
    selected = profiles[name]
    catalog = load_yaml(selected["catalog"])
    catalog["tables"] = {k: v for k, v in catalog["tables"].items() if v.get("query_enabled", True)}
    if (
        not catalog.get("database")
        or not catalog["tables"]
        or any(not v.get("columns") for v in catalog["tables"].values())
    ):
        raise ValueError("Catalogo DB vuoto o incompleto")
    return deep_merge(
        base,
        {
            "db_profile": name,
            "db_backend": transport,
            "catalog": catalog,
            "connection": {"env_prefix": selected["env_prefix"], "secure": selected.get("secure", False)},
            "templates": load_yaml(selected["templates"]) if selected.get("templates") else {"templates": {}},
            "schema_selection": selected.get("schema_selection", {}),
            "database": {
                "allowed_databases": [catalog["database"]],
                "allowed_tables": list(catalog["tables"]),
            },
        },
    )
