"""Eingaben der Kurven für das Panel (W27): Rundlauf, Bereiche, `redraw_plot` ohne Dateien, Sonderfälle."""

import asyncio
import json
import os
import random
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from chempane import plot_inputs, remote, server

TITRATION, SPECIES = "generate_titration_curve", "generate_species_distribution"
PK, DOSE = "generate_pk_curve", "generate_dose_response"
BASIS = {
    TITRATION: dict(substance="Acetic acid with NaOH", pka_values=[4.76], c_acid=0.1, v_acid_ml=25.0, c_titrant=0.1),
    SPECIES: dict(substance="Citric acid", pka_values=[3.13, 4.76, 6.4]),
    PK: dict(dose_mg=500.0, vd_l=40.0, ke_per_h=0.15, ka_per_h=1.2, bioavailability=0.8, tau_h=8.0, mec_mg_per_l=5.0, mtc_mg_per_l=20.0),
    DOSE: dict(ec50=10.0, unit="nM", antagonist_concentration=100.0, antagonist_kb=10.0),
}


@pytest.fixture(scope="module")
def gehostet():
    return remote.create_remote_server(("all",))


@pytest.fixture(scope="module")
def lokal():
    return server.create_server("full")


@pytest.fixture(autouse=True)
def feste_kennungen(monkeypatch):
    """matplotlib würfelt Kennungen im SVG (clipPath, Marker); mit festem Salz ist gleich auch bytegleich."""
    import matplotlib

    monkeypatch.setitem(matplotlib.rcParams, "svg.hashsalt", "W27")


def _hosted(srv, tool, args):
    return asyncio.run(srv.call_tool(tool, args)).structured_content


def _redraw(srv, tool, args):
    result = asyncio.run(srv.call_tool("redraw_plot", {"tool": tool, "arguments": args}))
    [block] = result.content
    assert result.structured_content is None  # sonst liefe das SVG zweimal über die Leitung
    return json.loads(block.text)


def _zufall(rng: random.Random, tool: str) -> dict:
    """Ein gültiger Aufruf, mit und ohne die wahlfreien Angaben."""
    def log(lo, hi):
        return float(f"{10 ** rng.uniform(lo, hi):.{rng.randint(1, 5)}g}")

    pka = sorted(round(rng.uniform(-2, 15), rng.randint(0, 3)) for _ in range(rng.randint(1, 6)))
    if tool == TITRATION:
        args = dict(substance=rng.choice(["Acetic acid", "", "H$_3$PO$_4$", "<b>&"]), pka_values=pka, c_acid=log(-4, 1),
                    v_acid_ml=log(-1, 3), c_titrant=log(-4, 1))
        if rng.random() < 0.3:
            args["indicator"] = {"name": "Phenolphthalein", "ph_range": [8.2, 10.0]}
    elif tool == SPECIES:
        args = dict(substance="Säure", pka_values=pka)
        if rng.random() < 0.3:
            args["labels"] = [f"S{i}" for i in range(len(pka) + 1)]
    elif tool == PK:
        vd, ke = log(0, 3), log(-2, 0.5)
        args = dict(dose_mg=log(-1, 4), vd_l=vd, drug=rng.choice(["", "Theophylline"]))
        args |= rng.choice([{"ke_per_h": ke}, {"half_life_h": 0.693 / ke}, {"clearance_l_per_h": ke * vd},
                            {"ke_per_h": ke, "clearance_l_per_h": ke * vd}])
        if rng.random() < 0.6:
            args |= {"ka_per_h": log(-2, 1), "bioavailability": round(rng.uniform(0.01, 1), 2)}
        if rng.random() < 0.5:
            args["tau_h"] = log(0, 2)
        if rng.random() < 0.4:
            args |= {"mec_mg_per_l": (mec := log(-2, 1)), "mtc_mg_per_l": mec * 3}
    else:
        args = dict(ec50=log(-3, 4), unit=rng.choice(["nM", "µM", "<i>"]), emax=rng.choice([100.0, 80.0, 1.0]),
                    hill=round(rng.uniform(0.3, 4), 1))
        if rng.random() < 0.6:
            args |= {"antagonist_concentration": rng.choice([0.0, log(-2, 4)]), "antagonist_kb": log(-2, 4)}
    return args


