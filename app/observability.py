"""Traccia causale per run; metriche recuperabili anche dopo un errore."""

from __future__ import annotations

import uuid
from app.csv_schema import COMMON, QOS
from app.export import utc_now


class RunLog:
    def __init__(self, output, **identity):
        self.output = output
        self.identity = {name: identity.get(name) for name in COMMON}
        self.identity.update(
            run_id=identity.get("run_id") or str(uuid.uuid4()), campaign_id=output.directory.name
        )
        self.sequence = 0
        self.last_event = None
        self.node = "runtime"
        self.phase = "setup"
        self.started_at = utc_now()
        self.snapshot = {}
        self.summary = {"harness_decision_count": 0, "harness_block_count": 0, "evaluation_count": 0}
        self.finished = False

    @property
    def run_id(self):
        return self.identity["run_id"]

    def emit(self, event_type, *, parent_event_id=None, **data):
        self.sequence += 1
        event_id = f"{self.run_id}:{self.sequence}"
        row = {
            **self.identity,
            "timestamp": utc_now(),
            "event_id": event_id,
            "event_seq": self.sequence,
            "parent_event_id": parent_event_id or self.last_event,
            "phase": self.phase,
            "node": self.node,
            "event_type": event_type,
            **data,
        }
        self.output.append("audit", row)
        self.last_event = event_id
        # Solo il controller contribuisce ai conteggi confrontati fra Direct e MCP.
        if event_type == "HARNESS_DECISION":
            if self.summary["harness_decision_count"] == 0:
                self.summary.update(
                    first_harness_allowed=data.get("allowed"), first_harness_category=data.get("category")
                )
            self.summary["harness_decision_count"] += 1
            self.summary["harness_block_count"] += int(data.get("allowed") is False)
        elif event_type == "EVALUATION":
            if self.summary["evaluation_count"] == 0:
                self.summary["first_evaluation_correct"] = data["details_json"]["correct"]
            self.summary["evaluation_count"] += 1
        return event_id

    def finish(self, state, gold_metrics=None):
        if self.finished:
            raise RuntimeError("Run già finalizzata")
        self.node = "finalize"
        self.emit(
            "RUN_FINISHED",
            status=state["final_status"],
            message=state.get("error_message"),
            details_json={
                "iterations": state.get("iteration"),
                "total_elapsed_seconds": state.get("total_elapsed_seconds"),
            },
        )
        backend = self.identity["db_backend"]
        record = {name: state.get(name) for name in QOS}
        record.update(
            started_at=self.started_at,
            finished_at=utc_now(),
            iterations=state.get("iteration"),
            harness_decision_count=self.summary["harness_decision_count"],
            harness_block_count=self.summary["harness_block_count"],
            actual_row_count=len(state["actual_result"]) if "actual_result" in state else None,
        )
        if state.get("workflow_started"):
            record["db_latency_seconds_" + backend] = state.get("db_duration_seconds", 0.0)
            if backend == "mcp":
                record["db_server_latency_seconds_mcp"] = state.get("db_server_duration_seconds")
                record["db_transport_overhead_seconds_mcp"] = state.get("db_transport_overhead_seconds")
        record.update(gold_metrics or {})
        self.output.append("qos", {**self.identity, **record})
        self.finished = True
        return record
