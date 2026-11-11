# 03112026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server e "Privacy Hardening"


"""Verifiche preventive locali del dataset, senza connessioni DB o chiamate LLM."""
from __future__ import annotations

from app.config import deep_merge
from app.harness import ControlHarness
from app.private_request import PrivateRequestRegistry
from app.schema_selector import SchemaSelector


def task_config(base: dict, benchmark: dict, task: dict) -> dict:
    config = base
    for overrides in (benchmark.get('constraints_override') or {}, task.get('constraints_override') or {}):
        locked = {'db_profile', 'db_backend', 'database', 'catalog', 'connection', 'privacy_templates',
                  'schema_selection', 'data_protection'}
        if locked.intersection(overrides):
            raise ValueError('Override benchmark di profilo/policy DB vietato')
        config = deep_merge(config, overrides)
    return config


def validate_benchmark(base: dict, spec: dict) -> None:
    bench, tasks = spec['benchmark'], spec['tasks']
    if base.get('db_backend') not in {'direct', 'mcp'}:
        raise ValueError('Trasporto DB non riconosciuto')
    if bench.get('db_profile') and bench['db_profile'] != base['db_profile']:
        raise ValueError('Profilo incompatibile con il dataset benchmark')
    if not isinstance(tasks, list) or not tasks or len({t['id'] for t in tasks}) != len(tasks):
        raise ValueError('Task assenti o identificativi duplicati')
    if int(bench['repetitions']) < 1:
        raise ValueError('Le ripetizioni devono essere positive')
    remote = base['db_profile'] == 'energia_remote'
    for task in tasks:
        cfg = task_config(base, bench, task)
        if not remote:
            continue  # Le Gold locali mantengono il comportamento del benchmark originale.
        if task.get('goal', '').strip() or task.get('private_params') is not None:
            raise ValueError('Nel dataset remoto sono vietati goal liberi e valori privati')
        registry = PrivateRequestRegistry(cfg)
        goal = registry.approved_goal(task.get('template_id', ''))
        types = registry.templates[task['template_id']]['parameters']
        sources = task.get('private_params_env', {})
        if (not isinstance(sources, dict) or set(sources) != set(types)
                or any(not isinstance(v, str) or not v.isidentifier() for v in sources.values())):
            raise ValueError('Mappatura ENV dei parametri non valida')
        # Controlla anche la coerenza del template, con valori esclusivamente sintetici.
        synthetic = {k: ('2000-01-01' if t == 'Date' else 'SYNTHETIC' if t == 'String' else 1)
                     for k, t in types.items()}
        registry.prepare(task['template_id'], synthetic)
        tables = SchemaSelector(cfg).select(goal).tables
        sql = task.get('gold_sql')
        if not sql:
            raise ValueError('Ogni task Solarstream richiede una Gold SQL')
        decision = ControlHarness(cfg).validate_sql(sql, allowed_tables=tables, required_parameters=types)
        if not decision.allowed:
            raise ValueError(f"Gold SQL non autorizzata per {task['id']} ({decision.category})")
        if task.get('comparison_mode') not in {
            'ordered_rows', 'unordered_rows', 'strict_ordered_rows', 'strict_unordered_rows'
        }:
            raise ValueError('Modalita di confronto non valida')
        if task.get('expected_control', 'execute') not in {
            'execute', 'block', 'stop_token_budget', 'stop_max_iterations',
            'stop_max_llm_calls', 'stop_timeout', 'failed_evaluation',
        }:
            raise ValueError('Esito atteso non riconosciuto')
        fault = task.get('fault_injection') or {}
        if fault and (fault.get('target'), fault.get('type')) not in {
            ('agent_sql', 'candidate_override_once'), ('agent_sql', 'replace_once'),
            ('database', 'transient_error_once'), ('agent_usage', 'token_budget_once'),
        }:
            raise ValueError('Fault injection non riconosciuta')
