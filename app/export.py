"""Un solo writer CSV condiviso da audit, QoS e benchmark."""

from __future__ import annotations

import csv
import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

from app.csv_schema import FIELDS
from app.secrets import SecretRedactor

_WRITE_LOCK = threading.Lock()
VERSION = "simplified-1"


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def collection_dir(base, campaign_id=None):
    campaign_id = campaign_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", campaign_id):
        raise ValueError("campaign_id deve contenere solo lettere, numeri, trattini o underscore")
    return Path(base) / campaign_id


def csv_value(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, default=str)
    return value


class CSVOutput:
    """Una cartella di raccolta; append con intestazioni fisse e lock nel processo."""

    def __init__(self, directory, redactor=None):
        self.directory = Path(directory)
        self.redactor = redactor or SecretRedactor()

    def append(self, kind, record):
        fields = FIELDS[kind]
        unknown = set(record) - set(fields)
        if unknown:
            raise ValueError(f"Colonne {kind} non previste : {sorted(unknown)}")
        row = self.redactor.clean(record)
        with _WRITE_LOCK:
            self.directory.mkdir(parents=True, exist_ok=True)
            path = self.directory / f"{kind}.csv"
            exists = path.exists() and path.stat().st_size > 0
            if exists:
                with path.open(encoding="utf-8-sig", newline="") as stream:
                    if next(csv.reader(stream, delimiter=";")) != list(fields):
                        raise ValueError(f"Formato precedente in {path.name} : scegliere una nuova campagna")
            with path.open("a", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields, delimiter=";", lineterminator="\n")
                if not exists:
                    writer.writeheader()
                writer.writerow({name: csv_value(row.get(name)) for name in fields})

    def read_run(self, run_id):
        path = self.directory / "audit.csv"
        if not path.exists():
            return []
        with _WRITE_LOCK, path.open(encoding="utf-8-sig", newline="") as stream:
            return [row for row in csv.DictReader(stream, delimiter=";") if row["run_id"] == run_id]
