"""Argumentfehler bleiben lesbar und klein, auch bei Hunderten falscher Felder.

Befund aus dem Belastungstest vom 18.12.2026: 1200 falsche Matrixwerte ergaben eine
Fehlermeldung mit 259.460 Zeichen, 600 Zusatzfelder eine mit 120.669.
"""
import asyncio

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from chempane.arg_errors import MAX_ERROR_CHARS
from chempane.remote import create_remote_server
from chempane.server import create_server

MATRIX = {
    "method": "uv_multicomponent",
    "epsilon_l_mol_cm": [["x"] * 12] * 100,
    "absorbances": [1] * 100,
    "path_cm": 1,
}
ZUSATZFELDER = {"method": "density", "mass_g": 2, "volume_ml": 1, **{f"field{i}": 0 for i in range(600)}}


@pytest.fixture(scope="module", params=["hosted", "local"])
def server(request):
    return create_remote_server(("all",)) if request.param == "hosted" else create_server("pharma")


def _error(server, analysis) -> str:
    with pytest.raises(ToolError) as caught:
        asyncio.run(server.call_tool("calculate_lab", {"analysis": analysis}))
    return str(caught.value)


@pytest.mark.parametrize(("analysis", "count"), [(MATRIX, 1200), (ZUSATZFELDER, 600)], ids=["matrix", "zusatzfelder"])
def test_many_argument_errors_are_summarised(server, analysis, count):
    text = _error(server, analysis)
    assert len(text) <= MAX_ERROR_CHARS
    assert text.startswith("Error executing tool calculate_lab: ")
    assert f"{count} validation errors" in text
    assert f"{count - 5} more" in text
    # Die ersten Fundstellen bleiben benannt, damit das Modell korrigieren kann.
    assert ("epsilon_l_mol_cm.0.0" in text) or ("field0" in text)
    assert "errors.pydantic.dev" not in text


def test_summary_keeps_the_validation_error_as_cause(server):
    with pytest.raises(ToolError) as caught:
        asyncio.run(server.call_tool("calculate_lab", {"analysis": MATRIX}))
    assert len(caught.value.__cause__.errors()) == 1200


def test_few_argument_errors_keep_their_wording(server):
    text = _error(server, {"method": "density", "mass_g": 2})
    assert "volume_ml" in text
    assert "Field required" in text
    assert "more" not in text


def test_one_oversized_value_is_cut(server):
    text = _error(server, {"method": "density", "mass_g": "9" * 50_000, "volume_ml": 1})
    assert len(text) <= MAX_ERROR_CHARS
    assert "mass_g" in text


def test_http_body_of_an_argument_error_stays_small():
    """Die echte Leitung: der HTTP-Antwortkörper des gehosteten Servers."""
    from starlette.testclient import TestClient

    from chempane import remote
    from chempane.remote import RemoteConfig, create_remote_app

    app = create_remote_app(RemoteConfig(tools=remote.REMOTE_TOOL_NAMES, rate_limit_requests=10_000))
    with TestClient(app) as client:
        antwort = client.post(
            "/mcp",
            headers={"Accept": "application/json, text/event-stream", "Content-Type": "application/json"},
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                  "params": {"name": "calculate_lab", "arguments": {"analysis": MATRIX}}},
        )
    assert antwort.status_code == 200
    result = antwort.json()["result"]
    assert result["isError"] is True
    assert len(antwort.text) < MAX_ERROR_CHARS + 500
    assert "1200 validation errors" in result["content"][0]["text"]


@pytest.mark.parametrize("arguments, expected", [
    ({"method": "density", "mass_g": 2}, ["volume_ml", "number", "1"]),
    ({"method": "PRIVATE_VALUE"}, ["analysis.method", "density", "direct_titration"]),
    ({}, ["analysis.method", "density", "direct_titration"]),
])
def test_actionable_lab_fields(server, arguments, expected):
    text = _error(server, arguments)
    assert "Example" in text
    assert all(part in text for part in expected)
    assert "PRIVATE_VALUE" not in text and "pydantic" not in text


