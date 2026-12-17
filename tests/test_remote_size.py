"""Größendeckel des gehosteten generate_molecule (11.12.2026).

Claude Desktop zeigt kein Panel mehr, sobald ein Werkzeugergebnis rund 150.000 Zeichen
überschreitet, und das Ergebnis reist zweimal (structuredContent + JSON im Textblock).
Gehostet gibt es kein load_panel_part, also muss ein Stück reichen: jedes Ergebnis des
gehosteten generate_molecule bleibt auf der Leitung unter 120.000 Zeichen — in beiden
Betriebsarten, für alle Ansichten bis zu den Eingabegrenzen (500 Zeichen, 200 Schweratome).

Gemessen wird die echte Leitung: der HTTP-Antwortkörper des Servers (TestClient) und
zusätzlich das ganze Ergebnis als ASCII-maskiertes JSON (die längste Form, die ein Host
wählen kann). Was nicht passt, wird stufenweise und sichtbar verkleinert (`remote_budget`),
zuletzt mit einer Meldung abgelehnt — nie still gekürzt, nie ein leeres Panel.
"""

from __future__ import annotations

import asyncio
import json
import os
import re

import pytest
from lxml import etree
from starlette.testclient import TestClient

from chempane import remote, remote_budget
from chempane.remote import RemoteConfig, create_remote_app, create_remote_server

GESAMT_MAX = 120_000
ABGELEHNT = "too large to draw here"

ASPIRIN = "CC(=O)Oc1ccccc1C(=O)O"
GLUCOSE = "OC[C@H]1OC(O)[C@H](O)[C@@H](O)[C@@H]1O"
ATORVASTATIN = "CC(C)c1c(C(=O)Nc2ccccc2)c(-c2ccccc2)c(-c2ccc(F)cc2)n1CC[C@@H](O)C[C@@H](O)CC(=O)O"
VANCOMYCIN = (
    "C[C@H]1[C@H]([C@@](C[C@@H](O1)O[C@@H]2[C@H]([C@@H]([C@H](O[C@H]2OC3=C4C=C5C=C3OC6=C(C=C(C=C6)"
    "[C@H]([C@H](C(=O)N[C@H](C(=O)N[C@H]5C(=O)N[C@@H]7C8=CC(=C(C=C8)O)C9=C(C=C(C=C9O)O)[C@H](NC(=O)"
    "[C@H]([C@@H](C1=CC(=C(O4)C=C1)Cl)O)NC7=O)C(=O)O)CC(=O)N)NC(=O)[C@@H](CC(C)C)NC)O)Cl)CO)O)O)(C)N)O"
)
_BREIT = "ÄWMÖ€‡ŴŊΩЖ" * 12

# Reihe von klein bis an die Eingabegrenzen. (SMILES, Ansichten, Zusatzargumente)
SERIE = {
    "Aspirin": (ASPIRIN, ("", "all_h"), {}),
    "Glucose": (GLUCOSE, ("", "all_h", "fischer", "haworth", "chair"), {}),
    "Atorvastatin": (ATORVASTATIN, ("", "all_h"), {}),
    "Vancomycin": (VANCOMYCIN, ("", "all_h"), {}),
    "Vancomycin, Stereo-Deskriptoren, presentation, breites Label": (
        VANCOMYCIN, ("", "all_h"), {"annotate_stereo": True, "render_style": "presentation", "label": _BREIT[:120]}),
    "Alkan, 200 Schweratome": ("C" * 200, ("", "all_h"), {}),
    "Naphthaline, 200 Schweratome": ("c1ccc2ccccc2c1" * 20, ("", "all_h"), {}),
    "Heteroatome, 200 Schweratome": ("OC(N)" * 66 + "OC", ("", "all_h"), {}),
    "Ladungen, 496 Zeichen": ("C([NH3+])C([O-])" * 31, ("", "all_h"), {}),
    "Isotope, 495 Zeichen, 120-Zeichen-Label": (
        "OC(Cl)C(Br)C(I)" + "[13CH2]" * 68 + "[2H]", ("", "all_h"), {"label": _BREIT[:120]}),
}
# Alltag: diese Fälle zeigen das volle Panel (alle Zeichnungen und Atomlisten, kein Hinweis).
# Vancomycin mit All H (177 Atome) passt nur ohne Atomliste — der Fall steht in der Tabelle des Berichts.
ALLTAG_VOLL = {"Aspirin", "Glucose", "Atorvastatin", "Vancomycin"}
ALLTAG_AUSNAHMEN = {("Vancomycin", "all_h")}