@pytest.mark.parametrize("tool", list(BASIS))
def test_rundlauf_dieselben_eingaben_ergeben_dieselbe_payload(gehostet, lokal, tool):
    rng = random.Random(f"W27 {tool}")
    # Im Gate eine Stichprobe; RUNDLAUF=150 prüft 600 Aufrufe (gemessen: rund zwei Minuten)
    for _ in range(int(os.environ.get("RUNDLAUF", "12"))):
        args = _zufall(rng, tool)
        erst = _hosted(gehostet, tool, args)
        zurueck = json.loads(json.dumps(erst["inputs"]))  # so kommt es im Panel an
        assert zurueck["tool"] == tool
        assert _hosted(gehostet, tool, zurueck["arguments"]) == erst, args
        ohne_dateien = _redraw(lokal, tool, zurueck["arguments"])
        assert ohne_dateien.pop("files") == {}
        assert {k: erst[k] for k in ohne_dateien} == ohne_dateien, args


@pytest.mark.parametrize("tool", list(BASIS))
def test_felder_passen_zum_aufruf(tool):
    rng = random.Random(f"Felder {tool}")
    for _ in range(300):
        inputs = plot_inputs.describe(tool, **{"unit": "nM", "emax": 100.0, "hill": 1.0, "bioavailability": 1.0, **_zufall(rng, tool)})
        werte = inputs["arguments"]
        ids = [(f["name"], f.get("index")) for f in inputs["fields"]]
        assert len(set(ids)) == len(ids)
        for f in inputs["fields"]:
            wert = werte[f["name"]] if "index" not in f else werte[f["name"]][f["index"]]
            assert f["min"] < f["max"] and f["symbol"] and f["label"]
            assert ("log" in f) != ("step" in f)
            if wert or "step" in f:  # [B] = 0 liegt unter jeder Zehnerpotenz
                assert f["min"] <= wert <= f["max"], (f, wert)
            if "log" in f:
                assert f["min"] > 0
            assert all(name in werte and name != f["name"] for name in f.get("replaces", []))


@pytest.mark.parametrize("hill", [0.05, 0.1, 0.3, 0.9, 1.0, 4.5])
def test_regler_fuer_hill_beginnt_nicht_bei_null(gehostet, hill):
    """Hill 0,3 zog den Bereich auf 0 auf, und 0 lehnt der Server ab (Abnahme W27)."""
    [feld] = [f for f in _hosted(gehostet, DOSE, {**BASIS[DOSE], "hill": hill})["inputs"]["fields"] if f["name"] == "hill"]
    assert (feld["min"], feld["max"]) == (min(hill, 0.1), 5)
    assert _hosted(gehostet, DOSE, {**BASIS[DOSE], "hill": feld["min"]})["svg"]


@pytest.mark.parametrize("args,namen", [
    ({**BASIS[PK]}, ["dose_mg", "vd_l", "ke_per_h", "ka_per_h", "bioavailability", "tau_h", "mec_mg_per_l", "mtc_mg_per_l"]),
    (dict(dose_mg=500, vd_l=40, half_life_h=4.6), ["dose_mg", "vd_l", "half_life_h"]),
    (dict(dose_mg=500, vd_l=40, clearance_l_per_h=6), ["dose_mg", "vd_l", "clearance_l_per_h"]),
])
def test_nur_was_angegeben_war(gehostet, args, namen):
    assert [f["name"] for f in _hosted(gehostet, PK, args)["inputs"]["fields"]] == namen


def test_doppelt_angegebene_groesse_laesst_sich_aendern(gehostet):
    args = dict(dose_mg=500, vd_l=40, ke_per_h=0.15, half_life_h=4.62, clearance_l_per_h=6)
    felder = {f["name"]: f for f in _hosted(gehostet, PK, args)["inputs"]["fields"]}
    assert "half_life_h" not in felder and "clearance_l_per_h" not in felder
    for name, wert in (("ke_per_h", 0.3), ("vd_l", 80)):
        with pytest.raises(ToolError, match="contradict"):
            _hosted(gehostet, PK, {**args, name: wert})
        rest = {k: v for k, v in args.items() if k not in felder[name]["replaces"]}
        assert _hosted(gehostet, PK, {**rest, name: wert})["svg"]


