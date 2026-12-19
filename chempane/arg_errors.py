"""Übergroße Argumentfehler kürzen, bevor sie das Modell erreichen.

Das MCP-Paket reicht bei falschen Argumenten den vollen Pydantic-Text durch. Bei einer
Matrix mit 1200 falschen Werten waren das 259.460 Zeichen in einer Antwort (Belastungstest
18.12.2026). Kleine Fehler behalten ihren Wortlaut; erst über MAX_ERROR_CHARS bleiben die
ersten Fundstellen und die Gesamtzahl.
"""
from __future__ import annotations

import math
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ValidationError

MAX_ERROR_CHARS = 4000
SHOWN_ERRORS = 5
_PART_CHARS = 200


def summarise(tool: str, exc: ValidationError) -> str:
    """Erste Fundstellen mit Meldung, dann die Zahl der übrigen."""
    errors = exc.errors(include_url=False, include_input=False, include_context=False)
    lines = [f"Error executing tool {tool}: {len(errors)} validation errors in the arguments. First {SHOWN_ERRORS}:"]
    for err in errors[:SHOWN_ERRORS]:
        loc = ".".join(str(part) for part in err["loc"])[:_PART_CHARS]
        lines.append(f"- {loc}: {str(err['msg'])[:_PART_CHARS]}")
    rest = len(errors) - SHOWN_ERRORS
    if rest > 0:
        lines.append(f"{rest} more are not listed. Correct the arguments and call the tool again.")
    return "\n".join(lines)[:MAX_ERROR_CHARS]


def non_finite(value: Any, path: str = "") -> str | None:
    """Pfad der ersten Zahl, die NaN oder unendlich ist — sonst None.

    JSON kennt beides nicht, Pythons Parser liest `NaN` und `Infinity` trotzdem, und `1e999`
    wird zu unendlich. Die Rechenkerne antworteten darauf mit "pH = nan" (Prüfung 19.12.2026).
    """
    if isinstance(value, float):
        return None if math.isfinite(value) else path
    if isinstance(value, BaseModel):
        value = dict(value)  # Untermodelle wie SpectrumPeak bleiben in MCP nach dem Parsen erhalten.
    if isinstance(value, dict):
        for key, item in value.items():
            found = non_finite(item, f"{path}.{key}" if path else str(key))
            if found is not None:
                return found
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            found = non_finite(item, f"{path}[{index}]")
            if found is not None:
                return found
    return None


def check_finite(arguments: dict[str, Any], *, prefix: str = "") -> None:
    """Reject non-finite numeric arguments without interpreting text fields as numbers."""
    where = non_finite(arguments)
    if where is not None:
        raise ToolError(
            f"{prefix}{where[:_PART_CHARS]} is not a finite number "
            "(NaN or infinity). Give a real value."
        )


class BoundedErrorServer(MCPServer):
    """MCPServer, dessen Argumentfehler höchstens MAX_ERROR_CHARS lang werden
    und der Zahlen ablehnt, mit denen sich nicht rechnen lässt."""

    async def call_tool(self, name: str, arguments: dict[str, Any], context: Any = None) -> Any:
        check_finite(arguments, prefix=f"Error executing tool {name}: ")
        try:
            return await super().call_tool(name, arguments, context)
        except ToolError as exc:
            cause = exc.__cause__
            if isinstance(cause, ValidationError) and len(str(exc)) > MAX_ERROR_CHARS:
                raise ToolError(summarise(name, cause)) from cause
            raise