@pytest.fixture(autouse=True)
def _schalter_aus_der_umgebung_entfernt(monkeypatch):
    for key in list(os.environ):
        if key.startswith(("CHEMPANE_REMOTE_TOOLS", "CHEMDRAW_REMOTE_TOOLS")):
            monkeypatch.delenv(key)


_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


@pytest.fixture(scope="module")
def clients():
    """Je Betriebsart ein echter HTTP-Server (ohne Schalter = der ausgelieferte)."""
    apps = {
        "ohne Schalter": create_remote_app(RemoteConfig(rate_limit_requests=10_000)),
        "all": create_remote_app(RemoteConfig(tools=remote.REMOTE_TOOL_NAMES, rate_limit_requests=10_000)),
    }
    with TestClient(apps["ohne Schalter"]) as ohne, TestClient(apps["all"]) as alle:
        yield {"ohne Schalter": ohne, "all": alle}


def _rufen(client, arguments: dict) -> tuple[int, dict]:
    antwort = client.post("/mcp", headers=_HEADERS, json={
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "generate_molecule", "arguments": arguments}})
    assert antwort.status_code == 200, antwort.text[:300]
    return len(antwort.text), antwort.json()["result"]


def _ascii_laenge(result: dict) -> int:
    return len(json.dumps(result))


FAELLE = [
    (name, view, modus)
    for name, (_, views, _) in SERIE.items()
    for view in views
    for modus in ("ohne Schalter", "all")
]


@pytest.mark.parametrize(("name", "view", "modus"), FAELLE)
def test_jedes_ergebnis_passt_auf_die_leitung(clients, name, view, modus):
    smiles, _, extra = SERIE[name]
    args = {"name_or_smiles": smiles, **extra}
    if view:
        args["view"] = view
    koerper, result = _rufen(clients[modus], args)
    groesse = max(koerper, _ascii_laenge(result))
    assert groesse <= GESAMT_MAX, f"{name} / {view or '2D'} ({modus}): {groesse:,} Zeichen (Deckel {GESAMT_MAX:,})"
    text = result["content"][0]["text"]
    if result.get("isError"):
        assert name not in ALLTAG_VOLL, f"{name} / {view or '2D'}: abgelehnt ({text[:200]})"
        assert ABGELEHNT in text and "locally" in text, text
        return
    data = result["structuredContent"]
    # Beide Kopien tragen dasselbe: das Panel fällt auf den Textblock zurück, wenn ein Host
    # structuredContent verwirft (ui/src/utils/toolData.js).
    assert json.loads(text) == data
    # Nie ein leeres Panel: mindestens eine Zeichnung ist da.
    assert data["svg"] or data["viewSvg"]
    if name in ALLTAG_VOLL and (name, view) not in ALLTAG_AUSNAHMEN:
        assert data["message"] == "", data["message"]
        assert data["svg"] and data["atoms"]
        if view:
            assert data["initialView"] == view and "<svg" in data["viewSvg"]
            if view == "all_h":
                assert data["viewAtoms"]


def test_textkopie_ist_kompakt_in_beiden_betriebsarten(clients):
    for client in clients.values():
        _, result = _rufen(client, {"name_or_smiles": ASPIRIN})
        text = result["content"][0]["text"]
        assert "\n" not in text and ": " not in text[:200], text[:200]


# --- Stufen: jede einzeln erzwungen ------------------------------------------------------------


def _payload(arguments: dict, modus: str = "ohne Schalter") -> dict:
    """Payload so, wie es vor dem Deckel aus dem Werkzeug kommt."""
    payload = remote.remote_generate_molecule(**arguments)
    data = payload.model_dump(mode="json", by_alias=True)
    if modus == "all":
        data = {**data, "remoteTools": list(remote.REMOTE_TOOL_NAMES)}
    return data


@pytest.mark.parametrize("view", ["", "all_h"])
def test_jede_stufe_ist_erreichbar_und_kleiner_als_die_vorige(view):
    data = _payload({"name_or_smiles": ASPIRIN, "view": view})
    stufen = list(remote_budget.molecule_rungs(data))
    groessen = [remote_budget.wire_size(s) for s in stufen]
    assert groessen == sorted(groessen, reverse=True) and len(set(groessen)) == len(groessen), groessen
    for stufe, groesse in zip(stufen, groessen, strict=True):
        assert remote_budget.fit_molecule(data, groesse) == stufe
    with pytest.raises(ValueError, match=ABGELEHNT):
        remote_budget.fit_molecule(data, groessen[-1] - 1)


