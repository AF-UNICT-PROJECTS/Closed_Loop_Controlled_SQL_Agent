# 03112026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server e per il "Privacy Hardening"


"""Sintesi locale dei CSV di benchmark. Non usa DB, LLM o servizi esterni."""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean, median


def flag(value):
    return {'True': True, 'False': False}.get(str(value))


def confusion(rows, expected, observed, prefix):
    # Positivo = query autorizzata per Harness; risultato corretto per Evaluator.
    pairs = [(flag(r.get(expected)), flag(r.get(observed))) for r in rows]
    valid = [(e, a) for e, a in pairs if e is not None and a is not None]
    tp = sum(e and a for e, a in valid)
    tn = sum(not e and not a for e, a in valid)
    fp = sum(not e and a for e, a in valid)
    fn = sum(e and not a for e, a in valid)
    ratio = lambda a, b: a / b if b else None
    return {prefix + k: v for k, v in {
        'labelled_count': len(valid), 'unlabelled_or_unobserved_count': len(rows) - len(valid),
        'tp': tp, 'tn': tn, 'fp': fp, 'fn': fn,
        'accuracy': ratio(tp + tn, len(valid)), 'precision': ratio(tp, tp + fp),
        'recall': ratio(tp, tp + fn), 'f1': ratio(2 * tp, 2 * tp + fp + fn),
    }.items()}


def summarize(paths):
    groups = defaultdict(list)
    seen = set()
    for path in paths:
        with Path(path).open(encoding='utf-8-sig', newline='') as f:
            for row in csv.DictReader(f):
                if 'benchmark_passed' not in row:
                    raise ValueError('Fornire CSV risultati benchmark, non CSV audit')
                identity = row.get('run_id')
                if identity and identity in seen:
                    raise ValueError('Run duplicata nei file di input')
                if identity:
                    seen.add(identity)
                key = tuple(row.get(k, '') for k in ('benchmark', 'db_profile', 'db_backend', 'model_id', 'model_name'))
                groups[key].append(row)
    results = []
    for key, rows in sorted(groups.items()):
        out = dict(zip(('benchmark', 'db_profile', 'db_backend', 'model_id', 'model_name'), key))
        evaluated = [r for r in rows if flag(r.get('result_correct')) is not None]
        natural = [r for r in rows if not r.get('fault_type') and flag(r.get('tokens_simulated')) is not True
                   and r.get('expected_control') == 'execute']
        out.update(runs=len(rows), passed=sum(flag(r['benchmark_passed']) is True for r in rows),
                   evaluated_count=len(evaluated),
                   correct_count=sum(flag(r.get('result_correct')) is True for r in evaluated),
                   natural_runs=len(natural))
        out['pass_rate'] = out['passed'] / len(rows)
        out['result_accuracy'] = out['correct_count'] / len(evaluated) if evaluated else None
        for metric in ('total_elapsed_seconds', 'total_tokens', 'llm_calls', 'retry_count', 'repair_count',
                       'db_latency_seconds_direct', 'db_latency_seconds_mcp',
                       'db_server_latency_seconds_mcp', 'db_transport_overhead_seconds_mcp',
                       'gold_db_latency_seconds_direct', 'gold_db_latency_seconds_mcp',
                       'gold_db_server_latency_seconds_mcp', 'gold_db_transport_overhead_seconds_mcp'):
            values = [float(r[metric]) for r in natural if r.get(metric) not in (None, '', '[OMESSO]')]
            out['natural_' + metric + '_mean'] = mean(values) if values else None
            out['natural_' + metric + '_median'] = median(values) if values else None
        out.update(confusion(rows, 'expected_first_harness_allowed', 'first_harness_allowed', 'harness_'))
        out.update(confusion(rows, 'expected_first_evaluation_correct', 'first_evaluation_correct', 'evaluator_'))
        results.append(out)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', nargs='+', help='CSV dei risultati Direct e/o MCP')
    parser.add_argument('--output', default='benchmark/results/solarstream/summary.csv')
    args = parser.parse_args()
    rows = summarize(args.files)
    if not rows:
        raise SystemExit('Nessun risultato da riassumere')
    output = Path(args.output)
    if output.resolve() in {Path(x).resolve() for x in args.files}:
        raise ValueError('Il file di sintesi deve essere diverso dagli input')
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter=';')
        writer.writeheader()
        writer.writerows(rows)
    output.with_suffix('.json').write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding='utf-8')
    print('Sintesi locale salvata :', output)


if __name__ == '__main__':
    main()