@pytest.mark.parametrize("tool,aenderung,meldung", [
    (TITRATION, {"pka_values": [6.6, 6.4]}, "must be ascending"), (TITRATION, {"c_acid": -0.1}, "must be positive"),
    (TITRATION, {"c_acid": 0}, "must be positive"), (PK, {"mec_mg_per_l": 20.0}, "must lie below"),
    (PK, {"bioavailability": 1.2}, "Give 0.8 for 80 %"), (PK, {"tau_h": 1e-300}, "too extreme"), (PK, {"tau_h": 0}, "greater than zero"),
    (DOSE, {"hill": 100}, "too extreme"), (DOSE, {"antagonist_concentration": 1e300}, "too extreme"),
    (DOSE, {"antagonist_kb": 0}, "greater than 0"), (SPECIES, {"pka_values": [5, 3]}, "must be ascending"),
])
def test_ungueltiges_meldet_der_server_in_worten(gehostet, lokal, tool, aenderung, meldung):
    args = {**BASIS[tool], **aenderung}
    with pytest.raises(ToolError, match=meldung) as gehostet_sagt:
        _hosted(gehostet, tool, args)
    with pytest.raises(ToolError, match=meldung) as lokal_sagt:
        _redraw(lokal, tool, args)
    # Neben dem Feld steht derselbe Satz, gleich welcher Server ihn sagt
    assert str(gehostet_sagt.value).split(": ", 1)[1] == str(lokal_sagt.value).split(": ", 1)[1]


@pytest.mark.parametrize("aenderung", [{"ka_per_h": 0.15}, {"ka_per_h": 0.1500000001}, {"ka_per_h": 0.05}, {"tau_h": 0.01}, {"tau_h": 1000}])
def test_ka_gleich_ke_und_extremes_tau_bleiben_gezeichnet(gehostet, aenderung):
    data = _hosted(gehostet, PK, {**BASIS[PK], **aenderung})
    assert "nan" not in " ".join(data["notes"]) and data["svg"].count("<path") > 3


def test_kein_antagonist_zeichnet_eine_kurve(gehostet):
    data = _hosted(gehostet, DOSE, {**BASIS[DOSE], "antagonist_concentration": 0})
    b = next(f for f in data["inputs"]["fields"] if f["name"] == "antagonist_concentration")
    assert (b["min"], b["max"]) == (0.1, 10000)  # nach KB
    assert "dose ratio r = 1 " in data["notes"][1]


# --- redraw_plot: kein Schreiben, nur bekannte Werkzeuge ----------------------------------------------


def test_redraw_plot_schreibt_nichts(lokal, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "PLOT_DIR", tmp_path / "plots")
    for tool, args in BASIS.items():
        asyncio.run(lokal.call_tool(tool, args))
    vorher = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted((tmp_path / "plots").iterdir())}
    assert len(vorher) == 8

    def verboten(*_a, **_k):
        raise AssertionError("redraw_plot schreibt")

    monkeypatch.setattr(server, "write_files", verboten)
    monkeypatch.setattr(Path, "write_bytes", verboten)
    monkeypatch.setattr(Path, "write_text", verboten)
    for tool, args in BASIS.items():
        felder = _redraw(lokal, tool, args)["inputs"]["fields"]
        assert _redraw(lokal, tool, {**args, felder[-1]["name"]: [5.0] if tool == TITRATION else args[felder[-1]["name"]]})["svg"]
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted((tmp_path / "plots").iterdir())} == vorher


