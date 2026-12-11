"""Der gehostete Server liefert genau das aus, was er heute ausliefert.

Der Remote-Konnektor (`chempane.remote`) steht in einem öffentlichen Verzeichnis
und wird dort geprüft: eine Werkzeugliste, ein Schema, ein Panel. Er teilt sich
aber Code mit dem lokalen Server (`_projection_views`, `_view_drawing`, das
Panel-Bundle). Eine neue Ansicht oder ein neues Werkzeug im lokalen Server darf
deshalb nicht still beim nächsten Ausrollen mitgehen.

Dieser Test friert den Auslieferungsstand ohne gesetzten Schalter ein:

* die vollständige Werkzeugliste (Name, Titel, Annotationen, Beschreibung,
  Eingabe- und Ausgabeschema, `_meta`) als Snapshot,
* das Verhalten an den Nahtstellen zum lokalen Code: welche Ansichten das
  Panel angeboten bekommt und wie eine unbekannte Ansicht abgelehnt wird.

Bewusst neu segnen (Diff ansehen — das ändert einen öffentlichen Eintrag):

    UPDATE_REMOTESNAP=1 uv run pytest tests/test_remote_freeze.py
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from chempane.remote import create_remote_server

SNAPSHOT = Path(__file__).parent / "__snapshots__" / "remote" / "tools.json"

UPDATE_HINT = (
    "Bewusst neu segnen mit:  UPDATE_REMOTESNAP=1 uv run pytest "
    "tests/test_remote_freeze.py   (Diff vorher ansehen!)"
)

# Die vier Ansichten des gehosteten Werkzeugs am Tag des Einfrierens.
FROZEN_VIEWS = ("all_h", "fischer", "haworth", "chair")

GLUCOSE = "OC[C@H]1OC(O)[C@H](O)[C@@H](O)[C@@H]1O"


@pytest.fixture(autouse=True)
def _schalter_ungesetzt(monkeypatch):
    """Der Auslieferungsstand ist der ohne Schalter — egal, was die Umgebung trägt."""
    for key in list(os.environ):
        if key.startswith(("CHEMPANE_REMOTE_TOOLS", "CHEMDRAW_REMOTE_TOOLS")):
            monkeypatch.delenv(key)


def _tool_list() -> list[dict]:
    tools = asyncio.run(create_remote_server().list_tools())
    return [
        {
            "name": tool.name,
            "title": tool.title,
            "annotations": (
                tool.annotations.model_dump(mode="json", by_alias=True, exclude_none=True)
                if tool.annotations
                else None
            ),
            "description": tool.description or "",
            "inputSchema": tool.input_schema,
            "outputSchema": tool.output_schema,
            "_meta": tool.meta,
        }
        for tool in tools
    ]


def _serialize(tools: list[dict]) -> str:
    return json.dumps(tools, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _call(arguments: dict) -> dict:
    result = asyncio.run(create_remote_server().call_tool("generate_molecule", arguments))
    assert not result.is_error
    return result.structured_content


def test_werkzeugliste_ist_eingefroren():
    """Ein Werkzeug, Zeichen für Zeichen wie am Tag des Einfrierens."""
    actual = _serialize(_tool_list())
    if os.environ.get("UPDATE_REMOTESNAP") == "1":
        SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT.write_text(actual, encoding="utf-8")
    assert SNAPSHOT.is_file(), f"Kein Snapshot ({SNAPSHOT}).\n{UPDATE_HINT}"
    assert actual == SNAPSHOT.read_text(encoding="utf-8"), (
        "Die Werkzeugliste des gehosteten Servers weicht vom eingefrorenen Stand ab. "
        f"Das ändert einen öffentlichen Verzeichniseintrag.\n{UPDATE_HINT}"
    )


def test_genau_ein_werkzeug():
    assert [t["name"] for t in _tool_list()] == ["generate_molecule"]


def test_ansicht_im_schema_ist_freitext_mit_den_vier_namen():
    """Die Beschreibung nennt die Ansichten; eine fünfte käme nur mit Absicht dazu."""
    tool = _tool_list()[0]
    line = next(ln for ln in tool["description"].splitlines() if ln.strip().startswith("view:"))
    for view in FROZEN_VIEWS:
        assert f'"{view}"' in line
    assert line.count('"') == 2 * len(FROZEN_VIEWS), line


@pytest.mark.parametrize(
    "smiles,expected",
    [
        # Butan: keine Projektion, nur „All H“ — hier würde eine neue Ansicht zuerst auffallen.
        ("CCCC", ["all_h"]),
        ("CC(=O)Oc1ccccc1C(=O)O", ["all_h"]),
        # Ein Zucker bekommt alle drei Projektionen.
        (GLUCOSE, ["all_h", "fischer", "haworth", "chair"]),
    ],
)
def test_angebotene_ansichten_bleiben_die_vier(smiles, expected):
    """`views` steuert die Knöpfe im Panel; jeder Knopf ruft das Werkzeug mit `view=`."""
    payload = _call({"name_or_smiles": smiles})
    assert payload["views"] == expected
    assert set(payload["views"]) <= set(FROZEN_VIEWS)


def test_jede_angebotene_ansicht_ist_abrufbar():
    """Kein Knopf ohne Antwort: was `views` nennt, zeichnet der Server auch."""
    for view in _call({"name_or_smiles": GLUCOSE})["views"]:
        payload = _call({"name_or_smiles": GLUCOSE, "view": view})
        assert payload["initialView"] == view
        assert "<svg" in payload["viewSvg"]


@pytest.mark.parametrize("view", ["newman", "sawhorse", "3d"])
def test_unbekannte_ansicht_wird_mit_den_vier_namen_abgelehnt(view):
    with pytest.raises(ToolError) as exc:
        asyncio.run(
            create_remote_server().call_tool("generate_molecule", {"name_or_smiles": "CCCC", "view": view})
        )
    assert f"Unknown view '{view}' — use all_h, fischer, haworth or chair." in str(exc.value)


def test_ergebnis_traegt_nur_die_bekannten_felder():
    """Ein neues Feld im geteilten Payload erscheint hier als Diff, nicht still im Panel."""
    payload = _call({"name_or_smiles": "CCCC"})
    schema_fields = set(_tool_list()[0]["outputSchema"]["properties"])
    assert set(payload) <= schema_fields


def test_beschreibung_haengt_nicht_an_der_python_version():
    """3.11/3.12 behalten die Docstring-Einrückung, 3.13 entfernt sie beim Kompilieren.

    Der Snapshot oben vergleicht nur unter dem laufenden Interpreter. Hier wird
    der Docstring so eingerückt, wie ihn 3.11 liefert — die Beschreibung muss
    trotzdem die eingefrorene sein.
    """
    from chempane import remote

    frozen = json.loads(SNAPSHOT.read_text(encoding="utf-8"))[0]["description"]

    def wie_311():
        pass

    wie_311.__doc__ = "\n".join(
        (("    " + line) if line and i else line) for i, line in enumerate(frozen.split("\n"))
    )
    assert wie_311.__doc__ != frozen
    assert remote._tool_description(wie_311) == frozen
    assert remote._tool_description(remote.remote_generate_molecule) == frozen
