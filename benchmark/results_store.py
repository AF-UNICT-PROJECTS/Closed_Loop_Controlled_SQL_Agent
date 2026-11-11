from __future__ import annotations

import csv
import json
import re

from pathlib import Path
from typing import Any


class ResultsStore:

    # Campi autorizzati nei risultati del benchmark remoto.
    # Non includono goal, SQL, righe del DB o messaggi di errore.
    _SAFE_FIELDS = frozenset("""
        benchmark task_id category repetition model_id model_name
        template_id fault_type tokens_simulated path_expectation_passed
        first_harness_allowed expected_first_harness_allowed first_harness_category
        first_evaluation_correct expected_first_evaluation_correct
        harness_decision_count harness_block_count evaluation_count
        db_profile db_backend
        schema_selected_table_count schema_selection_seconds
        run_id expected_control control_expectation_passed
        db_execution_success result_correct goal_fidelity
        evaluation_reason comparison_mode
        expected_row_count actual_row_count
        effective_max_total_tokens oracle_feedback_enabled
        first_attempt_success iterations repair_count retry_count
        llm_calls db_calls input_tokens output_tokens total_tokens
        llm_latency_seconds
        db_latency_seconds_direct db_latency_seconds_mcp
        db_server_latency_seconds_mcp
        db_transport_overhead_seconds_mcp
        gold_db_latency_seconds_direct gold_db_latency_seconds_mcp
        gold_db_server_latency_seconds_mcp
        gold_db_transport_overhead_seconds_mcp
        total_elapsed_seconds harness_allowed final_status
        error_type error_stage benchmark_passed
    """.split())

    _SAFE_TEXT = re.compile(r"[A-Za-z0-9_.-]{1,100}\Z")

    def __init__(
        self,
        output_dir: str,
        stem: str,
        metadata_only: bool = False,
    ):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.jsonl_path = self.output_dir / f"{stem}.jsonl"
        self.csv_path = self.output_dir / f"{stem}.csv"

        self.metadata_only = metadata_only

    def _protect(self, record: dict[str, Any]) -> dict[str, Any]:
        """Conserva solo metadati autorizzati nel profilo remoto."""

        if not self.metadata_only:
            return record

        protected = {}

        for key, value in record.items():

            allowed_value = (
                value is None
                or type(value) in (int, float, bool)
                or (
                    isinstance(value, str)
                    and self._SAFE_TEXT.fullmatch(value) is not None
                )
            )

            if key in self._SAFE_FIELDS and allowed_value:
                protected[key] = value
            else:
                protected[key] = "[OMESSO]"

        return protected

    def append(self, record: dict[str, Any]) -> None:

        record = self._protect(record)

        with self.jsonl_path.open("a", encoding="utf-8") as file:
            file.write(
                json.dumps(
                    record,
                    ensure_ascii=False,
                    default=str,
                ) + "\n"
            )

        flat = {
            key: value
            for key, value in record.items()
            if not isinstance(value, (list, dict))
        }

        write_header = (
            not self.csv_path.exists()
            or self.csv_path.stat().st_size == 0
        )

        with self.csv_path.open(
            "a",
            encoding="utf-8",
            newline="",
        ) as file:

            writer = csv.DictWriter(
                file,
                fieldnames=list(flat.keys()),
            )

            if write_header:
                writer.writeheader()

            writer.writerow(flat)