@pytest.mark.parametrize("server_factory", [lambda: create_server("mvp"), lambda: create_remote_server(("all",))])
def test_missing_and_enum_errors_show_a_safe_example(server_factory):
    instance = server_factory()
    for name, args, expected in [
        ("generate_molecule", {}, ["name_or_smiles", "CCO"]),
        ("generate_mechanism", {"reaction_type": "PRIVATE_VALUE", "substrates": []}, ["reaction_type", "sn2", "e2"]),
    ]:
        with pytest.raises(ToolError) as caught:
            asyncio.run(instance.call_tool(name, args))
        text = str(caught.value)
        assert all(part in text for part in expected)
        assert "Example" in text and "PRIVATE_VALUE" not in text and "pydantic" not in text


def test_http_validation_does_not_log_values(caplog):
    import logging

    from starlette.testclient import TestClient

    from chempane import remote

    caplog.set_level(logging.INFO)
    with TestClient(remote.create_remote_app(remote.RemoteConfig(tools=remote.REMOTE_TOOL_NAMES))) as client:
        response = client.post(
            "/mcp", headers={"Accept": "application/json, text/event-stream"},
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                  "params": {"name": "calculate_lab", "arguments": {"analysis": {"method": "PRIVATE_VALUE"}}}},
        )
    assert "PRIVATE_VALUE" not in caplog.text
    assert "PRIVATE_VALUE" not in response.text
    assert "Example" in response.text


def test_required_structured_values_have_usable_examples():
    server = create_remote_server(("all",))
    for name, parts in [
        ("calculate_lab", ['"method": "density"', '"mass_g"', '"volume_ml"']),
        ("generate_spectrum", ['"ir"', '[{"position":']),
        ("compare_molecules", ['["CCO", "CCN"]']),
    ]:
        with pytest.raises(ToolError) as caught:
            asyncio.run(server.call_tool(name, {}))
        assert all(part in str(caught.value) for part in parts), str(caught.value)


def test_variant_label_is_not_a_json_key(server):
    text = _error(server, {"method": "density", "mass_g": 2})
    assert "analysis.volume_ml" in text
    assert "analysis.density.volume_ml" not in text


@pytest.mark.parametrize("analysis,field,bounds", [
    ({"method": "arrhenius", "temperature_k": [300], "rate_constants": [1]}, "temperature_k", (2, 200)),
    ({"method": "control_chart", "values": [1] * 150, "target": 0, "control_sd": 1}, "values", (1, 100)),
])
def test_length_errors_include_allowed_range_and_fitting_example(server, analysis, field, bounds):
    import json

    line = next(s for s in _error(server, analysis).splitlines() if f"analysis.{field}:" in s)
    assert f"at least {bounds[0]} items" in line
    assert f"at most {bounds[1]} items" in line
    assert bounds[0] <= len(json.loads(line.split("Example: ")[1].removesuffix("."))) <= bounds[1]


def test_examples_match_their_field_schemas():
    import json

    from jsonschema import Draft202012Validator

    from chempane.arg_errors import _hint

    def walk(node, loc=(), check=True):
        if loc and check:
            yield loc, node
        if "$ref" in node:
            node = schema["$defs"][node["$ref"].split("/")[-1]]
        for k, v in node.get("properties", {}).items():
            yield from walk(v, (*loc, k))
        for tag, ref in node.get("discriminator", {}).get("mapping", {}).items():
            yield from walk({"$ref": ref}, (*loc, tag))
        for alt in node.get("anyOf", []):
            if alt.get("type") != "null":
                yield from walk(alt, loc, check=False)  # Beispiel muss eine Variante erfüllen.
        if node.get("items"):
            yield from walk(node["items"], (*loc, 0))

    invalid = []
    for instance in (create_remote_server(("all",)), create_server("full")):
        for tool in asyncio.run(instance.list_tools()):
            schema = instance._tool_input_schema(tool.name) or {}
            for loc, node in walk(schema):
                line = _hint(schema, {"loc": loc, "type": "missing"})
                if " Example: " not in line:
                    continue
                value = json.loads(line.split(" Example: ")[1].removesuffix("."))
                validator = Draft202012Validator({"$defs": schema.get("$defs", {}), **node})
                if not validator.is_valid(value) or (loc[0] in ("structures", "substrates") and value == "text"):
                    invalid.append((tool.name, line))
    assert not invalid, invalid