def test_stufen_mit_ansicht_sagen_was_fehlt():
    data = _payload({"name_or_smiles": ASPIRIN, "view": "all_h"})
    voll, ohne_2d, ohne_atome, nur_2d, nur_2d_ohne_atome = remote_budget.molecule_rungs(data)
    # Volle Stufe: alles da, kein Hinweis.
    assert voll["svg"] and voll["viewSvg"] and voll["atoms"] and voll["viewAtoms"] and voll["message"] == ""
    # Die Skelettformel hinter einer angeforderten Ansicht holt das Panel beim Klick auf 2D nach
    # (viewRequest) — kein Hinweis nötig, es fehlt nichts.
    assert ohne_2d["svg"] == "" and ohne_2d["atoms"] == [] and ohne_2d["viewAtoms"] and ohne_2d["message"] == ""
    assert ohne_2d["viewRequest"] == data["viewRequest"]
    # Ohne Atomliste: Bild vollständig, Hinweis für Panel und Modell.
    assert ohne_atome["viewSvg"] and ohne_atome["viewAtoms"] == [] and ohne_atome["atoms"] == []
    assert remote_budget.ATOMS_LEFT_OUT in ohne_atome["message"]
    # Ansicht zu groß: Skelettformel statt leer, mit Begründung.
    assert nur_2d["initialView"] == "" and nur_2d["viewSvg"] == "" and nur_2d["svg"] and nur_2d["atoms"]
    assert "All H drawing of this structure is too large" in nur_2d["message"]
    assert nur_2d_ohne_atome["svg"] and nur_2d_ohne_atome["atoms"] == []
    assert remote_budget.ATOMS_LEFT_OUT in nur_2d_ohne_atome["message"]


def test_ablehnung_nennt_was_hilft():
    data = _payload({"name_or_smiles": ASPIRIN})
    with pytest.raises(ValueError) as exc:
        remote_budget.fit_molecule(data, 1_000)
    text = str(exc.value)
    assert ABGELEHNT in text
    for hilft in ("smaller molecule", "another view", "locally"):
        assert hilft in text, text


def test_server_lehnt_mit_kleinem_deckel_ab_statt_zu_kuerzen(monkeypatch):
    from mcp.server.mcpserver.exceptions import ToolError

    monkeypatch.setattr(remote, "MAX_RESULT_CHARS", 1_000)
    for server in (create_remote_server(), create_remote_server(("all",))):
        with pytest.raises(ToolError, match=ABGELEHNT):
            asyncio.run(server.call_tool("generate_molecule", {"name_or_smiles": "CCO"}))


def test_die_meldung_landet_in_beiden_kopien(monkeypatch):
    """Eine verkleinerte Antwort sagt es dem Modell (Textblock) und dem Panel (message)."""
    data = _payload({"name_or_smiles": ASPIRIN})
    _, ohne_atome = remote_budget.molecule_rungs(data)
    monkeypatch.setattr(remote, "MAX_RESULT_CHARS", remote_budget.wire_size(ohne_atome))
    result = asyncio.run(create_remote_server().call_tool("generate_molecule", {"name_or_smiles": ASPIRIN}))
    assert remote_budget.ATOMS_LEFT_OUT in result.structured_content["message"]
    assert remote_budget.ATOMS_LEFT_OUT in json.loads(result.content[0].text)["message"]


def test_stereo_auswahl_bilder_alle_oder_keins():
    data = _payload({"name_or_smiles": "CCC(C)O", "stereo_variants": True})
    stufen = list(remote_budget.molecule_rungs(data))
    assert len(stufen) == 2
    assert all("<svg" in c["svg"] for c in stufen[0]["candidates"])
    assert all(c["svg"] == "" and c["smiles"] for c in stufen[1]["candidates"])
    assert "Previews are left out" in stufen[1]["message"]


# --- Verlustfrei: die kompakte Zeichnung zeigt dasselbe --------------------------------------

_ERBT = {"fill", "fill-rule", "fill-opacity", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin",
         "stroke-miterlimit", "stroke-opacity", "stroke-dasharray", "stroke-dashoffset"}
_ANFANG = {"fill": "#000000", "fill-rule": "nonzero", "fill-opacity": "1", "stroke": "none", "stroke-width": "1",
           "stroke-linecap": "butt", "stroke-linejoin": "miter", "stroke-miterlimit": "4", "stroke-opacity": "1",
           "stroke-dasharray": "none", "stroke-dashoffset": "0"}
