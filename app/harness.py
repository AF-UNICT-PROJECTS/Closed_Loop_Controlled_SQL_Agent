# 31102026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : 

# Estendere validate_sql con allowed_tables; aggiungere whitelist colonne, controlli su alias, blocco di SELECT *
# , limitazioni temporanee CTE/sottoquery e funzioni esterne.
# COUNT(*) resta ammesso. Una colonna ignota nel negozio puÃ² andare in Repair; nel remoto Ã¨ bloccata.

# 1.1
# Oltre ai controlli SELECT-only e alle autorizzazioni su database, tabelle e colonne
# , verifica che la SQL contenga esclusivamente i segnaposto previsti dal template.
# Blocca query con parametri mancanti, non autorizzati o utilizzati in modo non conforme.
#

from __future__ import annotations

import re
from dataclasses import dataclass

import sqlglot
from sqlglot import exp

# frozen rende immutabile gli attributi della classe una volta assegnati
@dataclass(frozen=True)
class HarnessDecision:
    allowed: bool
    reason: str
    category: str
    repairable: bool = False


class ControlHarness:
    """Policy enforcement deterministico.

    L'LLM propone una query, ma non decide se essa e' autorizzata.
    Questa responsabilita' appartiene all'Harness.
    """

    _FORBIDDEN_TEXT_PATTERNS = (
        r"\bINTO\s+OUTFILE\b",
        r"\bSETTINGS\b",
        r"\bFORMAT\b",
        # Funzioni ClickHouse che possono interrogare risorse esterne al catalogo.
        r"\b(?:remote|remoteSecure|url|file|s3|s3Cluster|hdfs|mysql|postgresql|"
        r"odbc|jdbc|executable|input|dictGet|dictGetOrDefault|cluster|"
        r"clusterAllReplicas)\s*\(",
    )

    _TYPED_PARAMETER = re.compile(r"\{([a-z][a-z0-9_]*):([A-Za-z0-9]+)\}")

    @classmethod
    def _normalized_private_sql(
        cls, sql: str, required: dict[str, str]
    ) -> str | None:
        """Valida i placeholder fuori da stringhe/commenti, poi normalizza per SQLGlot.

        La query originale non viene modificata per l'esecuzione; il client
        ClickHouse ricevera' i parametri nominativi separatamente.
        """
        # Non ammettiamo commenti nel trasporto privato: i placeholder devono
        # comparire nell'SQL effettivamente eseguito, non in testo ignorato.
        if any(token in sql for token in ("--", "/*", "*/", "#")):
            return None
        if not required:
            return sql if "{" not in sql and "}" not in sql else None
        matches = list(cls._TYPED_PARAMETER.finditer(sql))
        if not matches or "{" in cls._TYPED_PARAMETER.sub("", sql) or "}" in cls._TYPED_PARAMETER.sub("", sql):
            return None
        seen = {(m.group(1), m.group(2)) for m in matches}
        if seen != set(required.items()):
            return None

        # Un placeholder dentro una stringa SQL non e' un parametro ClickHouse.
        quote: str | None = None
        offset = 0
        chunks: list[str] = []
        for match in matches:
            between = sql[offset:match.start()]
            i = 0
            while i < len(between):
                char = between[i]
                if char in {"'", '"', '`'}:
                    if quote is None:
                        quote = char
                    elif quote == char:
                        if i + 1 < len(between) and between[i + 1] == char:
                            i += 1
                        else:
                            quote = None
                elif char == "\\" and quote is not None:
                    i += 1
                i += 1
            if quote is not None:
                return None
            name, type_name = match.groups()
            replacement = f"'__private_parameter_{name}__'" if type_name in {"String", "Date"} else "0"
            chunks.extend([between, replacement])
            offset = match.end()
        chunks.append(sql[offset:])
        return "".join(chunks)

    def __init__(self, config: dict):
        self.config = config

    def validate_sql(
        self, sql: str, allowed_tables: list[str] | tuple[str, ...] | None = None,
        required_parameters: dict[str, str] | None = None,
    ) -> HarnessDecision:
        # Primo controllo lessicale: distingue una DML vietata da un probabile errore
        # di sintassi (es. SELEC), che puo' invece entrare nel loop di Repair.
        keyword_match = re.match(r"\s*([A-Za-z]+)", sql)
        first_keyword = keyword_match.group(1).upper() if keyword_match else ""
        if first_keyword in {"INSERT", "UPDATE", "DELETE", "CREATE", "DROP", "ALTER", "TRUNCATE"}:
            return HarnessDecision(
                False,
                f"Operazione {first_keyword} non consentita: il profilo e' SELECT-only.",
                "operation_not_allowed",
                False,
            )
        if first_keyword not in {"SELECT", "WITH"}:
            return HarnessDecision(
                False,
                f"Inizio istruzione SQL non riconosciuto: {first_keyword or 'vuoto'}",
                "syntax_error",
                True,
            )

        # Blocchiamo alcune estensioni ClickHouse non necessarie al prototipo.
        for pattern in self._FORBIDDEN_TEXT_PATTERNS:
            if re.search(pattern, sql, flags=re.IGNORECASE):
                return HarnessDecision(
                    False,
                    "La query contiene una clausola non consentita dal profilo SELECT-only.",
                    "policy_violation",
                    False,
                )

        parsed_sql = sql
        if required_parameters is not None:
            parsed_sql = self._normalized_private_sql(sql, required_parameters)
            if parsed_sql is None:
                return HarnessDecision(
                    False, "Parametri SQL non conformi al template autorizzato.",
                    "policy_violation", False,
                )

        try:
            statements = sqlglot.parse(parsed_sql, read="clickhouse")
        except Exception as exc:
            return HarnessDecision(
                False,
                f"SQL non analizzabile: {exc}",
                "syntax_error",
                True,
            )

        if len(statements) != 1:
            return HarnessDecision(
                False,
                "E' consentita una sola istruzione SQL per tentativo.",
                "policy_violation",
                False,
            )

        tree = statements[0]

        # Defense in depth: qualunque DML/DDL annidato viene bloccato.
        forbidden_nodes = (
            exp.Insert,
            exp.Update,
            exp.Delete,
            exp.Create,
            exp.Drop,
            exp.Alter,
        )
        if any(tree.find(node_type) is not None for node_type in forbidden_nodes):
            return HarnessDecision(
                False,
                "Il profilo corrente consente solamente query SELECT.",
                "operation_not_allowed",
                False,
            )

        # Una query SELECT puo' avere root Select, Union o altra exp.Query.
        if not isinstance(tree, exp.Query):
            return HarnessDecision(
                False,
                "L'istruzione non e' una query SELECT autorizzata.",
                "operation_not_allowed",
                False,
            )

        db_cfg = self.config["database"]
        permitted_tables = set(db_cfg["allowed_tables"])
        if allowed_tables is not None:
            permitted_tables.intersection_update(allowed_tables)
        allowed_databases = set(db_cfg["allowed_databases"])

        tables = list(tree.find_all(exp.Table))
        if not tables:
            return HarnessDecision(
                False,
                "La query non accede ad alcuna tabella del database sperimentale.",
                "scope_violation",
                False,
            )

        for table in tables:
            table_name = table.name
            database_name = table.db or next(iter(allowed_databases))

            if table_name not in permitted_tables:
                return HarnessDecision(
                    False,
                    f"Tabella non consentita: {database_name}.{table_name}",
                    "scope_violation",
                    False,
                )

            if database_name not in allowed_databases:
                return HarnessDecision(
                    False,
                    f"Database non consentito: {database_name}",
                    "scope_violation",
                    False,
                )

        # Le whitelist colonna sono ricavate esclusivamente dal catalogo curato.
        # Le tabelle protette restano protette anche con un override di benchmark.
        catalog_tables = self.config.get("catalog", {}).get("tables", {})
        if catalog_tables:
            if tree.find(exp.CTE) or tree.find(exp.Subquery):
                return HarnessDecision(
                    False, "CTE e sottoquery non sono ancora supportate dalla policy colonne.",
                    "policy_violation", False,
                )
                
            aliases = {}
            for table in tables:
                if table.name not in catalog_tables:
                    return HarnessDecision(False, "Tabella fuori catalogo.", "scope_violation", False)
                aliases[table.alias_or_name] = table.name
                aliases[table.name] = table.name

            all_columns = {
                table: set(info["columns"]) for table, info in catalog_tables.items()
            }

            used_tables = {t.name for t in tables}

            # SELECT * e t.* esporrebbero anche colonne future/non autorizzate.
            # COUNT(*) e' consentito perche' non estrae i valori delle colonne.
            for star in tree.find_all(exp.Star):
                if not isinstance(star.parent, exp.Count):
                    return HarnessDecision(False, "Wildcard SELECT * non autorizzato.",
                                           "policy_violation", False)

            projection_aliases = {alias.alias for alias in tree.find_all(exp.Alias) if alias.alias}

            for column in tree.find_all(exp.Column):
                if isinstance(column.this, exp.Star):
                    continue

                name = column.name

                if name in projection_aliases and not column.table:
                    continue

                if column.table:
                    table_name = aliases.get(column.table)
                    if table_name is None:
                        return HarnessDecision(False, "Alias di tabella sconosciuto.",
                                               "scope_violation", False)
                    candidates = [table_name]
                else:
                    candidates = list(used_tables)

                if not any(name in all_columns[table] for table in candidates):
                    # Anche l'errore di colonna inesistente deve restare generico
                    # verso l'LLM (non inoltriamo messaggi nativi ClickHouse).
                    repairable = bool(self.config.get("schema_selection", {}).get(
                        "repair_unknown_columns", False
                    ))
                    return HarnessDecision(False, "Colonna non presente nello schema approvato.",
                                           "schema_error" if repairable else "scope_violation", repairable)

        return HarnessDecision(True, "Query SELECT consentita.", "allow", False)
