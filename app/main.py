"""CLI per richieste locali o template remoti."""

import argparse
import os
from dotenv import load_dotenv
from app.config import load_constraints
from app.export import CSVOutput, collection_dir
from app.requests import resolve_parameters
from app.runtime import ControlledSQLRuntime


def bindings(items):
    result = {}
    for item in items:
        name, sep, value = item.partition("=")
        if not sep or not name or name in result:
            raise ValueError("Usare NOME=VALORE una sola volta per parametro")
        result[name] = value
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("question", nargs="?", default="")
    p.add_argument("--provider")
    p.add_argument("--model")
    p.add_argument("--profile", choices=["negozio_local", "energia_remote"])
    p.add_argument("--backend", choices=["direct", "mcp"])
    p.add_argument("--template")
    p.add_argument("--param", action="append", default=[], metavar="NAME=VALUE")
    p.add_argument("--param-env", action="append", default=[], metavar="NAME=ENV_VAR")
    p.add_argument("--session-id")
    args = p.parse_args()
    load_dotenv()
    config = load_constraints(profile=args.profile, backend=args.backend)
    model = args.model or os.getenv("DEFAULT_MODEL")
    if not model:
        raise SystemExit("Configurare DEFAULT_MODEL")
    output = CSVOutput(collection_dir(config["observability"]["output_dir"], args.session_id))
    runtime = ControlledSQLRuntime(
        config, args.provider or os.getenv("DEFAULT_PROVIDER", "openai"), model, output=output
    )
    try:
        parameters = resolve_parameters(bindings(args.param), bindings(args.param_env))
        result = runtime.run(args.question, template_id=args.template, parameters=parameters or None)
        print("SQL :", result.get("candidate_sql"))
        print("Risultato :", result.get("actual_result"))
        print("Stato :", result["final_status"])
        print("Run ID :", result["run_id"])
        print("Audit e QoS :", output.directory)
        if result.get("error_message"):
            print("Errore :", result["error_message"])
    except Exception as exc:
        raise SystemExit(output.redactor.text(str(exc))) from None


if __name__ == "__main__":
    main()