_SVG = "{http://www.w3.org/2000/svg}"


def _stil(el) -> dict:
    eigen = {k: v for k, v in el.attrib.items() if k in _ERBT}
    for teil in (el.get("style") or "").split(";"):
        if ":" in teil:
            k, v = teil.split(":", 1)
            eigen[k.strip()] = v.strip()
    return eigen


def _pfad(d: str) -> list:
    """Pfaddaten als Liste absoluter Segmente (Befehl, Punkte) — relative Befehle ausgerechnet,
    implizite Wiederholungen nach SVG ausgeschrieben (nach M folgt L, nach m folgt l)."""
    stelligkeit = {"M": 2, "L": 2, "Q": 4, "C": 6, "Z": 0, "T": 2, "S": 4}
    out, x, y, sx, sy = [], 0.0, 0.0, 0.0, 0.0
    for befehl, rest in re.findall(r"([A-Za-z])([^A-Za-z]*)", d):
        zahlen = [float(z) for z in re.findall(r"-?\d*\.?\d+(?:[eE][-+]?\d+)?", rest)]
        gross = befehl.upper()
        if gross not in stelligkeit:  # H, V, A: unverändert vergleichen
            out.append((befehl, tuple(zahlen)))
            continue
        n = stelligkeit[gross]
        if n == 0:
            out.append(("Z", ()))
            x, y = sx, sy
            continue
        for i in range(0, len(zahlen), n):
            seg = zahlen[i:i + n]
            if befehl.islower():
                seg = [v + (x if k % 2 == 0 else y) for k, v in enumerate(seg)]
            art = gross if not (gross == "M" and i) else "L"
            out.append((art, tuple(round(v, 6) for v in seg)))
            x, y = seg[-2], seg[-1]
            if art == "M":
                sx, sy = x, y
    return out


def _gerendert(svg: str) -> list:
    """Was gemalt wird, in Reihenfolge: Element, wirksamer Stil (mit Vererbung), Geometrie."""
    wurzel = etree.fromstring(re.sub(r"^<\?xml[^>]*\?>", "", svg.strip()))
    out = []

    def gehen(el, geerbt):
        stil = {**geerbt, **_stil(el)}
        tag = el.tag.replace(_SVG, "") if isinstance(el.tag, str) else ""
        if tag in ("path", "ellipse", "rect", "circle", "line", "polygon", "text"):
            wirksam = {k: stil.get(k, _ANFANG[k]) for k in _ERBT}
            if wirksam["fill"] == "none":  # ohne Füllung wirken Füllregel und -deckkraft nicht
                wirksam["fill-rule"] = wirksam["fill-opacity"] = "-"
            geo = {k: v for k, v in el.attrib.items() if k not in _ERBT | {"style", "class"}}
            # Nicht vererbt: zählt nur am Element selbst (darf nicht auf eine Gruppe wandern).
            eigen = _stil(el) | {k: v.strip() for k, v in (
                t.split(":", 1) for t in (el.get("style") or "").split(";") if ":" in t)}
            geo |= {k: v for k, v in eigen.items() if k == "opacity"}
            if "d" in geo:
                geo["d"] = _pfad(geo["d"])
            out.append((tag, tuple(sorted(wirksam.items())), tuple(sorted((k, str(v)) for k, v in geo.items())),
                        (el.text or "").strip()))
        for kind in el:
            gehen(kind, stil)

    gehen(wurzel, {})
    return out


ZEICHNUNGEN = {
    "Aspirin": {"name_or_smiles": ASPIRIN},
    "Aspirin All H": {"name_or_smiles": ASPIRIN, "view": "all_h"},
    "Glucose Haworth": {"name_or_smiles": GLUCOSE, "view": "haworth"},
    "Glucose Sessel": {"name_or_smiles": GLUCOSE, "view": "chair"},
    "Glucose Fischer": {"name_or_smiles": "OC[C@@H](O)[C@@H](O)[C@H](O)[C@@H](O)C=O", "view": "fischer"},
    "Vancomycin Deskriptoren": {"name_or_smiles": VANCOMYCIN, "annotate_stereo": True},
    "Vancomycin presentation": {"name_or_smiles": VANCOMYCIN, "render_style": "presentation"},
    "Ladungen grayscale": {"name_or_smiles": "[NH3+]CC([O-])=O", "render_style": "grayscale"},
    "Keile compact": {"name_or_smiles": "C[C@H](N)C(=O)O/C=C/Cl", "render_style": "compact"},
    "Isotope": {"name_or_smiles": "[13CH3][2H]"},
}


