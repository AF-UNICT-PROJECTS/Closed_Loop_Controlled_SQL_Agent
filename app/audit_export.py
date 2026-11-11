# 03112026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : Adapter MCP, cioè il Client MCP

"""Esportazione JSONL -> CSV per analisi Excel, senza I/O aggiuntivo durante le run.

L'audit JSONL resta la fonte canonica e non viene modificato.
"""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from typing import Iterable, Iterator, Any

# Prime colonne stabili e facili da filtrare in Excel.
IDENTITY_COLUMNS = ("timestamp", "run_id", "event_type")
DATA_COLUMNS = (
    "goal", "model", "phase", "status", "iteration", "iterations", "max_iterations",
    "sql", "input_tokens", "output_tokens", "latency_seconds",
    "tokens_used", "max_total_tokens", "allowed", "category", "repairable", "reason",
    "rows", "duration_seconds", "error", "retryable", "summary",
    "db_latency_seconds_direct", "db_latency_seconds_mcp",
    "db_server_latency_seconds_mcp", "db_transport_overhead_seconds_mcp",
    "feedback", "repair_count", "retry_count", "correct", "goal_fidelity",
    "comparison_mode", "comparison_reason", "expected_count", "actual_count",
    "expected_columns", "actual_columns", "repairs", "retries", "total_tokens",
    "total_elapsed_seconds",
)
TAIL_COLUMNS = ("data_json",)
RESERVED = set(IDENTITY_COLUMNS) | set(TAIL_COLUMNS)


def _read_events(path: Path, run_ids: set[str] | None) -> Iterator[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as source:
        for number, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Audit JSONL non valido, riga {number} di {path}") from exc
            if not isinstance(event, dict):
                raise ValueError(f"Evento audit non valido, riga {number} di {path}")
            if run_ids is not None and event.get("run_id") not in run_ids:
                continue
            yield event


def _csv_value(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, default=str)
    return value


def export_audit_csv(
    jsonl_path: str | Path,
    csv_path: str | Path | None = None,
    *,
    run_ids: Iterable[str] | None = None,
) -> Path:
    """Esporta gli eventi in CSV UTF-8 con BOM e separatore ';' per Excel italiano.

    - Il JSONL non viene modificato.
    - Le colonne note sono sempre presenti e le chiavi future di data sono aggiunte.
    - data_json conserva sempre il payload JSON integrale.
    - run_ids limita facoltativamente l'export alle sole run richieste.
    - Il CSV viene sostituito atomicamente solo dopo aver completato l'export.
    """
    source_path = Path(jsonl_path)
    if not source_path.is_file():
        raise FileNotFoundError(f"Audit JSONL non trovato: {source_path}")
    destination = Path(csv_path) if csv_path is not None else source_path.with_suffix(".csv")
    destination.parent.mkdir(parents=True, exist_ok=True)
    selected = set(run_ids) if run_ids is not None else None

    # Prima passata: individua eventuali nuove chiavi di data aggiunte in futuro.
    extras: set[str] = set()
    for event in _read_events(source_path, selected):
        payload = event.get("data") or {}
        if isinstance(payload, dict):
            extras.update(str(key) for key in payload if key not in DATA_COLUMNS)
        else:
            extras.add("payload")
    additional_names = [f"data_{k}" if k in RESERVED else k for k in sorted(extras)]
    fields = list(IDENTITY_COLUMNS) + list(DATA_COLUMNS) + additional_names + list(TAIL_COLUMNS)

    temp_path = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
    try:
        with temp_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, delimiter=";", lineterminator="\n")
            writer.writeheader()
            for event in _read_events(source_path, selected):
                payload = event.get("data") or {}
                if not isinstance(payload, dict):
                    payload = {"payload": payload}
                row = {key: _csv_value(event.get(key)) for key in IDENTITY_COLUMNS}
                for key, value in payload.items():
                    safe_key = f"data_{key}" if key in RESERVED else key
                    row[safe_key] = _csv_value(value)
                row["data_json"] = json.dumps(payload, ensure_ascii=False, default=str)
                writer.writerow(row)
        os.replace(temp_path, destination)
    finally:
        if temp_path.exists():
            temp_path.unlink()
    return destination


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Converte un audit JSONL in CSV per Excel")
    parser.add_argument("--input", default="logs/audit.jsonl")
    parser.add_argument("--output", default=None)
    parser.add_argument("--run-id", action="append", default=None,
                        help="Filtra una run, ripetibile per piÃ¹ run")
    args = parser.parse_args()
    print(export_audit_csv(args.input, args.output, run_ids=args.run_id))
