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
