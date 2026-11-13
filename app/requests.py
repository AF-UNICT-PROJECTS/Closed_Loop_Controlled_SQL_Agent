"""Template e parametri tipizzati, condivisi fra CLI, API e benchmark."""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass
from datetime import date

# La costante PLACEHOLDER definisce un'espressione regolare per individuare segnaposto nel formato {nome:Tipo} all'interno del testo.
PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]*):([A-Za-z0-9]+)\}")
# TYPES definisce un set di tipi di dato ammessi, come String, Date, Int32, Float64
TYPES = {"String", "Date", "Int32", "Int64", "UInt32", "UInt64", "Float64"}

# Funzione convert : Riceve un valore in input e il tipo atteso, validandolo rigorosamente. 
# Se il parametro è una String, blocca valori vuoti. Se è una Date, la standardizza nel formato ISO 8601.
# ....
def convert(value, kind):
    if kind == "String":
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Parametro String vuoto o non testuale")
        return value
    if kind == "Date":
        return date.fromisoformat(str(value)).isoformat()
    if isinstance(value, bool):
        raise ValueError("Booleano non ammesso come parametro numerico")
    if kind == "Float64":
        result = float(value)
        if not math.isfinite(result):
            raise ValueError("Parametro numerico non finito")
        return result
    if kind not in TYPES:
        raise ValueError(f"Tipo parametro non supportato : {kind}")
    if not isinstance(value, (int, str)):
        raise ValueError("Parametro intero richiesto")
    result = int(value)
    bits = int(kind[-2:])
    low = 0 if kind.startswith("U") else -(2 ** (bits - 1))
    high = 2**bits - 1 if kind.startswith("U") else 2 ** (bits - 1) - 1
    if not low <= result <= high:
        raise ValueError("Parametro intero fuori intervallo")
    return result


@dataclass(frozen=True)
class PreparedRequest:
    goal: str
    schema_goal: str
    parameters: dict
    parameter_types: dict
    template_id: str | None = None

# Classe RequestRegistry : Inizializza i template leggendoli da una configurazione esterna. 
# Il metodo definition verifica che i nomi delle variabili rispettino le regole di formattazione, che i tipi siano supportati 
# e che i segnaposto presenti nel testo combacino esattamente con quelli dichiarati. 
# Il metodo prepare orchestra il tutto : converte i parametri, li inietta nel template e restituisce l'oggetto PreparedRequest.
class RequestRegistry:
    def __init__(self, config):
        self.templates = config.get("templates", {}).get("templates", {})

    def definition(self, template_id):
        if template_id not in self.templates:
            raise ValueError(f"Template non riconosciuto : {template_id}")
        item = self.templates[template_id]
        goal, types = item["goal"], item["parameters"]
        if any(
            not re.fullmatch("[a-z][a-z0-9_]*", name) or kind not in TYPES for name, kind in types.items()
        ):
            raise ValueError("Definizione dei parametri non valida")
        if set(PLACEHOLDER.findall(goal)) != set(types.items()):
            raise ValueError("Segnaposto del template incoerenti")
        return goal, types

    def prepare(self, template_id, parameters=None):
        goal, types = self.definition(template_id)
        parameters = parameters or {}
        if set(parameters) != set(types):
            raise ValueError(f'Parametri richiesti : {", ".join(types) or "nessuno"}')
        values = {name: convert(parameters[name], kind) for name, kind in types.items()}

        # Questo comando è il cuore del motore di sostituzione. 
        # Sostituisce dinamicamente ogni segnaposto trovato in goal con il suo valore reale e formattato in sicurezza.
        # Ecco la scomposizione esatta dell'istruzione :

        #     PLACEHOLDER.sub(...) : È il metodo della libreria delle espressioni regolari che cerca all'interno di goal (il testo del template) 
        #     tutte le occorrenze che corrispondono al pattern del segnaposto.   

        #     lambda m : : Invece di sostituire il testo con una stringa fissa, passa una funzione anonima (lambda) 
        #     che viene eseguita per ogni singolo ritrovamento. La variabile m rappresenta l'oggetto "match" della corrispondenza trovata.   

        #     m[1] : L'espressione regolare è stata costruita con le parentesi per creare dei "gruppi". 
        #     Il gruppo 0 è l'intero segnaposto (es. {data_inizio:Date}), mentre il gruppo 1 cattura solo il primo frammento
        #     , ovvero il nome della variabile (es. data_inizio).   

        #     values[m[1]] : Usa il nome appena estratto dalla regex per interrogare il dizionario values
        #     , recuperando il dato reale che era stato precedentemente validato dalla funzione convert.   

        #     json.dumps(...) : Converte il valore estratto in una stringa sicura pronta per essere scritta. 
        #     Questo espediente risolve un grave problema di formattazione : 
        #     se il valore è un numero lo stampa così com'è (es. 42)
        #     , ma se è una stringa aggiunge automaticamente i doppi apici corretti per isolarlo testualmente (es. "Italia") 
        #     ed effettua l'escape di eventuali apici interni, bloccando alla radice i rischi di injection.   

        #     ensure_ascii=False : È un parametro fondamentale di json.dumps che ordina di preservare 
        #     intatti i caratteri accentati (come le lettere à, è, ì) o speciali
        #     , impedendo che vengano convertiti nelle rispettive e illeggibili codifiche unicode (es. \u00e0) all'interno della query finale.
        complete = PLACEHOLDER.sub(lambda m: json.dumps(values[m[1]], ensure_ascii=False), goal)

        return PreparedRequest(complete, goal, values, dict(types), template_id)

# Funzione resolve_parameters : Si occupa di prelevare i parametri necessari miscelandoli in modo sicuro
# , permettendo di leggerli direttamente dal codice oppure estraendoli dalle variabili d'ambiente di sistema tramite os.environ. 
# Genera un errore in caso di parametri mancanti o definiti due volte.
def resolve_parameters(values=None, env_sources=None):
    result = dict(values or {})
    for name, env_name in (env_sources or {}).items():
        if name in result:
            raise ValueError(f"Parametro specificato due volte : {name}")
        if env_name not in os.environ or not os.environ[env_name].strip():
            raise ValueError(f"Variabile parametro mancante : {env_name}")
        result[name] = os.environ[env_name]
    return result
