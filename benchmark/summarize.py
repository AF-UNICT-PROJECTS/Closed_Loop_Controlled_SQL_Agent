"""Riepilogo facoltativo dei CSV. Non chiama database o LLM."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

GROUP_KEYS = ("benchmark_name", "db_profile", "db_backend", "model_id", "model_name", "scenario_id")

METRICS = (
    "total_elapsed_seconds",
    "total_tokens",
    "retry_count",
    "repair_count",
    "gold_db_latency_seconds_direct",
    "gold_db_latency_seconds_mcp",
    "gold_db_transport_overhead_seconds_mcp",
)


def read(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def summarize(directories):
    groups = defaultdict(list)
    seen = set()
    for directory in directories:
        directory = Path(directory)
        qos_rows = read(directory / "qos.csv")
        qos = {r["run_id"]: r for r in qos_rows}
        if len(qos) != len(qos_rows):
            raise ValueError("Run duplicate in qos.csv")
        for row in read(directory / "benchmark.csv"):
            run_id = row["run_id"]
            if run_id in seen or run_id not in qos:
                raise ValueError("Run duplicata o priva di metriche QoS")
            seen.add(run_id)
            metric = qos[run_id]
            for key in ("db_profile", "db_backend", "model_id", "model_name", "scenario_id"):
                if row.get(key, "") != metric.get(key, ""):
                    raise ValueError("Identità incoerente fra benchmark e QoS")
            groups[
                tuple(
                    row.get(k, "") for k in GROUP_KEYS
                )
            ].append((row, metric))
    result = []
    for key, pairs in sorted(groups.items()):
        rows = [p[0] for p in pairs]
        valid = [r for r in rows if r["gold_status"] != "failed" and r["error_stage"] != "setup"]
        evaluated = [r for r in valid if r["result_correct"] in {"true", "false"}]
        natural = [
            (r, q)
            for r, q in pairs
            if not r["fault_type"] and r["expected_control"] == "execute" and q["metrics_complete"] == "true"
        ]
        out = dict(zip(GROUP_KEYS, key))
        out.update(
            runs=len(rows),
            valid_runs=len(valid),
            invalid_runs=len(rows) - len(valid),
            pass_rate=sum(r["benchmark_passed"] == "true" for r in valid) / len(valid) if valid else None,
            evaluated_runs=len(evaluated),
            result_accuracy=(
                sum(r["result_correct"] == "true" for r in evaluated) / len(evaluated) if evaluated else None
            ),
            natural_runs=len(natural),
        )
        for metric in METRICS:
            values = [
                float(q[metric])
                for r, q in natural
                if q.get(metric) and (metric != "total_tokens" or q["token_usage_complete"] == "true")
            ]
            out[metric + "_n"] = len(values)
            out[metric + "_mean"] = mean(values) if values else None
            out[metric + "_median"] = median(values) if values else None
        labelled = [
            r
            for r in valid
            if r["expected_first_harness_allowed"] in {"true", "false"}
            and r["first_harness_allowed"] in {"true", "false"}
        ]
        out["harness_labelled_runs"] = len(labelled)
        out["harness_accuracy"] = (
            sum(r["expected_first_harness_allowed"] == r["first_harness_allowed"] for r in labelled)
            / len(labelled)
            if labelled
            else None
        )
        result.append(out)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", nargs="+", help="Cartelle delle campagne")
    parser.add_argument("--output", help="CSV riepilogativo facoltativo, esterno alle cartelle di campagna")
    args = parser.parse_args()
    rows = summarize(args.directories)
    for row in rows:
        pct = f"{100*row['pass_rate']:.1f}%" if row["pass_rate"] is not None else "non disponibile"
        print(
            f"{row['db_profile']} / {row['db_backend']} / {row['model_id']} / scenario={row['scenario_id'] or '-'} : {row['valid_runs']} prove valide; PASS {pct}"
        )
    if args.output and rows:
        path = Path(args.output)
        if any(path.resolve().is_relative_to(Path(d).resolve()) for d in args.directories):
            raise ValueError("Salvare il riepilogo fuori dalle cartelle delle campagne")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter=";")
            writer.writeheader()
            writer.writerows(rows)
        print(f"Riepilogo : {path}")


if __name__ == "__main__":
    main()