@pytest.mark.parametrize("tool,args,meldung", [
    ("save_png", {}, "tool"), ("generate_molecule", {"name_or_smiles": "CCO"}, "tool"),
    (TITRATION, {**BASIS[TITRATION], "formats": ["png"]}, "formats"), (TITRATION, {**BASIS[TITRATION], "c_acid": "viel"}, "c_acid"),
    (TITRATION, {"substance": "x"}, "pka_values"), (TITRATION, {**BASIS[TITRATION], "c_acid": float("nan")}, "not a finite number"),
    # Als Text getarnt: erst die Typprüfung im Werkzeug macht daraus eine Zahl (Fremdprüfung 0.17.0)
    (TITRATION, {**BASIS[TITRATION], "c_titrant": "inf"}, "c_titrant is not a finite number"),
    (TITRATION, {**BASIS[TITRATION], "pka_values": ["nan"]}, r"pka_values\[0\] is not a finite number"),
    (PK, {**BASIS[PK], "tau_h": "inf"}, "tau_h is not a finite number"),
])
def test_redraw_plot_nimmt_nur_echte_aufrufe(lokal, tool, args, meldung):
    with pytest.raises(ToolError, match=meldung):
        _redraw(lokal, tool, args)


def test_gehostet_gibt_es_das_werkzeug_nicht(gehostet):
    assert "redraw_plot" not in {t.name for t in asyncio.run(gehostet.list_tools())}


@pytest.mark.parametrize("tool", list(BASIS))
def test_dateien_und_bild_wie_vor_w27(lokal, tool, tmp_path, monkeypatch):
    """Das Feld kommt dazu, sonst ändert sich nichts: Datei-SVG ohne Eingaben, Payload sonst wie ihre Oberklasse."""
    monkeypatch.setattr(server, "PLOT_DIR", tmp_path)
    data = asyncio.run(lokal.call_tool(tool, BASIS[tool])).structured_content
    assert set(data) == {"type", "name", "subtitle", "svg", "files", "notes", "inputs"}
    assert "inputs" not in Path(data["files"]["svg"]).read_text(encoding="utf-8")


# --- Größter Fall, auch an den Enden der Regler ---------------------------------------------------------

GROSS = {
    TITRATION: dict(substance="Ä" * 120, pka_values=[0.9, 1.6, 2.0, 2.7, 6.2, 10.3], c_acid=0.01, v_acid_ml=20.0, c_titrant=0.1,
                    indicator={"name": "Ü" * 40, "ph_range": [8.2, 10.0]}),
    SPECIES: dict(substance="Ä" * 120, pka_values=[0.9, 1.6, 2.0, 2.7, 6.2, 10.3], labels=["Ö" * 40] * 7),
    PK: dict(dose_mg=500.0, vd_l=40.0, ke_per_h=0.15, ka_per_h=1.2, bioavailability=0.8, tau_h=0.5, mec_mg_per_l=5.0, mtc_mg_per_l=200.0, drug="Ä" * 120),
    DOSE: dict(ec50=10.0, unit="µ" * 40, hill=2.0, antagonist_concentration=100.0, antagonist_kb=10.0, drug="Ä" * 120),
}


@pytest.mark.parametrize("tool", list(GROSS))
def test_groesster_fall_bleibt_unter_der_grenze(gehostet, tool):
    """Gemessen wie in test_remote_tools: das ganze Ergebnis, ASCII-maskiert. Abgelehnte Randwerte zählen nicht."""
    args, groesste, gezeichnet = GROSS[tool], 0, 0
    felder = _hosted(gehostet, tool, args)["inputs"]["fields"]
    for f in felder:
        for wert in (f["min"], f["max"]):
            neu = json.loads(json.dumps(args))
            if "index" in f:
                neu[f["name"]][f["index"]] = wert
            else:
                neu[f["name"]] = wert
            try:
                result = asyncio.run(gehostet.call_tool(tool, neu))
            except ToolError as exc:
                assert "must" in str(exc), exc  # nur fachliche Ablehnung, nie „zu groß“
                continue
            gezeichnet += 1
            groesste = max(groesste, remote.result_size(result))
    print(f"{tool}: {groesste:,} Zeichen")
    assert gezeichnet >= 2 and groesste < 110_000  # pKa-Ränder stoßen an den Nachbarn
