# 31102026-01112026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : 

# Modifica AuditLogger: per default lâ€™audit salva solo metadati da unâ€™allowlist e omette contenuti arbitrari. 
# Facoltativamente crea fingerprint HMAC usando una chiave da ambiente.

# I precedenti log possono contenere valori in chiaro: non vengono ripuliti retroattivamente, ma vanno eliminati manualmente se si vuole evitare di lasciare dati sensibili in chiaro.

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import re
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any


class AuditLogger:
    """Audit JSONL protetto con allowlist: valori sconosciuti sono omessi.

    L'eventuale fingerprint HMAC usa AUDIT_HMAC_KEY esterna ai file versionati.
    Non usare SHA256 puro (senza un segreto) sui dati sensibili: sarebbe vulnerabile a dizionario.
    """

    _SAFE_KEYS = frozenset({
        "db_profile", "db_backend", "phase", "status", "iteration", "iterations",
        "max_iterations", "tokens_used", "max_total_tokens", "allowed", "category",
        "repairable", "rows", "duration_seconds", "retryable", "repair_count",
        "retry_count", "correct", "goal_fidelity", "comparison_mode", "comparison_reason",
        "expected_count", "actual_count", "repairs", "retries", "total_tokens",
        "total_elapsed_seconds", "input_tokens", "output_tokens", "latency_seconds",
        "table_count", "max_llm_calls", "llm_calls", "db_calls",
        "db_latency_seconds_direct", "db_latency_seconds_mcp",
        "db_server_latency_seconds_mcp", "db_transport_overhead_seconds_mcp",
    })

    _SAFE_TEXT = re.compile(r"[A-Za-z0-9_.-]{1,100}\Z")

    def __init__(self, path: str, metadata_only: bool = True):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = Lock()
        self.metadata_only = metadata_only
        self._key = os.environ.get("AUDIT_HMAC_KEY", "").encode("utf-8")

    def disable_fingerprints(self) -> None:
        """In un profilo strettamente privato non salvare neppure hash di valori."""
        self._key = b""

    def _scrub(self, value: Any) -> Any:
        if isinstance(value, dict):
            out: dict[str, Any] = {}
            for key, item in value.items():
                if (
                    key in self._SAFE_KEYS
                    and (
                        item is None
                        or type(item) in (int, float, bool)
                        or (
                            isinstance(item, str)
                            and self._SAFE_TEXT.fullmatch(item) is not None
                        )
                    )
                ):
                    out[key] = item
                else:
                    out[key] = "[OMESSO]"
                    if self._key and item is not None:
                        raw = str(item).encode("utf-8", errors="replace")
                        out[key + "_hmac"] = hmac.new(self._key, raw, hashlib.sha256).hexdigest()
            return out
        return "[OMESSO]"

    def emit(self, run_id: str, event_type: str, data: dict[str, Any] | None = None) -> None:
        payload = self._scrub(data or {}) if self.metadata_only else (data or {})
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "run_id": run_id,
            "event_type": event_type,
            "data": payload,
        }
        line = json.dumps(event, ensure_ascii=False, default=str)
        start = time.perf_counter()
        with self._lock, self.path.open("a", encoding="utf-8") as file:
            file.write(line + "\n")
        duration = time.perf_counter() - start
        if duration > 0.5:
            print(f"[AUDIT_SLOW] event={event_type} run_id={run_id} duration={duration:.3f}s", flush=True)

    def read_run(self, run_id: str) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        events: list[dict[str, Any]] = []
        with self.path.open("r", encoding="utf-8") as file:
            for line in file:
                if not line.strip():
                    continue
                event = json.loads(line)
                if event.get("run_id") == run_id:
                    events.append(event)
        return events
