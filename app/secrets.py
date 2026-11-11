"""Rimuove soltanto credenziali configurate e campi di autenticazione."""

from __future__ import annotations

import json
import os
import re
from urllib.parse import quote

MASK = "[CREDENZIALE_RIMOSSA]"
_SECRET_KEY = re.compile(
    r"(?:password|passwd|pwd|api[_-]?key|access[_-]?token|refresh[_-]?token|authorization)$",
    re.I,
)


class SecretRedactor:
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
