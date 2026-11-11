# 31102026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : 

# Crea LLMContextGuard: controlla lunghezza e pattern evidenti di dati personali nel goal
# , verifica che lo schema sia quello autorizzato e permette soltanto feedback predefiniti.

# Non Ã¨ un DLP completo: resta necessario proteggere i dati a livello DB, API e operazioni.

from __future__ import annotations

import re
from dataclasses import dataclass

from app.private_request import PrivateRequestRegistry


class UnsafeLLMContext(ValueError):
    """Blocco prudenziale prima di qualsiasi richiesta a un modello esterno."""


@dataclass(frozen=True)
class SafeLLMContext:
    goal: str
    schema: str
    previous_sql: str | None
    feedback: str | None


class LLMContextGuard:
    """Controlla i confini informativi delle chiamate al modello.

    Non invia risultati DB, messaggi grezzi d'errore o SQL precedenti.
    La classificazione PII tramite regex NON sostituisce un DLP completo.
    """

    _PATTERNS = (
        re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}"),
        re.compile(r"(?i)\b(?:api[_ -]?key|secret|password|token)\s*[:=]\s*\S+"),
        re.compile(r"\b(?:\+?39[ .-]?)?(?:3\d{2})[ .-]?\d{3}[ .-]?\d{4}\b"),
    )

    # Il feedback raw non va mai al modello: solo frasi approvate da noi.
    _ALLOWED_FEEDBACK = (
        "La precedente SQL non e' valida. Rigenera una SELECT conforme allo schema autorizzato.",
        "La query precedente non e' autorizzata. Usa solo le risorse approvate.",
        "L'esecuzione precedente non e' riuscita. Rigenera una SELECT usando lo schema approvato.",
        "Il risultato non coincide con quello atteso nel benchmark. Riconsidera la richiesta.",
    )

    def __init__(self, config: dict):
        self.config = config

    def check_goal(self, goal: str) -> None:

        # Il profilo remoto non permette di disabilitare la protezione.
        if self.config.get("db_profile") == "energia_remote":
            if not isinstance(goal, str) or not goal.strip():
                raise UnsafeLLMContext("Richiesta autorizzata mancante")
            if len(goal) > int(self.config.get("data_protection", {}).get("max_goal_chars", 1000)):
                raise UnsafeLLMContext("Richiesta autorizzata troppo lunga")
            if any(pattern.search(goal) for pattern in self._PATTERNS):
                raise UnsafeLLMContext("Il template approvato contiene potenziali segreti")
            return

        # Legge il parametro 'enabled' da 'data_protection' : se Ã¨ False, disabilita i controlli PII e lunghezza. Default True.
        if not self.config.get("data_protection", {}).get("enabled", True):
            return

        if not isinstance(goal, str) or not goal.strip():
            raise UnsafeLLMContext("Richiesta vuota")

        if len(goal) > int(self.config.get("data_protection", {}).get("max_goal_chars", 1000)):
            raise UnsafeLLMContext("Richiesta troppo lunga per l'invio al modello")

        if any(p.search(goal) for p in self._PATTERNS):
            raise UnsafeLLMContext("La richiesta contiene potenziali dati personali o credenziali")

    def prepare(self, *, goal: str, schema: str,
                previous_sql: str | None = None, feedback: str | None = None,
                template_id: str | None = None) -> SafeLLMContext:

        remote = self.config.get("db_profile") == "energia_remote"
        if remote:
            if not template_id or goal != PrivateRequestRegistry(self.config).approved_goal(template_id):
                raise UnsafeLLMContext("Goal remoto non approvato per il modello")

        # Legge il parametro 'enabled' da 'data_protection' : se Ã¨ False, disabilita i controlli e restituisce il contesto senza validare lo schema
        if not remote and not self.config.get("data_protection", {}).get("enabled", True):
            return SafeLLMContext(goal=goal, schema=schema, previous_sql=previous_sql, feedback=feedback)

        self.check_goal(goal)

        # Anche chi richiama build_graph direttamente non puo' iniettare uno
        # schema arbitrario: verifichiamo l'uguaglianza col catalogo approvato.
        from app.schema_selector import SchemaSelector

        if not isinstance(schema, str) or schema != SchemaSelector(self.config).select(goal).text:
            raise UnsafeLLMContext("Schema non corrispondente al catalogo approvato")

        if feedback is not None and feedback not in self._ALLOWED_FEEDBACK:
            raise UnsafeLLMContext("Feedback non approvato per l'LLM")

        return SafeLLMContext(goal=goal, schema=schema, previous_sql=None, feedback=feedback)
