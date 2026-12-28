"""Kurze Korrekturhinweise aus dem Werkzeugschema, ohne eingegebene Werte."""
from __future__ import annotations

import json
import math
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ValidationError

MAX_ERROR_CHARS = 4000
SHOWN_ERRORS = 5
_PART_CHARS = 200


def _field(root: dict, loc: tuple) -> tuple[dict, str]:
    """Pfad aus Pydantic durch Modelle, Varianten und Listen verfolgen."""
    node = root
    keys = []
    for part in loc:
        mapping = node.get("discriminator", {}).get("mapping", {})
        if part not in mapping:
            keys.append(str(part))
        if part in mapping:
            node = {"$ref": mapping[part]}
        elif isinstance(part, int):
            node = node.get("items", {})
        else:
            node = node.get("properties", {}).get(part, {})
        node = next((v for v in node.get("anyOf", []) if v.get("type") != "null"), node)
        if "$ref" in node:
            node = root.get("$defs", {}).get(node["$ref"].split("/")[-1], {})
    return node, ".".join(keys)[:_PART_CHARS] or "arguments"


# Beispiele kommen aus dem Werkzeugvertrag, nie aus abgewiesenen Eingaben.
_EXAMPLES = {
    "name_or_smiles": "CCO", "substance": "acetic acid",
    "analysis": {"method": "density", "mass_g": 2, "volume_ml": 1},
    "spectrum_type": "ir", "peaks": [{"position": 1700}],
    "lanes": [{"name": "A"}], "structures": ["CCO", "CCN"],
    "reactants": ["CCO"], "products": ["CC=O"], "substrates": ["CBr", "[OH-]"],
    "concentrations": [1, 2, 3], "signals": [2, 4, 6], "pka_values": [4.76],
}


def _array_example(field: dict) -> list | None:
    count = field.get("minItems", 1)
    item = field.get("items", {})
    if item.get("type") == "array":
        row = _array_example(item)
        return [row] * count if row is not None else None
    if item.get("type") == "string":
        return ["A"] * count
    if item.get("type") not in ("number", "integer"):
        return None
    return [min(i + 1, item.get("maximum", i + 1)) for i in range(count)]


def _hint(schema: dict, err: dict) -> str:
    field, path = _field(schema, err["loc"])
    kind = err["type"]
    example_key = ".".join(map(str, err["loc"]))
    if kind == "extra_forbidden":
        return f"{path}: Unexpected field. Remove it."
    choices = field.get("enum", [])
    if path == "spectrum_type":
        from chempane.spectrum import SPECTRUM_TYPES

        choices = list(SPECTRUM_TYPES)
    if "discriminator" in field:
        tag = field["discriminator"]
        path += "." + tag["propertyName"]
        choices = list(tag["mapping"])
    if "const" in field:
        choices = [field["const"]]
    if choices:
        allowed = "one of " + ", ".join(map(str, choices))
        example = choices[0]
    else:
        allowed = field.get("type", "a value matching the tool schema")
        example = {"boolean": True, "integer": 1, "number": 1}.get(allowed)
        if allowed == "array":
            example = _array_example(field)
        if allowed == "string" and err["loc"] and isinstance(err["loc"][-1], int):
            parent = _EXAMPLES.get(example_key.rpartition(".")[0])
            if isinstance(parent, list) and parent:
                example = parent[min(err["loc"][-1], len(parent) - 1)]
        for key, op in (("minimum", ">="), ("maximum", "<="), ("exclusiveMinimum", ">"), ("exclusiveMaximum", "<")):
            if key in field:
                allowed += f" {op} {field[key]}"
    if "minItems" in field or "maxItems" in field:
        limits = []
        if "minItems" in field:
            limits.append(f"at least {field['minItems']} items")
        if "maxItems" in field:
            limits.append(f"at most {field['maxItems']} items")
        allowed += " with " + " and ".join(limits)
    required = "Field required. " if kind in ("missing", "union_tag_not_found") else ""
    hint = f"{path}: {required}Expected {allowed}."
    example = _EXAMPLES.get(example_key, example)
    if example is not None:
        hint += f" Example: {json.dumps(example)}."
    return hint


def summarise(tool: str, exc: ValidationError, schema: dict) -> str:
    """Nur Schemaangaben verwenden. Auch der Meldungstext kann Eingaben enthalten."""
    errors = exc.errors(include_url=False, include_input=False, include_context=False)
    lines = [f"Error executing tool {tool}: {len(errors)} validation error{'s' if len(errors) != 1 else ''}."]
    lines.extend("- " + _hint(schema, err) for err in errors[:SHOWN_ERRORS])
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
            if isinstance(cause, ValidationError):
                raise ToolError(summarise(name, cause, self._tool_input_schema(name) or {})) from cause
            raise
