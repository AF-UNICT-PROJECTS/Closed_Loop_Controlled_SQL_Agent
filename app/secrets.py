"""Rimuove soltanto credenziali configurate e campi di autenticazione."""

from __future__ import annotations

import json
import os
import re
from urllib.parse import quote

# MASK : Definisce la stringa costante "[CREDENZIALE_RIMOSSA]" che andrà fisicamente a sostituire i dati sensibili.
MASK = "[CREDENZIALE_RIMOSSA]"
# _SECRET_KEY : È un'espressione regolare precompilata, case-insensitive (re.I)
# , progettata per intercettare i nomi dei campi più comuni usati per l'autenticazione, come "password", "api_key", "access_token" o "authorization".
_SECRET_KEY = re.compile(
    r"(?:password|passwd|pwd|api[_-]?key|access[_-]?token|refresh[_-]?token|authorization)$",
    re.I,
)


class SecretRedactor:

	# Questo metodo costruisce l'inventario dei segreti da cercare e distruggere.

	# 	* Riceve una lista opzionale di valori noti e ad essa aggiunge automaticamente i valori estratti dalle variabili d'ambiente 
	# 	(tramite `os.environ`) che finiscono con `_PASSWORD`, `_API_KEY`, `_TOKEN` 
	# 	o che si chiamano esattamente `CLICKHOUSE_USER` o `ENERGIA_DB_USER`.

	# 	* Per ogni segreto individuato, genera tre varianti per intercettarlo in ogni contesto : la stringa in chiaro
	# 	, la versione URL-encoded (per intercettare le password nelle stringhe di connessione HTTP) 
	# 	e la versione JSON-encoded (per intercettarlo nei payload API).

	# 	* Infine, ordina questo elenco per lunghezza decrescente (`reverse=True`). È un trucco fondamentale : 
	# 	se una password è "admin123" e un'altra è "admin", sostituendo prima le stringhe più lunghe si evita di oscurare 
	# 	solo metà della password maggiore.

    def __init__(self, values=()):
        known = list(values)
        for name, value in os.environ.items():
            if name.endswith(("_PASSWORD", "_API_KEY", "_TOKEN")) or name in {
                "CLICKHOUSE_USER",
                "ENERGIA_DB_USER",
            }:
                known.append(value)
        variants = set()
        for value in known:
            if value:
                text = str(value)
                variants.update((text, quote(text, safe=""), json.dumps(text, ensure_ascii=False)[1:-1]))
        self.values = sorted(variants, key=len, reverse=True)

    # Bonifica del Testo Libero (Metodo `text`)

    # Questo metodo pulisce stringhe di testo generiche o log di errore non strutturati tramite quattro passaggi :

    # 	* URL : Cerca pattern come `http://utente:password@host` 
    # 	e rimuove la parte delle credenziali lasciando `http://[CREDENZIALE_RIMOSSA]@host`.

    # 	* Header HTTP : Intercetta le firme di autenticazione classiche ("Bearer token..." o "Basic token...") 
    # 	e le sostituisce con il token mascherato.

    # 	* Coppie Chiave/Valore : Usa una regex complessa per trovare assegnazioni (con `=` o `:`) 
    # 	verso chiavi note come "password" o "username", neutralizzando il valore che le segue (sia esso tra virgolette, apici o libero).

    # 	* Forza Bruta sui Segreti Noti : Itera su tutte le varianti dei segreti calcolate nell'`__init__`. Se il segreto 
    # 	è molto corto (meno di 4 caratteri), usa i confini di parola (`(?<!\w)` e `(?!\w)`) 
    # 	per sostituirlo solo se compare come entità isolata, evitando di distruggere parole comuni che contengono casualmente quelle 3 lettere. 
    # 	Se è più lungo di 4 caratteri, esegue un brutale `text.replace`.

    def text(self, text: str) -> str:
        # URL con autenticazione, header e coppie chiave/valore negli errori.
        text = re.sub(r"(https?://)[^\s/@]+(?::[^\s/@]*)?@", r"\1" + MASK + "@", text, flags=re.I)
        text = re.sub(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9+/_.=:-]+", lambda m: m[1] + " " + MASK, text)
        text = re.sub(
            r"""(?ix)\b(password|passwd|pwd|api[_-]?key|access[_-]?token|authorization|username)\s*[:=]\s*(?:"[^"]*"|'[^']*'|[^\s,;]+)""",
            lambda m: m[1] + "=" + MASK,
            text,
        )
        for value in self.values:
            # I valori brevi vengono oscurati come token, non dentro altre parole.
            text = (
                re.sub(r"(?<!\w)" + re.escape(value) + r"(?!\w)", lambda _: MASK, text)
                if len(value) < 4
                else text.replace(value, MASK)
            )
        return text

    # Bonifica di Dati Strutturati (Metodo `clean`)

    # È una funzione ricorsiva intelligente che capisce il tipo di dato in ingresso :

    # 	* Se riceve una stringa pura, chiama semplicemente il metodo `text(value)` appena visto.

    # 	* Se riceve un dizionario (JSON), controlla ogni chiave : se il nome della chiave combacia con l'elenco dei campi sensibili (`_SECRET_KEY`)
    # 	, ne censura direttamente il valore. Altrimenti, applica se stessa (`self.clean(v)`) per ispezionare eventuali dizionari annidati.

    # 	* Se riceve una lista o una tupla, applica se stessa a ogni singolo elemento contenuto.

    def clean(self, value):
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            return {
                str(k): MASK if _SECRET_KEY.fullmatch(str(k)) else self.clean(v) for k, v in value.items()
            }
        if isinstance(value, (list, tuple)):
            return [self.clean(v) for v in value]
        return value


def exception_leaves(error):
    """MCP/asyncio possono racchiudere gli errori di rete in un ExceptionGroup."""
    children = getattr(error, "exceptions", ())
    if children:
        return [leaf for child in children for leaf in exception_leaves(child)]
    return [error]
