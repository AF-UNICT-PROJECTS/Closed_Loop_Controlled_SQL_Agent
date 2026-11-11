# 01112026, MODIFICHE PER GESTIONE DATABASE REMOTO (ENERGIA) E MCP Server : 

# 1.1
# Adeguamento della CLI
# Introduce le opzioni --template e --param-env per eseguire richieste remote attraverso template autorizzati.
# I parametri riservati vengono recuperati dalle variabili d'ambiente, evitando di inserirne direttamente i valori nella riga di comando.
#

from __future__ import annotations

import argparse
import os

from dotenv import load_dotenv

from app.config import load_constraints
from app.runtime import ControlledSQLRuntime


def main():
    parser = argparse.ArgumentParser(description="Esecuzione CLI del Controlled SQL Agent")
    parser.add_argument(
        "question",
        nargs="?",
        default="Mostrami i prodotti con quantita di magazzino inferiore a 20",
    )
    parser.add_argument("--provider", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--template", default=None,
                        help="ID template approvato (energia_remote)")
    parser.add_argument("--param-env", action="append", default=[], metavar="NAME=ENV_VAR",
                        help="Mappa il parametro privato NAME a una variabile d'ambiente")
    
    args = parser.parse_args()

    load_dotenv()
    provider = args.provider or os.environ.get("DEFAULT_PROVIDER", "openai")
    model = args.model or os.environ.get("DEFAULT_MODEL")
    if not model:
        raise SystemExit("Configura DEFAULT_MODEL nel file .env")

    runtime = ControlledSQLRuntime(load_constraints(), provider, model)
    if runtime.is_remote:
        if not args.template:
            raise SystemExit("Per energia_remote specificare --template")
        definitions = runtime.private_request_registry.templates.get(args.template, {}).get("parameters", {})
        private_params = {}
        for binding in args.param_env:
            if "=" not in binding:
                raise SystemExit("Usare --param-env NOME=VARIABILE_AMBIENTE")
            name, env_name = binding.split("=", 1)
            if name not in definitions or not env_name or env_name not in os.environ:
                raise SystemExit("Parametro o variabile d'ambiente non autorizzati")
            raw = os.environ[env_name]
            try:
                kind = definitions[name]
                private_params[name] = (
                    int(raw) if kind in {"Int32", "Int64", "UInt32", "UInt64"}
                    else float(raw) if kind == "Float64" else raw
                )
            except ValueError:
                raise SystemExit("Tipo di parametro non valido") from None
        result = runtime.run("", template_id=args.template, private_params=private_params)
    else:
        result = runtime.run(args.question)

    print("\nSQL candidata:\n", result.get("candidate_sql"))
    print("\nRisultato:\n", result.get("actual_result"))
    print("\nStato:\n", result.get("final_status"))
    print("\nRun ID:\n", result.get("run_id"))


if __name__ == "__main__":
    main()