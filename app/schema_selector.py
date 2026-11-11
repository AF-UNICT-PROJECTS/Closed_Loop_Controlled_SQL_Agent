# 30102026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : 
# file creato da zero per gestire la selezione delle tabelle, cioÃ¨ lo schema da passare al LLM 
# senza interrogare DB o usare LLM.
# In pratica, Ã¨ un filtro intelligente che decide quali tabelle mostrare all'LLM in base alla domanda (il goal) che l'utente ha fatto.
# In un database aziendale con centinaia di tabelle, non puoi inviare l'intera struttura del DB all'LLM (sforeresti la context window e aumenteresti i costi, rischiando anche allucinazioni). 
# Questo codice risolve il problema in modo rapido e sicuro, senza usare un'altra intelligenza artificiale per decidere.
# Il sistema si basa esclusivamente sulle parole usate nella domanda e le confronta con un "catalogo" (un file YAML che contiene i metadati del DB, come nomi delle tabelle e parole chiave associate). 
# In questo modo, l'operazione Ã¨ istantanea e a costo zero in termini di elaborazione LLM.
from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass


class SchemaSelectionError(ValueError):
    """Nessuna selezione sicura possibile: non interrogare l'LLM."""


@dataclass(frozen=True)
class SchemaSelection:
    text: str
    tables: tuple[str, ...]
    latency_seconds: float


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value)
    return "".join(c for c in value if not unicodedata.combining(c)).casefold()


class SchemaSelector:
    """Selezione deterministica di sole tabelle approvate dal catalogo.

    Non effettua query sui dati e non invoca LLM. Le annotazioni del catalogo
    devono essere curate e prive di informazioni riservate.
    """

    def __init__(self, config: dict):
        self.catalog = config["catalog"]
        self.policy = config.get("schema_selection", {})

    def select(self, goal: str) -> SchemaSelection:

        start = time.perf_counter()
        tables = self.catalog["tables"]
        max_tables = int(self.policy.get("max_tables", 5))

        if max_tables < 1:
            raise SchemaSelectionError("max_tables deve essere positivo")
        
        if self.policy.get("include_all_if_small", False) and len(tables) <= max_tables:
            chosen = list(tables)
        else:
            normalized = _normalize(goal)
            scored: list[tuple[int, str]] = []
            for name, item in tables.items():
                keywords = [name] + list(item.get("keywords", []))
                score = 0
                for word in keywords:
                    term = _normalize(str(word)).strip()
                    if term and re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", normalized):
                        score += 1
                if score:
                    scored.append((score, name))
            scored.sort(key=lambda item: (-item[0], item[1]))
            chosen = [name for _, name in scored[:max_tables]]
        
        if not chosen:
            raise SchemaSelectionError("Nessuna tabella pertinente individuata nel catalogo approvato")

        # I JOIN necessari dovranno essere dedotti dai termini del goal o dalle
        # annotazioni del catalogo. Non allarghiamo silenziosamente il perimetro.
        db = self.catalog["database"]
        parts = [f"{db}.{table}(" + ", ".join(
            f"{col} {typ}" for col, typ in tables[table]["columns"].items()
        ) + ")" for table in chosen]
        relations = []
        for relation in self.catalog.get("relations", []):
            match = re.fullmatch(r"([\w]+)\.([\w]+) -> ([\w]+)\.([\w]+)", relation)
            if match and {match.group(1), match.group(3)}.issubset(set(chosen)):
                relations.append(relation)
        if relations:
            parts.append("Relazioni logiche:\n- " + "\n- ".join(relations))

        # Solarstream : JOIN composti candidati. Un JOIN per dispositivo
        # deve usare congiuntamente plant_id e device_id, se disponibili.
        hints = []
        for item in self.catalog.get("join_hints", []):
            if not isinstance(item, dict):
                continue
            left, right, pairs = item.get("left"), item.get("right"), item.get("pairs")
            if left not in chosen or right not in chosen or not isinstance(pairs, list) or not pairs:
                continue
            if not all(
                isinstance(pair, list) and len(pair) == 2
                and pair[0] in tables[left]["columns"]
                and pair[1] in tables[right]["columns"]
                for pair in pairs
            ):
                continue
            condition = " AND ".join(
                f"{left}.{a} = {right}.{b}" for a, b in pairs
            )
            hints.append(condition)
        if hints:
            parts.append("Possibili JOIN (da verificare, non FK dichiarate):\n- " + "\n- ".join(hints))
        return SchemaSelection("\n".join(parts), tuple(chosen), time.perf_counter() - start)
