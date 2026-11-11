# 31102026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : 

# Modifica il prompt dell'LLM affinché generi query SQL contenenti segnaposto tipizzati, ad esempio {impianto_id:String}, senza conoscere il valore effettivo dell'identificativo.
# L'LLM riceve esclusivamente lo schema autorizzato, la richiesta approvata e i tipi dei parametri.
#

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Mapping

from pydantic import BaseModel, Field

# Factory per istanziare il modello corretto in base allo specifico provider
# le keys dei modelli vengono caricate tramite la funzione load_dotenv() di dotenv in os.environ, 
# poi le funzioni di LangChain (ChatOpenAI, ChatAnthropic, ChatGoogleGenerativeAI) le leggono automaticamente
def create_model(provider: str, model_name: str, temperature: float, max_tokens: int):
    if provider == "openai":
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(model=model_name, temperature=temperature, max_tokens=max_tokens)
    elif provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(model=model_name, temperature=temperature, max_tokens=max_tokens)
    elif provider == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(model=model_name, temperature=temperature, max_tokens=max_tokens)
    else:
        raise ValueError(f"Provider non supportato : {provider}")

class SQLProposal(BaseModel):
    sql: str = Field(description="Una singola query SELECT valida per ClickHouse")


@dataclass(frozen=True)
class AgentGeneration:
    sql: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    latency_seconds: float


class SQLAgent:
    """Agente NL -> SQL. Il controllo di sicurezza NON e' affidato al modello."""
    def __init__(self, config: dict, provider: str, model_name: str):
        self.config = config
        self.provider = provider
        self.model_name = model_name
        
        self.model = create_model(
            provider=self.provider,
            model_name=self.model_name,
            temperature=float(config["model"]["temperature"]),
            max_tokens=int(config["model"]["max_output_tokens"])
        )
        # OpenAI: usiamo lo schema JSON invece della classe Pydantic per
        # evitare che l'SDK inserisca SQLProposal nel campo interno `parsed`
        # di ParsedChatCompletion (warning Pydantic su alcune versioni).
        # L'output verra' comunque validato esplicitamente con SQLProposal.
        if self.provider == "openai":
            self.structured_model = self.model.with_structured_output(
                SQLProposal.model_json_schema(),
                method="json_schema",
                include_raw=True,
            )
        else:
            self.structured_model = self.model.with_structured_output(
                SQLProposal,
                include_raw=True,
            )

    def generate(
        self,
        goal: str,
        schema: str,
        previous_sql: str | None = None,
        feedback: str | None = None,
        parameter_types: Mapping[str, str] | None = None,
    ) -> AgentGeneration:
        prompt = f"""
Sei un SQL Agent che opera su ClickHouse.

OBIETTIVO
Traduci la richiesta dell'utente in UNA SOLA query SELECT.

REGOLE
- Usa esclusivamente database, tabelle e colonne presenti nello schema.
- Non usare INSERT, UPDATE, DELETE, DDL, SETTINGS, INTO OUTFILE o FORMAT.
- Non inventare tabelle o colonne.
- Le relazioni indicate nello schema sono logiche e possono essere usate per i JOIN.
- Se ricevi feedback da un tentativo precedente, correggi la query.

SCHEMA
{schema}

RICHIESTA UTENTE
{goal}

QUERY PRECEDENTE
{previous_sql or 'nessuna'}

FEEDBACK PRECEDENTE
{feedback or 'nessuno'}
""".strip()

        if parameter_types:
            placeholders = ", ".join(
                f"{{{name}:{type_name}}}" for name, type_name in parameter_types.items()
            )
            prompt += (
                "\n\nPARAMETRI PRIVATI (solo segnaposto, nessun valore)\n"
                f"Usa ESATTAMENTE i segnaposto ClickHouse {placeholders} nella SELECT. "
                "Non sostituirli con valori letterali, non rinominarli e non ometterli. "
                "Non chiedere i valori al modello: saranno associati in modo sicuro dal runtime."
            )

        start = time.perf_counter()
        response = self.structured_model.invoke(prompt)
        elapsed = time.perf_counter() - start

        parsed = response.get("parsed")
        raw = response.get("raw")
        if parsed is None:
            raise RuntimeError("Il modello non ha prodotto uno structured output SQL valido.")

        # OpenAI (schema JSON) produce un dict; altri provider possono
        # restituire direttamente un'istanza SQLProposal.
        proposal = SQLProposal.model_validate(parsed)

        usage = getattr(raw, "usage_metadata", None) or {}
        return AgentGeneration(
            sql=proposal.sql.strip(),
            input_tokens=int(usage.get("input_tokens", 0) or 0),
            output_tokens=int(usage.get("output_tokens", 0) or 0),
            total_tokens=int(usage.get("total_tokens", 0) or 0),
            latency_seconds=elapsed,
        )