@pytest.mark.parametrize("fall", list(ZEICHNUNGEN))
def test_kompakte_zeichnung_malt_dasselbe(fall):
    data = remote.remote_generate_molecule(**ZEICHNUNGEN[fall]).model_dump(mode="json")
    svg = data["viewSvg"] or data["svg"]
    kompakt = remote_budget.compact_svg(svg)
    assert len(kompakt) < len(svg)
    assert _gerendert(kompakt) == _gerendert(svg)
    # Die Stelle, an der der Export eine Markierung einsetzt (ui/src/utils/markedSvg.js), bleibt.
    assert ("<!-- END OF HEADER -->" in kompakt) == ("<!-- END OF HEADER -->" in svg)


def test_kompaktierung_ist_idempotent_und_laesst_fremdes_stehen():
    svg = remote.remote_generate_molecule(name_or_smiles=ASPIRIN).svg
    einmal = remote_budget.compact_svg(svg)
    assert remote_budget.compact_svg(einmal) == einmal
    assert remote_budget.compact_svg("") == ""
    fremd = "<svg xmlns='http://www.w3.org/2000/svg'><path d='M 0 0 A 1 1 0 0 1 2 2' style='opacity:0.5'/></svg>"
    assert _gerendert(remote_budget.compact_svg(fremd)) == _gerendert(fremd)


def test_atomkoordinaten_auf_zehntel_gerundet():
    data = _payload({"name_or_smiles": ASPIRIN})
    voll = next(iter(remote_budget.molecule_rungs(data)))
    for vorher, nachher in zip(data["atoms"], voll["atoms"], strict=True):
        assert abs(vorher["x"] - nachher["x"]) <= 0.05 and abs(vorher["y"] - nachher["y"]) <= 0.05
        assert {k: v for k, v in vorher.items() if k not in "xy"} == {k: v for k, v in nachher.items() if k not in "xy"}


def test_kompakte_zeichnung_behaelt_die_pfeilklasse():
    """Der Übungsmodus des Mechanismus-Panels verdeckt Bogenpfeile über `<path class="arrow">`
    (ui/src/utils/mechanismPractice.js zählt genau dieses Muster, b-graphics.css blendet es aus).
    Eine kompaktierte Schrittzeichnung muss die Klasse deshalb behalten; nur `bond-N`/`atom-N`
    dürfen fallen."""
    svg = (
        "<svg xmlns='http://www.w3.org/2000/svg'>"
        "<path class='bond-0 atom-0 atom-1' d='M 1.0,2.0 L 3.0,4.0' style='fill:none;stroke:#000000;stroke-width:2.0px' />"
        '<path class="arrow" d="M 10.0 10.0 Q 20.0 5.0 30.0 10.0" fill="none" stroke="#c0392b" stroke-width="1.6" />'
        "<polygon points='30,10 26,8 26,12' fill='#c0392b' />"
        "<path class='bond-1 atom-1 atom-2' d='M 3.0,4.0 L 5.0,6.0' style='fill:none;stroke:#000000;stroke-width:2.0px' />"
        "</svg>"
    )
    kompakt = remote_budget.compact_svg(svg)
    assert len(re.findall(r"<path\s+class=[\"']arrow[\"']", kompakt)) == 1
    assert "bond-0" not in kompakt and "atom-2" not in kompakt
    assert remote_budget.compact_svg(kompakt) == kompakt


def test_hosted_ui_resources(clients):
    for client in clients.values():
        def rpc(method, **params):
            response = client.post("/mcp", headers=_HEADERS, json={
                "jsonrpc": "2.0", "id": 1, "method": method, "params": params,
            })
            assert response.status_code == 200
            return response

        listing = rpc("resources/list").json()["result"]
        assert not listing.get("nextCursor")
        pages = [r for r in listing["resources"] if r["uri"].startswith("ui://")]
        assert pages
        total = 0
        for page in pages:
            body = rpc("resources/read", uri=page["uri"]).content
            total += len(body)
            assert not re.findall(rb"credit.?card|card.?number|iban|currency.?code|payment|cvv|cvc", body, re.I)
            html = json.loads(body)["result"]["contents"][0]["text"]
            assert "chem-third-party-notices" in html and "zod — MIT License" in html
        assert total < 2_000_000
