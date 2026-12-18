"""Übergroße Argumentfehler kürzen, bevor sie das Modell erreichen.

Das MCP-Paket reicht bei falschen Argumenten den vollen Pydantic-Text durch. Bei einer
Matrix mit 1200 falschen Werten waren das 259.460 Zeichen in einer Antwort (Belastungstest
18.12.2026). Kleine Fehler behalten ihren Wortlaut; erst über MAX_ERROR_CHARS bleiben die
ersten Fundstellen und die Gesamtzahl.
"""
from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ValidationError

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


class BoundedErrorServer(MCPServer):
    """MCPServer, dessen Argumentfehler höchstens MAX_ERROR_CHARS lang werden."""

    async def call_tool(self, name: str, arguments: dict[str, Any], context: Any = None) -> Any:
        try:
            return await super().call_tool(name, arguments, context)
        except ToolError as exc:
            cause = exc.__cause__
            if isinstance(cause, ValidationError) and len(str(exc)) > MAX_ERROR_CHARS:
                raise ToolError(summarise(name, cause)) from cause
            raise
