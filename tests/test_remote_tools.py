"""Gehosteter Server mit weiteren Werkzeugen hinter dem Schalter CHEMPANE_REMOTE_TOOLS.

Ohne Schalter (oder nur mit generate_molecule) ist der Server der eingefrorene aus
tests/test_remote_freeze.py. Mit Schalter kommen Werkzeuge aus der Positivliste
(`remote.REMOTE_TOOL_NAMES`) dazu; dieser Stand ist hier eingefroren und wandert nur
mit Absicht:

    UPDATE_REMOTESNAP_ALL=1 uv run pytest tests/test_remote_tools.py

Daneben die Zusagen jedes gehosteten Werkzeugs: keine Datei, keine Netzanfrage für eine
getippte Struktur, ein Ergebnis in einem Stück unter 120.000 Zeichen (oder eine Ablehnung,
nie eine gekürzte Antwort), ehrliche Annotationen und Beschreibungen ohne Anweisungen.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import socket
from pathlib import Path

import pytest
import requests
from mcp.server.mcpserver.exceptions import ToolError
from starlette.testclient import TestClient

# Vor jedem Umbiegen von HOME laden: matplotlib legt beim ersten Import seinen Schriftcache
# unter HOME an — das ist die Bibliothek, kein Werkzeugaufruf.
import chempane.calibration_plot  # noqa: F401
import chempane.energy_profile  # noqa: F401
import chempane.ph_plots  # noqa: F401
import chempane.pk_plots  # noqa: F401
import chempane.spectrum  # noqa: F401
import chempane.tlc  # noqa: F401
from chempane import remote, resolver, result_budget
from chempane import server as srv
from chempane.remote import (
    REMOTE_TOOL_NAMES,
    RemoteConfig,
    active_remote_tools,
    create_remote_app,
    create_remote_server,
)

SNAPSHOT_DIR = Path(__file__).parent / "__snapshots__" / "remote"
FROZEN = SNAPSHOT_DIR / "tools.json"
SNAPSHOT_LIVE = SNAPSHOT_DIR / "tools-live.json"
SNAPSHOT_ALL = SNAPSHOT_DIR / "tools-all.json"
# Rückfallliste ohne die vier letzten Einträge der Ausrollliste in fly.toml.
SNAPSHOT_OHNE_3D = SNAPSHOT_DIR / "tools-ohne-3d.json"
UPDATE_HINT = (
    "Bewusst neu segnen mit:  UPDATE_REMOTESNAP_ALL=1 uv run pytest tests/test_remote_tools.py   "
    "(Diff vorher ansehen!)"
)

GESAMT_MAX = 120_000
EXTRA = tuple(n for n in REMOTE_TOOL_NAMES if n != "generate_molecule")
NEU = ("compare_molecules", "generate_mechanism")
PROTEIN = "generate_protein_or_antibody"
VORHER = tuple(n for n in REMOTE_TOOL_NAMES if n not in (*NEU, PROTEIN))
OHNE_3D = tuple(n for n in VORHER if n != "generate_3d")
AUSROLLLISTE = ",".join(OHNE_3D)
PANEL_TOOLS = (
    *NEU, PROTEIN,
    "generate_molecule",
    "generate_3d",
    "generate_reaction",
    "generate_energy_profile",
    "generate_titration_curve",
    "generate_species_distribution",
    "generate_spectrum",
    "generate_tlc",
    "generate_calibration_curve",
    "generate_pk_curve",
    "generate_dose_response",
)
# Ergebnis nach result_budget.calculation_result: Text im ersten Block, Daten daneben
RECHEN_TOOLS = ("predict_spectrum", "calculate_ph", "calculate_solution", "calculate_content",
              "calculate_pharmacokinetics", "calculate_lab")
# Werkzeuge, die einen Namen über resolve() nach außen auflösen können.
ONLINE = {*NEU, PROTEIN, "generate_molecule", "generate_3d", "generate_reaction", "predict_spectrum"}

ASPIRIN = "CC(=O)Oc1ccccc1C(=O)O"
# Je Werkzeug ein Alltagsfall, der eine getippte Struktur annimmt (wo es eine annimmt).
FAELLE = {
    PROTEIN: {"name": "insulin"},
    "compare_molecules": {"structures": ["CCO", "CCN"]},
    "generate_mechanism": {"reaction_type": "sn2", "substrates": ["CCBr", "[OH-]"]},
    "generate_molecule": {"name_or_smiles": ASPIRIN},
    "generate_3d": {"name_or_smiles": "Cn1c(=O)c2c(ncn2C)n(C)c1=O"},
    "generate_reaction": {"reactants": ["CC(=O)O", "CCO"], "products": ["CC(=O)OCC", "O"], "conditions": "H2SO4"},
    "generate_energy_profile": {"energies": [0, 85, -40]},
    "generate_titration_curve": {
        "substance": "Acetic acid", "pka_values": [4.76], "c_acid": 0.1, "v_acid_ml": 25, "c_titrant": 0.1},
    "generate_species_distribution": {"substance": "Phosphoric acid", "pka_values": [2.15, 7.2, 12.35]},
    "predict_spectrum": {"topic": "ir_bands", "structure": ASPIRIN},
    "calculate_ph": {"topic": "weak_acid", "concentration": 0.1, "pka": 4.76},
    "generate_spectrum": {"spectrum_type": "ir", "title": "Aspirin IR", "peaks": [
        {"position": 1750, "intensity": 0.9, "label": "C=O"}, {"position": 2900, "intensity": 0.6, "width": 300}]},
    "generate_tlc": {"title": "Esterification", "solvent": "Toluene/EtOAc 8:2", "detection": "UV 254 nm",
                     "lanes": [{"name": "Acid", "spots": [{"rf": 0.3}]}, {"name": "Reaction", "spots": [{"rf": 0.65}]},
                               {"name": "Co-spot", "spots": [{"rf": 0.3}, {"rf": 0.65}]}]},
    "generate_calibration_curve": {"concentrations": [2, 4, 6, 8, 10], "signals": [0.101, 0.198, 0.305, 0.399, 0.502],
                                   "unknown_signals": [0.25], "substance": "Caffeine", "x_label": "c in mg/L",
                                   "y_label": "Absorbance"},
    "generate_pk_curve": {"dose_mg": 500, "vd_l": 40, "half_life_h": 6, "ka_per_h": 1.2, "bioavailability": 0.8,
                          "tau_h": 8, "mec_mg_per_l": 5, "mtc_mg_per_l": 20, "drug": "Example drug"},
    "generate_dose_response": {"ec50": 10, "unit": "nM", "antagonist_concentration": 100, "antagonist_kb": 10,
                               "drug": "Agonist"},
    "calculate_solution": {"topic": "weigh_in", "substance": "NaOH", "concentration": 0.1, "volume_ml": 250},
    "calculate_lab": {"analysis": {"method": "area_percent", "areas": [30, 70], "response_factors": [1, 2]}},
    "calculate_content": {"method": "titration", "weights_mg": [150.2, 149.8, 151.0],
                          "measurements": [8.31, 8.29, 8.36], "factor_mg_per_ml": 18.02},
    "calculate_pharmacokinetics": {"topic": "oral", "dose_mg": 500, "vd_l": 40, "half_life_h": 6, "ka_per_h": 1.2},
}


@pytest.fixture(autouse=True)
def _schalter_aus_der_umgebung_entfernt(monkeypatch):
    """Jeder Test setzt den Schalter selbst; die Umgebung des Rechners zählt nicht."""
    for key in list(os.environ):
        if key.startswith(("CHEMPANE_REMOTE_TOOLS", "CHEMDRAW_REMOTE_TOOLS")):
            monkeypatch.delenv(key)


@pytest.fixture
def protein_cache(monkeypatch):
    import gzip

    from chempane import protein_structure as ps

    data = gzip.decompress((Path(__file__).parent / "__fixtures__" / "pdb" / "3I40.cif.gz").read_bytes())
    backbone = ps.backbone_from_mmcif(data.decode(), ["A", "B"], source="pdb", identifier="3I40")
    monkeypatch.setattr(ps, "_HOSTED_CACHE", {("pdb", "3I40", ("A", "B")): backbone})


@pytest.fixture(scope="module")
def alle():
    return create_remote_server(("all",))


def _tool_list(server) -> list[dict]:
    """Wie tests/test_remote_freeze.py: alles, was ein Client von einem Werkzeug sieht."""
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
        for tool in asyncio.run(server.list_tools())
    ]


def _serialize(tools: list[dict]) -> str:
    return json.dumps(tools, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _leitung(result) -> int:
    """Wie tests/test_result_size.py: das ganze Ergebnis als ASCII-maskiertes JSON."""
    return len(json.dumps(result.model_dump(mode="json", by_alias=True, exclude_none=True)))


# --- Schalter -------------------------------------------------------------------------------


@pytest.mark.parametrize("wert", [None, "", "  ", "generate_molecule", " generate_molecule , "])
def test_ohne_schalter_ist_der_server_der_eingefrorene(monkeypatch, wert):
    if wert is not None:
        monkeypatch.setenv("CHEMPANE_REMOTE_TOOLS", wert)
    server = create_remote_server()
    assert _serialize(_tool_list(server)) == FROZEN.read_text(encoding="utf-8")
    assert server.instructions == remote._REMOTE_INSTRUCTIONS
    result = asyncio.run(server.call_tool("generate_molecule", {"name_or_smiles": "CCO"}))
    assert "remoteTools" not in result.structured_content
    assert RemoteConfig.from_env().tools == ("generate_molecule",)


def test_all_liefert_die_ganze_positivliste_in_fester_reihenfolge(monkeypatch, alle):
    assert [t["name"] for t in _tool_list(alle)] == list(REMOTE_TOOL_NAMES)
    monkeypatch.setenv("CHEMPANE_REMOTE_TOOLS", "calculate_ph,generate_3d")
    names = [t["name"] for t in _tool_list(create_remote_server())]
    # generate_molecule ist immer dabei; die Reihenfolge ist die der Positivliste, nicht die der Eingabe.
    assert names == ["generate_molecule", "generate_3d", "calculate_ph"]


def test_alter_variablenname_wird_gelesen(monkeypatch):
    monkeypatch.setenv("CHEMDRAW_REMOTE_TOOLS", "generate_3d")
    assert active_remote_tools() == ("generate_molecule", "generate_3d")


@pytest.mark.parametrize("wert", ["generate_3d,lookup", "compare_unknown", "save_png", "3d"])
def test_unbekannter_name_ist_ein_startfehler(monkeypatch, wert):
    monkeypatch.setenv("CHEMPANE_REMOTE_TOOLS", wert)
    with pytest.raises(ValueError, match="CHEMPANE_REMOTE_TOOLS: unknown tool") as exc:
        create_remote_server()
    assert "Allowed: generate_molecule" in str(exc.value)
    with pytest.raises(ValueError, match="unknown tool"):
        RemoteConfig.from_env()


def test_positivliste_ohne_datenbank_und_dateiwerkzeuge():
    """Was nicht auf die Liste gehört, steht nicht darauf (Brief: kein neuer Empfänger, keine Datei).
    Die drei Rechenwerkzeuge des Pharma-Profils standen hier bis 12.12.2026; seitdem sind sie gehostet
    (nur Zahlen und Formeln, kein Netz, kleine Textantworten)."""
    for name in ("lookup", "lookup_molecule_data", "batch_generate", "generate_scope_table",
                 "export_anki_deck", "save_png", "load_panel_part"):
        assert name not in REMOTE_TOOL_NAMES


def test_positivliste_in_fester_reihenfolge():
    """Neue Werkzeuge kommen hinten dazu: die Reihenfolge ist die der Werkzeugliste im Verzeichnis."""
    assert REMOTE_TOOL_NAMES == (
        "generate_molecule", "generate_3d", "generate_reaction", "generate_energy_profile",
        "generate_titration_curve", "generate_species_distribution", "predict_spectrum", "calculate_ph",
        "generate_spectrum", "generate_tlc", "generate_calibration_curve", "generate_pk_curve",
        "generate_dose_response", "calculate_solution", "calculate_content", "calculate_pharmacokinetics", "calculate_lab",
        *NEU, PROTEIN,
    )
    assert set(PANEL_TOOLS) | set(RECHEN_TOOLS) == set(REMOTE_TOOL_NAMES)
    assert set(FAELLE) == set(REMOTE_TOOL_NAMES)


# --- Eingefrorener Stand mit Schalter --------------------------------------------------------


def test_werkzeugliste_mit_allen_werkzeugen_ist_eingefroren(alle):
    actual = _serialize(_tool_list(alle))
    if os.environ.get("UPDATE_REMOTESNAP_ALL") == "1":
        SNAPSHOT_ALL.write_text(actual, encoding="utf-8")
    assert SNAPSHOT_ALL.is_file(), f"Kein Snapshot ({SNAPSHOT_ALL}).\n{UPDATE_HINT}"
    assert actual == SNAPSHOT_ALL.read_text(encoding="utf-8"), (
        f"Die Werkzeugliste mit CHEMPANE_REMOTE_TOOLS=all weicht vom eingefrorenen Stand ab.\n{UPDATE_HINT}"
    )


@pytest.fixture(scope="module")
def ohne_3d():
    return create_remote_server(OHNE_3D)


def test_ausrollliste_ohne_3d_ist_eingefroren(monkeypatch):
    """Die Liste, die nach der Freigabe gesetzt wird: als Kommaliste über die Umgebung, wie auf dem Host.
    Ein neues Werkzeug auf der Positivliste verschiebt sie nur mit neu gesegnetem Snapshot."""
    monkeypatch.setenv("CHEMPANE_REMOTE_TOOLS", AUSROLLLISTE)
    assert RemoteConfig.from_env().tools == OHNE_3D
    actual = _serialize(_tool_list(create_remote_server()))
    if os.environ.get("UPDATE_REMOTESNAP_ALL") == "1":
        SNAPSHOT_OHNE_3D.write_text(actual, encoding="utf-8")
    assert SNAPSHOT_OHNE_3D.is_file(), f"Kein Snapshot ({SNAPSHOT_OHNE_3D}).\n{UPDATE_HINT}"
    assert actual == SNAPSHOT_OHNE_3D.read_text(encoding="utf-8"), (
        f"Die Werkzeugliste der Ausrollliste (ohne generate_3d) weicht vom eingefrorenen Stand ab.\n{UPDATE_HINT}"
    )
    assert [t["name"] for t in json.loads(actual)] == list(OHNE_3D)


@pytest.fixture
def fly_liste(monkeypatch):
    import tomllib

    path = Path(__file__).parent.parent / "fly.toml"
    if not path.is_file():
        pytest.skip("fly.toml liegt nur im Repo, nicht im Paket")
    liste = tomllib.loads(path.read_text(encoding="utf-8"))["env"]["CHEMPANE_REMOTE_TOOLS"]
    monkeypatch.setenv("CHEMPANE_REMOTE_TOOLS", liste)
    return liste


def test_fly_toml_liste_ist_der_eingefrorene_stand(fly_liste):
    """Die letzten vier Einträge lassen sich für den Rückfall auf 16 Werkzeuge streichen."""
    assert fly_liste == AUSROLLLISTE + ",generate_3d,compare_molecules,generate_mechanism,generate_protein_or_antibody"
    tools = RemoteConfig.from_env().tools
    assert len(tools) == 20
    assert tools == (*VORHER, *NEU, PROTEIN)
    assert _serialize(_tool_list(create_remote_server())) == SNAPSHOT_LIVE.read_text(encoding="utf-8")


def test_fly_starts_comparison_and_mechanism_with_disclosure(fly_liste):
    tools = RemoteConfig.from_env().tools
    server = create_remote_server()
    assert [p.name for p in asyncio.run(server.list_prompts())] == list(STARTBEISPIELE)
    privacy = _datenschutzseite(tools)
    for field in ("comparison labels", "mechanism family", "step number"):
        assert field in privacy


def test_ausrollliste_instructions_nennen_kein_3d(ohne_3d):
    text = ohne_3d.instructions or ""
    for wort in ("3D", "3-D", "conformer", "rotatable"):
        assert wort not in text, wort
    assert "Structures:" in text and "2D" in text


@pytest.mark.parametrize("name", [n for n in PANEL_TOOLS if n in OHNE_3D])
def test_ausrollliste_panel_ergebnis_ohne_generate_3d(ohne_3d, name):
    result = asyncio.run(ohne_3d.call_tool(name, FAELLE[name]))
    assert not result.is_error
    data = result.structured_content
    assert data["remote"] is True
    assert data["remoteTools"] == list(OHNE_3D)
    assert "generate_3d" not in data["remoteTools"]


def test_generate_molecule_beschreibung_nur_um_aktiven_vergleich_ergaenzt(alle):
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))[0]
    mit = next(t for t in _tool_list(alle) if t["name"] == "generate_molecule")
    assert _tool_list(create_remote_server(VORHER))[0]["description"] == frozen["description"]
    assert mit["description"] == frozen["description"] + (
        "Not this tool for: two structures side by side — use compare_molecules.\n"
        "Not this tool for: proteins or antibodies — use generate_protein_or_antibody.\n"
    )
    for key in ("inputSchema", "annotations", "title", "_meta"):
        assert mit[key] == frozen[key], key
    assert "remoteTools" in mit["outputSchema"]["properties"]
    assert "remoteTools" not in frozen["outputSchema"]["properties"]


@pytest.mark.parametrize("name", EXTRA)
def test_beschreibung_haengt_nicht_an_der_python_version(alle, name):
    """3.11/3.12 behalten die Docstring-Einrückung, 3.13 nicht — die Beschreibung bleibt gleich."""
    fn = remote._EXTRA_TOOLS[name][0]
    gesendet = next(t["description"] for t in _tool_list(alle) if t["name"] == name)

    def wie_311():
        pass

    wie_311.__doc__ = "\n".join(
        (("    " + line) if line and i else line) for i, line in enumerate(gesendet.split("\n"))
    )
    assert wie_311.__doc__ != gesendet
    assert remote._tool_description(wie_311) == gesendet
    assert gesendet.startswith(remote._tool_description(fn))


@pytest.mark.parametrize("name", EXTRA)
def test_beschreibung_ist_sachlich_und_ohne_fremde_werkzeuge(alle, name):
    tool = next(t for t in _tool_list(alle) if t["name"] == name)
    text = tool["description"]
    for wort in ("IMPORTANT", "always", "never", "Always", "Never", "locally", "output folder", "file path"):
        assert wort not in text, wort
    assert "on the server" in text
    assert len(text.encode("utf-8")) < 2048
    # Nur die aktiven Gegenstücke zur Abgrenzung nennen.
    for anderes in REMOTE_TOOL_NAMES + ("lookup", "save_png", "generate_spectrum"):
        if anderes not in ZAEUNE.get(name, ()):
            assert anderes not in text, anderes


@pytest.mark.parametrize("name", REMOTE_TOOL_NAMES)
def test_annotationen_sind_ehrlich(alle, name):
    tool = next(t for t in _tool_list(alle) if t["name"] == name)
    hints = tool["annotations"]
    assert hints["readOnlyHint"] is True
    assert hints["destructiveHint"] is False
    assert hints["openWorldHint"] is (name in ONLINE)
    assert hints["title"] == tool["title"]
    panel = ((tool["_meta"] or {}).get("ui") or {}).get("resourceUri")
    assert panel  # seit W26 haben auch die Rechenwerkzeuge eins


def test_instructions_beschreiben_die_bereiche_und_weisen_nicht_an(alle):
    text = alle.instructions or ""
    for wort in ("Use ", "whenever", "always", "must", "IMPORTANT", "pilot"):
        assert wort not in text, wort
    for bereich in ("Structures:", "Reactions:", "Lab work and spectra:", "SMILES", "`label`"):
        assert bereich in text, bereich
    nur_3d = create_remote_server(("generate_3d",)).instructions
    assert "3D" in nur_3d and "Reactions:" not in nur_3d and "Lab work" not in nur_3d


# --- Panel-Felder ------------------------------------------------------------------------------


@pytest.mark.parametrize("name", PANEL_TOOLS)
@pytest.mark.usefixtures("protein_cache")
def test_panel_ergebnis_traegt_remote_und_die_werkzeugliste(alle, name):
    result = asyncio.run(alle.call_tool(name, FAELLE[name]))
    assert not result.is_error
    data = result.structured_content
    assert data["remote"] is True
    assert data["remoteTools"] == list(REMOTE_TOOL_NAMES)
    # Kompaktes JSON, beide Kopien gleich, nichts zurückgehalten (kein load_panel_part hier).
    assert json.loads(result.content[0].text) == data
    # Genau die kompakte Form (vorher: kein ": " in den ersten 200 Zeichen — das schlug bei einem
    # Titel mit Doppelpunkt an, „Calibration curve: Caffeine“).
    assert result.content[0].text == json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    assert result_budget.DEFERRED_KEY not in data


def test_werkzeugliste_im_payload_folgt_der_aktiven_menge():
    server = create_remote_server(("generate_3d",))
    data = asyncio.run(server.call_tool("generate_molecule", {"name_or_smiles": "CCO"})).structured_content
    assert data["remoteTools"] == ["generate_molecule", "generate_3d"]


def test_koeffizienten_knopf_wiederholt_den_aufruf_mit_dem_request(alle):
    """ReactionView ruft generate_reaction mit `request` + coefficients — jeder Schlüssel muss passen."""
    first = asyncio.run(alle.call_tool("generate_reaction", {"reactants": ["[H][H]", "O=O"], "products": ["O"]}))
    data = first.structured_content
    assert data["balance"]["suggestedCoefficients"] == [2, 1, 2]
    # Das SDK übergeht unbekannte Argumente still: jeder Schlüssel muss im Eingabeschema stehen.
    schema = next(t["inputSchema"] for t in _tool_list(alle) if t["name"] == "generate_reaction")
    assert set(data["request"]) | {"coefficients"} <= set(schema["properties"])
    again = asyncio.run(alle.call_tool(
        "generate_reaction", {**data["request"], "coefficients": data["balance"]["suggestedCoefficients"]}))
    assert not again.is_error
    assert again.structured_content["coefficients"] == [2, 1, 2]


# --- Keine Datei, kein Pfad ----------------------------------------------------------------------


@pytest.mark.parametrize("name", REMOTE_TOOL_NAMES)
@pytest.mark.usefixtures("protein_cache")
def test_kein_werkzeug_schreibt_eine_datei(alle, name, tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    ausgabe = tmp_path / "ausgabe"
    for const in ("OUTPUT_DIR", "REACTION_DIR", "SPECTRUM_DIR", "TLC_DIR", "SCOPE_DIR",
                  "ANKI_DIR", "PLOT_DIR", "THREED_DIR", "PROTEIN_DIR"):
        monkeypatch.setattr(srv, const, ausgabe / const.lower())
    store = tmp_path / "panel-parts"
    monkeypatch.setattr(result_budget, "STORE_DIR", store)

    result = asyncio.run(alle.call_tool(name, FAELLE[name]))
    assert not result.is_error
    assert list(home.iterdir()) == []
    assert not ausgabe.exists()
    assert not store.exists()
    raw = json.dumps(result.model_dump(mode="json", by_alias=True))
    for verboten in (str(tmp_path), "/Users/", "/home/", "chempane-output", "ChemDraw-Output",
                     ".png", ".sdf", ".cdxml", "_deferred"):
        assert verboten not in raw, verboten
    data = result.structured_content or {}
    assert data.get("files", {}) == {}
    assert data.get("cdxml_path", "") == ""


# --- Datenschutz: eine getippte Struktur geht nirgendwohin -----------------------------------


@pytest.fixture
def netz_gesperrt(monkeypatch):
    anfragen: list[str] = []

    def sperre(self, request, **kwargs):
        anfragen.append(request.url)
        raise requests.ConnectionError("Netz im Test gesperrt")

    def kein_socket(*args, **kwargs):
        anfragen.append(f"socket {args[1:]!r}")
        raise OSError("Netz im Test gesperrt")

    monkeypatch.setattr(requests.Session, "send", sperre)
    monkeypatch.setattr(socket.socket, "connect", kein_socket)
    monkeypatch.setattr(socket, "create_connection", kein_socket)
    monkeypatch.setattr(resolver, "_ROUTE_CACHE", {})
    return anfragen


@pytest.mark.parametrize("name", REMOTE_TOOL_NAMES)
@pytest.mark.usefixtures("protein_cache")
def test_getippte_struktur_loest_keine_netzanfrage_aus(alle, name, netz_gesperrt):
    asyncio.run(alle.call_tool(name, FAELLE[name]))
    assert netz_gesperrt == []


def test_inchi_eingabe_loest_keine_netzanfrage_aus(alle, netz_gesperrt):
    inchi = "InChI=1S/C2H6O/c1-2-3/h3H,2H2,1H3"
    for name, args in (
        ("generate_3d", {"name_or_smiles": inchi}),
        ("generate_reaction", {"reactants": [inchi], "products": ["CC=O"]}),
        ("predict_spectrum", {"topic": "nmr_signals", "structure": inchi}),
    ):
        result = asyncio.run(alle.call_tool(name, args))
        assert not result.is_error, name
    assert netz_gesperrt == []


def test_gegenprobe_ein_name_loest_die_sperre_aus(alle, netz_gesperrt, monkeypatch):
    monkeypatch.setattr(resolver, "_opsin_lookup", lambda *a, **kw: None)
    with pytest.raises(ToolError):
        asyncio.run(alle.call_tool("generate_3d", {"name_or_smiles": "Koffein"}))
    assert netz_gesperrt, "Die Sperre hat keine Anfrage gesehen: der Test prüft nichts."


# --- Grenzen ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name,args,meldung",
    [
        ("generate_3d", {"name_or_smiles": "C" * 81}, "limited to 80 heavy atoms"),
        ("generate_3d", {"name_or_smiles": "C" * 501}, "too long"),
        ("generate_3d", {"name_or_smiles": "CCO", "label": "x" * 121}, "Label is too long"),
        ("generate_reaction", {"reactants": ["C"] * 4, "products": ["C"] * 3}, "At most 6 species"),
        ("generate_reaction", {"reactants": ["C" * 40], "products": ["C" * 21]}, "60 heavy atoms in total"),
        ("generate_reaction", {"reactants": ["C"], "products": ["C"], "conditions": "x" * 201}, "conditions is too long"),
        ("generate_reaction", {"reactants": ["C"], "products": ["C"], "conditions_below": "x" * 201},
         "conditions_below is too long"),
        ("generate_reaction", {"reactants": ["C"], "products": ["C"], "name": "x" * 121}, "Name is too long"),
        ("generate_energy_profile", {"energies": [0, 9, 1, 9, 1, 9, 1, 9, 1, 9, 0]}, "at most 9 points"),
        ("generate_energy_profile", {"energies": [0, 9, 0], "labels": ["a", "b", "x" * 41]}, "too long"),
        ("generate_energy_profile", {"energies": [0, 9, 0], "title": "x" * 121}, "Title is too long"),
        ("generate_energy_profile", {"energies": [0, 9, 0], "unit": "x" * 41}, "unit is too long"),
        ("generate_titration_curve", {"substance": "x", "pka_values": [1, 2, 3, 4, 5, 6, 7],
                                      "c_acid": 0.1, "v_acid_ml": 25, "c_titrant": 0.1}, "At most 6 pKa"),
        ("generate_titration_curve", {"substance": "x" * 121, "pka_values": [4.76],
                                      "c_acid": 0.1, "v_acid_ml": 25, "c_titrant": 0.1}, "substance is too long"),
        ("generate_titration_curve", {"substance": "x", "pka_values": [4.76], "c_acid": 0.1, "v_acid_ml": 25,
                                      "c_titrant": 0.1, "indicator": {"name": "x" * 41, "ph_range": [8, 10]}},
         "Indicator name is too long"),
        ("generate_species_distribution", {"substance": "x", "pka_values": [1, 2, 3, 4, 5, 6, 7]}, "At most 6 pKa"),
        ("generate_species_distribution", {"substance": "x", "pka_values": [4.4], "labels": ["HA", "x" * 41]},
         "too long"),
        ("predict_spectrum", {"topic": "ir_bands", "structure": "C" * 201}, "limited to 200 heavy atoms"),
        ("calculate_ph", {"topic": "weak_acid", "concentration": 0.1, "pka_values": [1, 2, 3, 4, 5, 6, 7]},
         "At most 6 pKa"),
        ("generate_spectrum", {"spectrum_type": "x" * 21, "peaks": [{"position": 1700}]}, "spectrum_type is too long"),
        ("generate_spectrum", {"spectrum_type": "ir", "peaks": [{"position": 1000 + i} for i in range(21)]},
         "At most 20 peaks"),
        ("generate_spectrum", {"spectrum_type": "ir", "peaks": [{"position": 1700, "label": "x" * 41}]},
         "Peak label is too long"),
        ("generate_spectrum", {"spectrum_type": "ir", "peaks": [{"position": 1700}], "title": "x" * 121},
         "Title is too long"),
        ("generate_tlc", {"lanes": [{"name": str(i), "spots": []} for i in range(7)]}, "At most 6 lanes"),
        ("generate_tlc", {"lanes": [{"name": "a", "spots": [{"rf": 0.05 * (j + 1)} for j in range(13)]}]},
         "At most 12 spots"),
        ("generate_tlc", {"lanes": [{"name": "x" * 21, "spots": []}]}, "Lane name is too long"),
        ("generate_tlc", {"lanes": [{"name": "a", "spots": [{"rf": 0.5, "label": "x" * 21}]}]},
         "Spot label is too long"),
        ("generate_tlc", {"lanes": [{"name": "a"}], "solvent": "x" * 41}, "solvent is too long"),
        ("generate_tlc", {"lanes": [{"name": "a"}], "detection": "x" * 41}, "detection is too long"),
        ("generate_calibration_curve", {"concentrations": list(range(1, 22)), "signals": list(range(1, 22))},
         "at most 20 values"),
        ("generate_calibration_curve", {"concentrations": [1, 2], "signals": [1, 2], "unknown_signals": [1] * 21},
         "at most 20 values"),
        ("generate_calibration_curve", {"concentrations": [1, 2], "signals": [1, 2], "x_label": "x" * 41},
         "x_label is too long"),
        ("generate_calibration_curve", {"concentrations": [1, 2], "signals": [1, 2], "substance": "x" * 121},
         "substance is too long"),
        ("generate_pk_curve", {"dose_mg": 100, "vd_l": 10, "half_life_h": 4, "drug": "x" * 121}, "drug is too long"),
        ("generate_dose_response", {"ec50": 1, "unit": "x" * 41}, "unit is too long"),
        ("generate_dose_response", {"ec50": 1, "drug": "x" * 121}, "drug is too long"),
        ("calculate_solution", {"topic": "molar_mass", "substance": "C" * 121}, "substance is too long"),
        ("calculate_solution", {"topic": "yield", "substance": "H2O", "reactants": ["H2"] * 7,
                                "reactant_masses_g": [1] * 7}, "at most 6 values"),
        ("calculate_content", {"method": "titration", "weights_mg": [1] * 21, "measurements": [1] * 21,
                               "factor_mg_per_ml": 1}, "at most 20 values"),
        ("calculate_content", {"method": "titration", "weights_mg": [1], "measurements": [1], "factor_mg_per_ml": 1,
                               "reference_weights_mg": [1] * 21, "reference_volumes_ml": [1] * 21},
         "at most 20 values"),
    ],
)
def test_grenzen_je_aufruf(alle, name, args, meldung):
    with pytest.raises(ToolError, match=meldung):
        asyncio.run(alle.call_tool(name, args))


def test_protein_wird_abgelehnt_statt_von_strukturdatenbanken_geholt(monkeypatch):
    from chempane.resolver import NameResolutionError

    def protein(name):
        raise NameResolutionError("is a protein", name=name, kind="protein", attempts=[])

    monkeypatch.setattr(remote, "resolve", protein)
    with pytest.raises(ToolError, match="protein or antibody. This server draws small molecules only"):
        asyncio.run(create_remote_server(("generate_3d",)).call_tool("generate_3d", {"name_or_smiles": "hemoglobin"}))


def test_3d_einbettung_hat_einen_zeitdeckel(alle, monkeypatch):
    from chempane import structure3d

    monkeypatch.setattr(remote, "_CONFORMERS", {})
    gesehen = {}
    echt = structure3d.embed_3d

    def merken(mol, **kwargs):
        gesehen.update(kwargs)
        return echt(mol, **kwargs)

    monkeypatch.setattr(structure3d, "embed_3d", merken)
    asyncio.run(alle.call_tool("generate_3d", {"name_or_smiles": "CCO"}))
    assert gesehen == {"timeout_s": remote.EMBED_TIMEOUT_S, "fallback_timeout_s": remote.EMBED_FALLBACK_TIMEOUT_S}
    assert remote.EMBED_TIMEOUT_S + remote.EMBED_FALLBACK_TIMEOUT_S <= 15


# --- Ergebnisgröße: ein Stück, unter 120.000 Zeichen, oder abgelehnt ---------------------------

# Größte erlaubte Fälle. Die Plot-Werkzeuge haben feste Obergrenzen; dort muss der Fall passen.
# Texte aus breiten, verschiedenen Zeichen (Glyphen werden einzeln gezeichnet).
_BREIT = "ÄWMÖ€‡ŴŊΩЖ" * 12
GROESSTE = {
    "Unsicherheitsbudget, 100 Beiträge": ("calculate_lab", {"analysis": {
        "method": "uncertainty_budget", "estimate": -1.23456e-7, "standard_uncertainties": [1.23456e-9 * (i + 1) for i in range(100)],
        "sensitivities": [-1.23456e-5 * (i + 1) for i in range(100)], "coverage_factor": 2.12345}}),
    "Gehalt, 20 Messungen und Referenz": ("calculate_content", {
        "method": "titration", "weights_mg": [250.123 + i for i in range(20)], "measurements": [13.8123 + i / 97 for i in range(20)],
        "factor_mg_per_ml": 18.0234, "blank_ml": 0.0512, "reference_weights_mg": [200.0] * 20, "reference_volumes_ml": [11.1] * 20}),
    "3D, 80 Schweratome (Alkan: die meisten H)": ("generate_3d", {"name_or_smiles": "C" * 80, "label": _BREIT[:120]}),
    "Energieprofil, 9 + 9 Punkte, volle Texte": ("generate_energy_profile", {
        "energies": [0.123456, 90.5, -10.25, 95.75, -20.5, 99.125, -30.75, 97.5, -200.5],
        "catalyzed_energies": [0.123456, 45.5, -10.25, 47.75, -20.5, 49.125, -30.75, 48.5, -200.5],
        "labels": [_BREIT[i:i + 40] for i in range(9)], "unit": _BREIT[:40], "title": _BREIT[:120],
        "quantity": "G"}),
    "Titration, 6 pKa, Indikator, volle Texte": ("generate_titration_curve", {
        "substance": _BREIT[:120], "pka_values": [0.5, 2, 4, 6, 8, 10], "c_acid": 0.1, "v_acid_ml": 25,
        "c_titrant": 0.1, "indicator": {"name": _BREIT[:40], "ph_range": [8.2, 10]}}),
    "Speziesverteilung, 6 pKa, 7 Beschriftungen": ("generate_species_distribution", {
        "substance": _BREIT[:120], "pka_values": [0.5, 2, 4, 6, 8, 10],
        "labels": [_BREIT[i:i + 40] for i in range(7)]}),
    "IR-Banden bei 195 Schweratomen": ("predict_spectrum", {
        "topic": "ir_bands", "structure": "OC(=O)" + "C(O)C(N)C(Cl)C(=O)" * 24}),
    "pH mit 6 pKa": ("calculate_ph", {"topic": "weak_acid", "concentration": 0.1, "pka_values": [1, 2, 3, 4, 5, 6]}),
    **{
        f"Spektrum {typ}, 20 Peaks, volle Texte": ("generate_spectrum", {
            "spectrum_type": typ, "title": _BREIT[:120],
            "peaks": [{"position": start + i * schritt, "intensity": 0.3 + 0.03 * i, "width": breite,
                       "label": _BREIT[i % 10:i % 10 + 40]} for i in range(20)]})
        for typ, start, schritt, breite in (
            ("nmr_13c", 5, 7, None), ("ir", 400, 160, None), ("raman", 200, 140, 15.5), ("nmr_1h", 0.2, 0.45, None),
            ("ms", 20, 6, None))
    },
    "DC-Platte, 6 Bahnen, 12 Flecken, volle Texte": ("generate_tlc", {
        "title": _BREIT[:120], "solvent": _BREIT[:40], "detection": _BREIT[:40],
        "lanes": [{"name": _BREIT[i:i + 20], "spots": [
            {"rf": 0.123 + 0.35 * j + 0.05 * i, "label": _BREIT[i + j:i + j + 20], "intensity": 0.55} for j in range(2)]}
            for i in range(6)]}),
    "DC-Platte, eine Bahn, 12 Flecken": ("generate_tlc", {
        "title": _BREIT[:120], "solvent": _BREIT[:40], "detection": _BREIT[:40],
        "lanes": [{"name": _BREIT[:20], "spots": [
            {"rf": round(0.07 * (j + 1), 3), "label": _BREIT[j:j + 20]} for j in range(12)]}]}),
    "Kalibrierung, 20 Standards, 20 Proben, volle Texte": ("generate_calibration_curve", {
        "concentrations": [i + 1.123456 for i in range(20)],
        "signals": [0.1 * i + 0.01 * (i % 3) + 0.0123456 for i in range(20)],
        "unknown_signals": [0.1 * i + 0.05 if i < 18 else 9.0 for i in range(20)],
        "substance": _BREIT[:120], "x_label": _BREIT[:40], "y_label": _BREIT[:40]}),
    "Kalibrierung, 20 Präparationen mit je zehn Verdünnungen": ("generate_calibration_curve", {
        "concentrations": list(range(20)), "signals": list(range(20)),
        "assay": {"unit": "mg/L", "samples": [
            {"readings": [i + 0.123456], "dilution_factors": [1.123456] * 10,
             "stock_ml": 100.1234, "sample_mg": 250.1234, "tablets": 2} for i in range(20)]},
        "substance": _BREIT[:120], "y_label": _BREIT[:40]}),
    "Kalibrierung, Diagnose mit 20 Intervallen und Aufstockungen": ("generate_calibration_curve", {
        "concentrations": list(range(20)), "signals": [i + .001 * (i % 3) for i in range(20)],
        "diagnostics": True,
        "assay": {"unit": "mg/L", "samples": [
            {"readings": [.12345 + .95 * i], "dilution_factors": [1.123456] * 10,
             "unspiked": .04, "spike_added": 2.12345,
             "stock_ml": 100.1234, "sample_mg": 250.1234, "tablets": 2} for i in range(20)]},
        "substance": _BREIT[:120], "y_label": _BREIT[:40]}),
    "PK, 40 Gaben oral, Fenster, voller Name": ("generate_pk_curve", {
        "dose_mg": 500.123, "vd_l": 40.5, "half_life_h": 100, "ka_per_h": 1.2, "bioavailability": 0.8,
        "tau_h": 0.5, "mec_mg_per_l": 5, "mtc_mg_per_l": 20, "drug": _BREIT[:120]}),
    "Dosis-Wirkung mit Antagonist, volle Texte": ("generate_dose_response", {
        "ec50": 10.123, "unit": _BREIT[:40], "hill": 0.7, "antagonist_concentration": 1000.5,
        "antagonist_kb": 1.25, "drug": _BREIT[:120]}),
    "Interner Standard mit 20 Messpaaren": ("generate_calibration_curve", {
        "concentrations": [1, 4, 9], "signals": [21, 81, 61], "blank_signal": 1, "diagnostics": True,
        "assay": {"unit": "mg/L", "internal_standard": {
            "concentrations": [1, 2, 3], "signals": [12, 22, 12], "blank": 2},
            "samples": [{"readings": [51, 101] * 10, "is_readings": [12, 22] * 10,
                         "is_concentration": 4, "dilution_factors": [3]}]},
    }),
    "Gehalt, 20 Messungen mit Referenztitration": ("calculate_content", {
        "method": "titration", "weights_mg": [150.0 + i * 0.37 for i in range(20)],
        "measurements": [8.3 + i * 0.011 for i in range(20)], "factor_mg_per_ml": 18.02,
        "reference_weights_mg": [100.0 + i for i in range(20)], "reference_volumes_ml": [5.5 + 0.05 * i for i in range(20)]}),
    "Lösung, Ausbeute mit 6 Edukten": ("calculate_solution", {
        "topic": "yield", "substance": "C" * 60 + "H" * 60, "reactants": ["CuSO4·5H2O"] * 6,
        "reactant_masses_g": [1.0] * 6, "coefficients": [1] * 7, "mass_g": 0.5}),
    "PK-Rechnung, Fließgleichgewicht": ("calculate_pharmacokinetics", {
        "topic": "steady_state", "dose_mg": 500, "vd_l": 40, "half_life_h": 6, "tau_h": 8, "time_h": 3}),
}


@pytest.mark.parametrize("modus", ["all", "ohne 3D"])
@pytest.mark.parametrize("fall", list(GROESSTE))
def test_groesster_erlaubter_fall_passt_in_ein_stueck(alle, ohne_3d, modus, fall):
    name, args = GROESSTE[fall]
    if modus == "ohne 3D" and name == "generate_3d":
        pytest.skip("generate_3d steht nicht auf der Ausrollliste")
    server = alle if modus == "all" else ohne_3d
    result = asyncio.run(server.call_tool(name, args))
    assert not result.is_error, result.content[0].text[:300]
    groesse = _leitung(result)
    assert groesse <= GESAMT_MAX, f"{fall}: {groesse:,} Zeichen (Deckel {GESAMT_MAX:,})"


# Reaktion: die Größe hängt an den Atomsorten, nicht nur an der Zahl. Ein Alltagsfall passt,
# ein beschriftungsreicher Fall an der Grenze wird abgelehnt — nie über 120.000 ausgeliefert.
GLUCOSE = "OC[C@H]1OC(O)[C@H](O)[C@@H](O)[C@@H]1O"
REAKTIONEN = {
    "Alltag: Penicillin G → Amoxicillin": {
        "reactants": ["CC1(C)S[C@@H]2[C@H](NC(=O)Cc3ccccc3)C(=O)N2[C@H]1C(=O)O"],
        "products": ["CC1(C)S[C@@H]2[C@H](NC(=O)[C@H](N)c3ccc(O)cc3)C(=O)N2[C@H]1C(=O)O"]},
    "Alltag: vier Glucosen": {"reactants": [GLUCOSE, GLUCOSE], "products": [GLUCOSE, GLUCOSE]},
    "Grenze: 6 Stoffe, 60 Schweratome, Keile und Ladungen": {
        # ohne Deckel 163.239 Zeichen (gemessen 11.12.2026)
        "reactants": ["O[C@@H](Cl)[C@H](Br)[C@@H](I)[N+](=O)[O-]"] * 3,
        "products": ["O[C@@H](Cl)[C@H](Br)[C@@H](I)[N+](=O)[O-]"] * 3,
        "conditions": _BREIT[:120] + "x" * 80, "conditions_below": _BREIT[:120] + "y" * 80, "name": _BREIT[:120]},
}


@pytest.mark.parametrize("fall", list(REAKTIONEN))
def test_reaktion_passt_oder_wird_abgelehnt(alle, fall):
    try:
        result = asyncio.run(alle.call_tool("generate_reaction", REAKTIONEN[fall]))
    except ToolError as exc:
        assert not fall.startswith("Alltag"), f"{fall}: abgelehnt ({exc})"
        assert "too large to show here" in str(exc)
        return
    groesse = _leitung(result)
    assert groesse <= GESAMT_MAX, f"{fall}: {groesse:,} Zeichen ausgeliefert (Deckel {GESAMT_MAX:,})"


# Stereo-Varianten (generate_molecule stereo_variants=True): bis zu 8 Isomere. Mit je einem
# Vorschaubild kam schon Ezetimib ohne Stereoangaben (30 Schweratome) auf 337.917 Zeichen
# (gemessen 11.12.2026), kompakt (remote_budget) noch auf 113.500 — über dem Deckel von 110.000. Gilt für beide Betriebsarten — der Server ohne Schalter ist der
# ausgelieferte und serialisiert seine Textkopie selbst.
_DREI_OFFENE = "OC(Cl)C(Br)C(I)"
STEREO_GROESSTE = {
    "Alltag: Ezetimib ohne Stereo (30 Schweratome, 8 Isomere)": (
        "OC(CCC1C(N(C1=O)c1ccc(F)cc1)c1ccc(O)cc1)c1ccc(F)cc1", ""),
    "Grenze: 200 Schweratome, 3 offene Zentren": (_DREI_OFFENE + "c1ccc2ccccc2c1" * 13 + "C" * 63, ""),
    "Grenze: 495 Zeichen Klammeratome, 120-Zeichen-Label": (
        _DREI_OFFENE + "[13CH2]" * 68 + "[2H]", _BREIT[:120]),
}


@pytest.mark.parametrize("modus", ["ohne Schalter", "all"])
@pytest.mark.parametrize("fall", list(STEREO_GROESSTE))
def test_stereo_varianten_passen_in_ein_stueck(modus, fall):
    smiles, label = STEREO_GROESSTE[fall]
    assert len(smiles) <= remote.MAX_INPUT_LENGTH
    server = create_remote_server() if modus == "ohne Schalter" else create_remote_server(("all",))
    result = asyncio.run(server.call_tool(
        "generate_molecule", {"name_or_smiles": smiles, "label": label, "stereo_variants": True}))
    assert not result.is_error, result.content[0].text[:300]
    data = result.structured_content
    assert len(data["candidates"]) == 8
    assert all(c["smiles"] and c["label"] for c in data["candidates"])
    # Ohne Bilder, und das Modell liest warum — alle oder keins, nie ein Teil.
    assert all(c["svg"] == "" for c in data["candidates"])
    assert "Previews are left out" in data["message"]
    groesse = _leitung(result)
    assert groesse <= GESAMT_MAX, f"{fall} ({modus}): {groesse:,} Zeichen (Deckel {GESAMT_MAX:,})"


@pytest.mark.parametrize("modus", ["ohne Schalter", "all"])
def test_pentose_behaelt_alle_acht_vorschaubilder(modus):
    """Seit der kompakten Zeichnung (remote_budget.compact_svg) passen 8 Bilder einer Aldopentose
    in ein Stück (97.210 Zeichen, gemessen 11.12.2026); vorher fielen alle weg."""
    server = create_remote_server() if modus == "ohne Schalter" else create_remote_server(("all",))
    result = asyncio.run(server.call_tool(
        "generate_molecule", {"name_or_smiles": "OCC(O)C(O)C(O)C=O", "stereo_variants": True}))
    data = result.structured_content
    assert len(data["candidates"]) == 8
    assert all("<svg" in c["svg"] for c in data["candidates"])
    assert "Previews are left out" not in data["message"]
    assert _leitung(result) <= GESAMT_MAX


@pytest.mark.parametrize("modus", ["ohne Schalter", "all"])
def test_kleine_stereo_auswahl_behaelt_ihre_vorschaubilder(modus):
    server = create_remote_server() if modus == "ohne Schalter" else create_remote_server(("all",))
    data = asyncio.run(server.call_tool(
        "generate_molecule", {"name_or_smiles": "CCC(C)O", "stereo_variants": True})).structured_content
    assert len(data["candidates"]) == 2
    assert all("<svg" in c["svg"] for c in data["candidates"])
    assert "Previews are left out" not in data["message"]


def test_groessendeckel_lehnt_ab_statt_zu_kuerzen(alle, monkeypatch):
    monkeypatch.setattr(remote, "MAX_RESULT_CHARS", 1_000)
    server = create_remote_server(("all",))
    with pytest.raises(ToolError, match=r"too large to show here \([\d,]+ characters; the limit is 1,000\)"):
        asyncio.run(server.call_tool("generate_energy_profile", {"energies": [0, 85, -40]}))
    # Auch generate_molecule hat seit 11.12.2026 einen Deckel (vorher stand hier „bleibt ohne
    # Deckel“): erst verkleinert es stufenweise, dann lehnt es ab (tests/test_remote_size.py).
    with pytest.raises(ToolError, match=r"too large to draw here \([\d,]+ characters; the limit is 1,000\)"):
        asyncio.run(server.call_tool("generate_molecule", {"name_or_smiles": "CCO"}))


# --- Log: nur registrierte Werkzeugnamen im Klartext --------------------------------------------


def test_log_filter_folgt_der_aktiven_werkzeugmenge(caplog):
    import logging

    entfernen = remote.install_log_privacy(("generate_molecule", "generate_3d"))
    try:
        with caplog.at_level(logging.DEBUG):
            log = logging.getLogger("mcp.server.mcpserver.server")
            log.info("Tool %r failed: %r", "generate_3d", "x")
            log.info("Tool %r failed: %r", "geheimstoff-4711", "x")
            log.info("Tool %r failed: %r", "calculate_ph", "x")
    finally:
        entfernen()
    assert "'generate_3d'" in caplog.text
    assert "geheim" not in caplog.text
    # Nicht registriert: bleibt verborgen, auch wenn es auf der Positivliste steht.
    assert "calculate_ph" not in caplog.text


# --- Datenschutzseite: stimmt für ein und für viele Werkzeuge -----------------------------------

# Wortlaut ohne Schalter (Stand 1cb3ae5): dieser Teil der Seite bleibt ohne Schalter Zeichen für Zeichen.
_EMPFANG_HEUTE = (
    "Only the arguments of a tool call: the compound name or structure string you asked Claude to draw, an "
    "optional label and display options. It does not receive your conversation, your files or your account "
    "details."
)
_RECHTSGRUNDLAGE_HEUTE = "Handling a tool call to return the requested structure is based on Art. 6(1)(b) GDPR"


def _datenschutzseite(tools) -> str:
    cfg = RemoteConfig(operator="Erika Mustermann", contact="kontakt-platzhalter", tools=tools)
    with TestClient(create_remote_app(cfg)) as client:
        antwort = client.get("/privacy")
    assert antwort.status_code == 200
    return " ".join(antwort.text.split())


def test_datenschutzseite_ohne_schalter_wie_heute():
    seite = _datenschutzseite(("generate_molecule",))
    assert _EMPFANG_HEUTE in seite
    assert _RECHTSGRUNDLAGE_HEUTE in seite
    for neu in ("pKa", "numbers", "on the server only", "calculation"):
        assert neu not in seite, neu


@pytest.mark.parametrize("tools", [REMOTE_TOOL_NAMES, OHNE_3D], ids=["all", "ohne 3D"])
def test_datenschutzseite_mit_schalter_nennt_zahlen_und_texte(tools):
    seite = _datenschutzseite(tools)
    assert _EMPFANG_HEUTE not in seite
    assert "the compound names or structure strings you asked Claude to draw" in seite
    # Je Werkzeug, was an Zahlen und Texten dazukommt — die Seite folgt der aktiven Menge.
    for erwartet in ("pKa values", "energies", "reaction conditions", "labels and titles", "display options"):
        assert erwartet in seite, erwartet
    assert "used on the server only and sent to no other service" in seite
    assert "to return the requested drawing or calculation" in seite
    assert _RECHTSGRUNDLAGE_HEUTE not in seite
    # Empfänger bleiben dieselben drei.
    for text in ("PubChem", "NCI Chemical Identifier Resolver", "UniProt", "sends it to no other service"):
        assert text in seite, text


def test_datenschutzseite_folgt_der_aktiven_menge():
    nur_ph = _datenschutzseite(("generate_molecule", "calculate_ph"))
    assert "pKa values" in nur_ph
    assert "energies" not in nur_ph and "reaction conditions" not in nur_ph


# --- Über HTTP ----------------------------------------------------------------------------------


def test_http_liefert_die_werkzeuge_aus_der_konfiguration():
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    with TestClient(create_remote_app(RemoteConfig(tools=REMOTE_TOOL_NAMES, rate_limit_requests=100))) as client:
        antwort = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=headers)
        assert antwort.status_code == 200, antwort.text
        assert [t["name"] for t in antwort.json()["result"]["tools"]] == list(REMOTE_TOOL_NAMES)
    with TestClient(create_remote_app(RemoteConfig())) as client:
        antwort = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=headers)
        assert [t["name"] for t in antwort.json()["result"]["tools"]] == ["generate_molecule"]


def test_beschriftungen_gehen_bereinigt_in_die_zeichnung(alle):
    """Die Längengrenze prüft den bereinigten Text, also muss auch der bereinigte gezeichnet werden."""
    polster = " " * 1000
    tlc = asyncio.run(alle.call_tool("generate_tlc", {
        "lanes": [{"name": polster + "SM", "spots": [{"rf": 0.4, "label": polster + "A"}]}]}))
    lane = tlc.structured_content["lanes"][0]
    assert lane["name"] == "SM" and lane["spots"][0]["label"] == "A"

    def spektrum(label):
        return asyncio.run(alle.call_tool("generate_spectrum", {
            "spectrum_type": "ir", "peaks": [{"position": 1700, "label": label}]})).structured_content

    def gleich(a, b):
        # matplotlib vergibt je Lauf andere clipPath-Kennungen gleicher Länge.
        return len(a["svg"]) == len(b["svg"]) and {**a, "svg": ""} == {**b, "svg": ""}

    assert gleich(spektrum(polster + "C=O"), spektrum("C=O"))

    def titration(name):
        return asyncio.run(alle.call_tool("generate_titration_curve", {
            "substance": "acetic acid", "pka_values": [4.76], "c_acid": 0.1, "v_acid_ml": 25,
            "c_titrant": 0.1, "indicator": {"name": name, "ph_range": [8.2, 10.0]}})).structured_content

    assert gleich(titration(polster + "phenolphthalein"), titration("phenolphthalein"))


def test_karl_fischer_beschreibung_nennt_den_titer(alle):
    """water_kf braucht titer_mg_per_ml, nicht titrant_concentration."""
    tools = {t.name: t for t in asyncio.run(alle.list_tools())}
    text = tools["calculate_content"].description
    kf = text[text.index('"water_kf"'):]
    assert "titer_mg_per_ml" in kf.split("weights_mg is in mg")[0]


# --- Startbeispiele (MCP-Prompts) und Zuständigkeit in den instructions ---------------------------
# Anlass (15.12.2026): viele Installationen, kaum Aufrufe. Ein Startbeispiel ist ein Klick, der sofort
# ein Panel öffnet. Es darf nur ein Werkzeug nennen, das gerade registriert ist, und nimmt keine
# Argumente: sonst erreichte über prompts/get eine Eingabe den Server, die /privacy nicht nennt.

BASIS_BEISPIELE = {
    "draw_caffeine": "generate_molecule",
    "plot_acetic_acid_titration": "generate_titration_curve",
    "draw_esterification": "generate_reaction",
    "plot_phosphoric_acid_species": "generate_species_distribution",
}
# Der Aufruf, den der Text des Beispiels beschreibt — mit SMILES statt Namen, damit der Test kein Netz braucht.
STARTBEISPIELE = {**BASIS_BEISPIELE, "compare_alcohols": "compare_molecules", "show_sn2": "generate_mechanism"}
STARTAUFRUFE = {
    "compare_alcohols": {"structures": ["CCO", "CCCO"]},
    "show_sn2": FAELLE["generate_mechanism"],
    "draw_caffeine": {"name_or_smiles": "Cn1c(=O)c2c(ncn2C)n(C)c1=O", "label": "Caffeine"},
    "plot_acetic_acid_titration": {
        "substance": "Acetic acid with NaOH", "pka_values": [4.76], "c_acid": 0.1, "v_acid_ml": 25, "c_titrant": 0.1},
    "draw_esterification": {"reactants": ["CC(=O)O", "CCO"], "products": ["CC(=O)OCC", "O"], "conditions": "H2SO4"},
    "plot_phosphoric_acid_species": {"substance": "Phosphoric acid", "pka_values": [2.15, 7.2, 12.35]},
}


def _beispiele(server) -> dict:
    return {p.name: p for p in asyncio.run(server.list_prompts())}


def _beispieltext(server, name: str) -> str:
    result = asyncio.run(server.get_prompt(name, {}))
    return "\n".join(m.content.text for m in result.messages)


@pytest.mark.parametrize(
    ("tools", "erwartet"),
    [
        (None, ["draw_caffeine"]),
        (("generate_molecule",), ["draw_caffeine"]),
        (("calculate_ph",), ["draw_caffeine"]),
        (("generate_reaction",), ["draw_caffeine", "draw_esterification"]),
        (OHNE_3D, list(BASIS_BEISPIELE)),
        (("all",), list(STARTBEISPIELE)),
    ],
)
def test_startbeispiele_folgen_der_aktiven_werkzeugmenge(tools, erwartet):
    server = create_remote_server(tools)
    assert list(_beispiele(server)) == erwartet


@pytest.mark.parametrize("tools", [None, ("calculate_ph",), ("generate_reaction",), OHNE_3D, ("all",)])
def test_startbeispiel_nennt_nur_ein_aktives_panel_werkzeug(tools):
    server = create_remote_server(tools)
    aktiv = set(active_remote_tools(",".join(tools)) if tools else ("generate_molecule",))
    beispiele = _beispiele(server)
    assert beispiele, "kein Startbeispiel"
    for name, prompt in beispiele.items():
        text = _beispieltext(server, name) + (prompt.description or "") + (prompt.title or "")
        genannt = {w for w in REMOTE_TOOL_NAMES if w in text} | set(
            re.findall(r"\b(?:generate|calculate|lookup|export|compare|batch|predict|save)_[a-z0-9_]+", text))
        assert genannt == {STARTBEISPIELE[name]}, (name, genannt)
        assert genannt <= aktiv, (name, genannt - aktiv)
        assert STARTBEISPIELE[name] in PANEL_TOOLS, name


def test_startbeispiele_nehmen_keine_argumente_und_beschreiben_statt_zu_werben(alle):
    from tests.test_server_taxonomy import SUPERLATIVES

    beispiele = _beispiele(alle)
    assert set(beispiele) == set(STARTBEISPIELE)
    for name, prompt in beispiele.items():
        assert not prompt.arguments, name
        assert prompt.title and prompt.description, name
        text = (_beispieltext(alle, name) + prompt.description).lower()
        for phrase in SUPERLATIVES:
            assert phrase.lower() not in text, (name, phrase)


@pytest.mark.parametrize("name", list(STARTBEISPIELE))
def test_startbeispiel_aufruf_oeffnet_ein_panel(alle, ohne_3d, name):
    host = ohne_3d if name in BASIS_BEISPIELE else alle
    # Gelistet auf dem ausgerollten Server, und der Aufruf, den sein Text beschreibt, liefert ein Panel.
    assert name in _beispiele(host)
    assert STARTBEISPIELE[name] in _beispieltext(host, name)
    result = asyncio.run(host.call_tool(STARTBEISPIELE[name], STARTAUFRUFE[name]))
    assert not result.is_error, name
    assert result.structured_content["remote"] is True


def test_instructions_nennen_zustaendigkeit_und_den_blossen_stoffnamen(alle, ohne_3d):
    eingefroren = create_remote_server().instructions or ""
    for text in (eingefroren, alle.instructions or "", ohne_3d.instructions or ""):
        assert "name no tool" in text
        assert 'a compound name on its own ("caffeine")' in text.lower()
        assert "generate_molecule" in text
        for wort in ("Use ", "whenever", "always", "must", "IMPORTANT", "pilot", "best", "most "):
            assert wort not in text, wort
    # Zuständig nur für das, was die aktive Liste kann.
    assert "reaction" not in eingefroren.lower() and "calculation" not in eingefroren.lower()
    for bereich in ("structures", "reactions", "lab work and spectra", "pharmacology", "bench calculations"):
        assert bereich in (ohne_3d.instructions or "").split("\n")[1], bereich
    nur_ph = create_remote_server(("calculate_ph",)).instructions or ""
    zeile = next(z for z in nur_ph.split("\n") if "name no tool" in z)
    assert "lab work and spectra" in zeile and "reactions" not in zeile and "pharmacology" not in zeile


def test_http_liefert_die_startbeispiele():
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    for cfg, erwartet in ((RemoteConfig(tools=OHNE_3D, rate_limit_requests=100), list(BASIS_BEISPIELE)),
                          (RemoteConfig(), ["draw_caffeine"])):
        with TestClient(create_remote_app(cfg)) as client:
            antwort = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "prompts/list"}, headers=headers)
            assert antwort.status_code == 200, antwort.text
            assert [p["name"] for p in antwort.json()["result"]["prompts"]] == erwartet


def test_datenschutzseite_nennt_3d_schluessel_nur_mit_3d():
    sentence = (
        "If you enter a structure on its own as SMILES or InChI, "
        "neither the structure nor its InChIKey is sent."
    )
    page = _datenschutzseite(tuple(REMOTE_TOOL_NAMES))
    section = page.split("What leaves the server")[1].split("What is stored")[0]
    assert section.count(sentence) == 1
    assert sentence not in _datenschutzseite(("generate_molecule",))
    assert sentence not in _datenschutzseite(tuple(t for t in REMOTE_TOOL_NAMES if t != "generate_3d"))


def test_3d_datenfluss_und_speicherung():
    from pathlib import Path

    doc = (Path(__file__).parents[1] / "docs/remote-deployment.md").read_text()
    flow = doc.split("## Data flow")[1].split("## Verification")[0]
    assert "generate_3d" in flow and "InChIKey" in flow and "PubChem" in flow
    assert "no shared cross-user result cache" not in doc
    assert "for up to five minutes" in " ".join(flow.split())
    for tools in (("generate_molecule",), tuple(REMOTE_TOOL_NAMES)):
        page = " ".join(_datenschutzseite(tools).split())
        assert "only a valid SMILES or a standard InChI" in page
        assert "whole entry" in page and "label" in page
        for example in ("CCCCNCCClbatch7", "PhCCNMe", "CCO reference"):
            assert example in page
        assert "The server's log records" in page
        assert "The log does not contain compound names or structures" in page
    assert "together with the structure" in page and "without your label" in page
    assert "64 recently calculated models" in _datenschutzseite(tuple(REMOTE_TOOL_NAMES))
    assert "64 recently calculated models" not in _datenschutzseite(tuple(t for t in REMOTE_TOOL_NAMES if t != "generate_3d"))


def test_headerwarnung_ohne_eingabe(caplog):
    import logging

    remove = remote.install_log_privacy()
    try:
        logging.getLogger("urllib3.connectionpool").warning(
            "Failed to parse headers (url=%s): %s", "https://example.org/ELN-4711", "ELN-4711"
        )
    finally:
        remove()
    assert "Failed to parse headers" in caplog.text
    assert "ELN-4711" not in caplog.text


def test_hosted_comparison_describes_limits(alle):
    text = next(t["description"] for t in _tool_list(alle) if t["name"] == "compare_molecules")
    assert "stereochemistry" in text
    assert "no partial" in text
    assert text.count("Not this tool for:") == 2


def test_hosted_sn2_names_starter_partner(alle):
    text = next(t["description"] for t in _tool_list(alle) if t["name"] == "generate_mechanism")
    sn2 = text.split("SN2")[-1]
    assert "hydroxide" in sn2 and "phenoxide" in sn2
    assert text.count("Not this tool for:") == 2


ZAEUNE = {
    "generate_molecule": {"compare_molecules", PROTEIN},
    "generate_3d": {PROTEIN},
    PROTEIN: {"generate_molecule", "generate_3d"},
    "generate_reaction": {"compare_molecules", "generate_mechanism"},
    "generate_energy_profile": {"generate_mechanism"},
    "compare_molecules": {"generate_molecule", "generate_reaction"},
    "generate_mechanism": {"generate_reaction", "generate_energy_profile"},
}


@pytest.mark.parametrize("name", list(ZAEUNE))
def test_grenzen_nennen_nur_aktive_gegenstuecke(alle, name):
    for host in (alle, create_remote_server((name,))):
        desc = {t["name"]: t["description"] for t in _tool_list(host)}
        for other in ZAEUNE[name]:
            assert (other in desc[name]) == (other in desc)
        assert len(desc[name].encode()) < 2048


@pytest.mark.parametrize("name,word,field", [
    ("compare_molecules", "comparison", "comparison labels"),
    ("generate_mechanism", "mechanism", "mechanism family"),
])
def test_opt_in_changes_only_its_own_text(name, word, field):
    assert word not in create_remote_server(VORHER).instructions
    assert field not in _datenschutzseite(VORHER)
    assert word in create_remote_server((name,)).instructions
    assert field in _datenschutzseite(("generate_molecule", name))


def test_mechanismus_knopf_nur_fuer_lieferbare_familien(alle):
    def molecule(host, text):
        return asyncio.run(host.call_tool("generate_molecule", {"name_or_smiles": text})).structured_content

    assert not molecule(create_remote_server(VORHER), "CCBr").get("followUpMechanisms")
    assert "sn2" in molecule(alle, "CCBr")["followUpMechanisms"]
    assert not molecule(alle, "C" * 24 + "Br").get("followUpMechanisms")


@pytest.mark.parametrize("name,args,reason", [
    ("compare_molecules", {"structures": ["C"] * 3}, "exactly two"),
    ("compare_molecules", {"structures": ["C" * 61, "C"]}, "60 heavy"),
    ("compare_molecules", {"structures": ["CC", "C"], "labels": ["A"]}, "label"),
    ("compare_molecules", {"structures": ["CC", "C"], "labels": ["A" * 41, "B"]}, "40"),
    ("compare_molecules", {"structures": ["CC", "C"], "title": "a" * 121}, "120"),
    ("generate_mechanism", {"reaction_type": "sn2", "substrates": []}, "exactly two"),
    ("generate_mechanism", {"reaction_type": "sn2", "substrates": ["C" * 29 + "Br", "[OH-]"]}, "30 heavy"),
    ("generate_mechanism", {"reaction_type": "sn2", "substrates": ["CCBr", "[OH-]"], "current_step": -1},
     "current_step"),
])
def test_paargrenzen(alle, name, args, reason):
    with pytest.raises(ToolError, match=reason):
        asyncio.run(alle.call_tool(name, args))


@pytest.mark.parametrize("family,pair", [
    ("sn2", ["CCBr", "[OH-]"]), ("sn1", ["CC(C)(C)Br", "O"]),
    ("e2", ["CCBr", "[OH-]"]), ("e1", ["CC(C)(C)Br", "O"]),
    ("addition_hx", ["CC=C", "Br"]), ("fischer_ester", ["CC(=O)O", "CCO"]),
    ("ester_hydrolysis_base", ["CC(=O)OCC", "[OH-]"]),
])
def test_gehostete_schritte_bleiben_vollstaendig(alle, family, pair, netz_gesperrt):
    from chempane.mechanism_substrate import build_steps

    result = asyncio.run(alle.call_tool("generate_mechanism", {"reaction_type": family, "substrates": pair}))
    data = result.structured_content
    assert data["substrates_drawn"] and not data["fallback_reason"]
    assert len(data["steps"]) == len(build_steps(family, pair))
    assert all("<svg" in step["svg"] for step in data["steps"])
    assert _leitung(result) < 110_000
    assert not netz_gesperrt


def test_abgebrochene_suche_zeigt_keinen_teiltreffer(alle, monkeypatch):
    from types import SimpleNamespace

    from rdkit.Chem import rdFMCS

    from chempane import image_export

    def stop(mols, timeout):
        assert timeout == 1
        return SimpleNamespace(canceled=True, smartsString="C")

    monkeypatch.setattr(image_export, "_MCS_LAST", [])
    monkeypatch.setattr(rdFMCS, "FindMCS", stop)
    with pytest.raises(ToolError, match="timed out"):
        asyncio.run(alle.call_tool("compare_molecules", FAELLE["compare_molecules"]))
    assert not image_export._MCS_LAST


def test_keine_vorlage_bei_fehler(alle, monkeypatch):
    from chempane import mechanism_substrate

    def fail(*args):
        raise RuntimeError("private path")

    monkeypatch.setattr(mechanism_substrate, "build_steps", fail)
    with pytest.raises(ToolError, match="could not be drawn") as exc:
        asyncio.run(alle.call_tool("generate_mechanism", FAELLE["generate_mechanism"]))
    assert "private path" not in str(exc.value)


@pytest.mark.parametrize("name,field", [("compare_molecules", "structures"), ("generate_mechanism", "substrates")])
def test_struktur_mit_etikett_auch_mit_klammern_lokal_abgelehnt(alle, name, field, netz_gesperrt):
    args = {**FAELLE[name], field: ["CC(=O)O sample 3", "CCO"]}
    with pytest.raises(ToolError, match="label"):
        asyncio.run(alle.call_tool(name, args))
    assert not netz_gesperrt


@pytest.mark.parametrize("name", NEU)
def test_kein_abschneiden_ueber_dem_limit(name, monkeypatch):
    monkeypatch.setattr(remote, "MAX_RESULT_CHARS", 500)
    with pytest.raises(ToolError, match="too large"):
        asyncio.run(create_remote_server(("all",)).call_tool(name, FAELLE[name]))


def test_vergleich_ohne_geteilten_cache(alle, monkeypatch):
    from chempane import image_export

    monkeypatch.setattr(image_export, "_MCS_LAST", [])
    result = asyncio.run(alle.call_tool("compare_molecules", {"structures": ["CCO", "CCN"], "labels": ["Öl", "B"]}))
    assert "<svg" in result.structured_content["svg"]
    assert not image_export._MCS_LAST


def test_no_button_for_oversized_fischer_steps(alle, netz_gesperrt):
    with pytest.raises(ToolError, match="too large"):
        asyncio.run(alle.call_tool("generate_mechanism", {
            "reaction_type": "fischer_ester", "substrates": ["CC(=O)O", "CCCCCCO"]}))
    alcohol = asyncio.run(alle.call_tool("generate_molecule", {"name_or_smiles": "CCCCCCO"}))
    assert "fischer_ester:alcohol" not in alcohol.structured_content.get("followUpMechanisms", [])
    assert not netz_gesperrt


@pytest.mark.parametrize("name", NEU)
def test_limit_is_exclusive(name, alle, monkeypatch):
    # Ohne die Datenblöcke (W24, W25): die ließe der Server an der Grenze erst weg (test_mechanism_arrows.py,
    # test_comparison_points.py)
    monkeypatch.setattr(remote.mechanism_arrows, "embed", lambda svg, found: svg)
    monkeypatch.setattr("chempane.comparison_points.differences", lambda *_: [])
    args = FAELLE[name]
    exact = _leitung(asyncio.run(alle.call_tool(name, args)))
    monkeypatch.setattr(remote, "MAX_RESULT_CHARS", exact)
    with pytest.raises(ToolError, match="too large"):
        asyncio.run(create_remote_server(("all",)).call_tool(name, args))


@pytest.mark.parametrize("name", NEU)
def test_explicit_hydrogen_graph_is_bounded(alle, name):
    key = "substrates" if name == "generate_mechanism" else "structures"
    args = {**FAELLE[name], key: [".".join(["[2H]"] * 61), "CC"]}
    with pytest.raises(ToolError, match="explicit atoms"):
        asyncio.run(alle.call_tool(name, args))


@pytest.mark.parametrize("name,args", [
    ("compare_molecules", {"structures": ["N" * 24, "O" * 24], "labels": ["1" * 40, "2" * 40], "title": "T" * 120}),
    ("generate_mechanism", {"reaction_type": "fischer_ester", "substrates": ["CC(=O)O", "CCCCCCCO"]}),
])
def test_pair_near_wire_limit(alle, name, args):
    result = asyncio.run(alle.call_tool(name, args))
    assert not result.is_error and _leitung(result) < 110_000
    assert result.structured_content == json.loads(result.content[0].text)


def test_larger_structure_comparison_uses_ring_scaffold(alle, monkeypatch):
    from rdkit.Chem import rdFMCS

    find = rdFMCS.FindMCS
    seen = []

    def spy(mols, **kwargs):
        seen.append(kwargs)
        return find(mols, **kwargs)

    monkeypatch.setattr(rdFMCS, "FindMCS", spy)
    pair = ["C" * 35 + "c1ccccc1", "C" * 31 + "c1ccccc1"]
    result = asyncio.run(alle.call_tool("compare_molecules", {"structures": pair}))
    assert 0 < _leitung(result) < 110_000
    assert seen == [{"timeout": 1, "ringMatchesRingOnly": True}]


@pytest.mark.parametrize("pair", [["N" * 45, "O" * 45], ["N" * 60, "O" * 60]])
def test_atom_allowance_does_not_override_result_size(alle, pair):
    with pytest.raises(ToolError, match="too large to show here"):
        asyncio.run(alle.call_tool("compare_molecules", {"structures": pair}))


@pytest.mark.parametrize("pair", [["BrCc1ccccc1", "[O-]c1ccccc1"], ["C" * 12 + "Br", "[OH-]"]])
def test_larger_sn2_pairs_fit(alle, pair):
    result = asyncio.run(alle.call_tool("generate_mechanism", {"reaction_type": "sn2", "substrates": pair}))
    assert _leitung(result) < 110_000 and result.structured_content["substrates_drawn"]


def test_mechanism_limit_does_not_claim_resolution_failure(alle):
    with pytest.raises(ToolError, match="heavy atoms") as error:
        asyncio.run(alle.call_tool("generate_mechanism", {
            "reaction_type": "sn2", "substrates": ["C" * 29 + "Br", "[OH-]"]}))
    assert "could not be resolved" not in str(error.value)


def test_preview_stops_after_time_allowance(monkeypatch):
    clock = [0.0]
    calls = []
    real = remote._hosted_steps

    def slow(*args):
        calls.append(args[0])
        clock[0] += 0.1
        return real(*args)

    from types import SimpleNamespace
    monkeypatch.setattr(remote, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(remote, "_hosted_steps", slow)
    assert remote._hosted_follow_ups("CCBr", REMOTE_TOOL_NAMES) == ["sn2"]
    assert calls == ["sn2"]
    assert not remote._hosted_follow_ups("C" * 28 + "Br", REMOTE_TOOL_NAMES)
    assert calls == ["sn2"]


def test_sn2_starter_uses_two_standalone_structures(fly_liste):
    server = create_remote_server()
    text = _beispieltext(server, "show_sn2")
    assert "`" not in text
    substrates = [word for word in text.split() if word in ("CCBr", "[OH-]")]
    assert substrates == ["CCBr", "[OH-]"]
    assert "concerted" in text
    result = asyncio.run(server.call_tool("generate_mechanism", {"reaction_type": "sn2", "substrates": substrates}))
    assert len(result.structured_content["steps"]) == 3

def test_protein_disclosure():
    page = _datenschutzseite(REMOTE_TOOL_NAMES)
    for service in ("UniProt", "PDBe", "RCSB", "AlphaFold DB"):
        assert service in page
    assert "two structures are cached" in page
    assert "AlphaFold DB" not in _datenschutzseite(VORHER)
