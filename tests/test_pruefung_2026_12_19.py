"""Befunde der Werkzeugprüfung vom 19.12.2026, je ein Test pro Befund.

Jedes Werkzeug wurde mit Normal-, Rand- und Fehleingaben aufgerufen und gegen von Hand
nachgerechnete Werte geprüft. Was dabei falsch oder unleserlich herauskam, steht hier.
"""
import asyncio
import re

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from chempane.remote import create_remote_server
from chempane.server import create_server


@pytest.fixture(autouse=True)
def _ausgabe_in_tmp(monkeypatch, tmp_path):
    """Die lokalen Zeichenwerkzeuge schreiben Dateien — hier nach tmp, nie in den echten Ordner."""
    import chempane.server as server

    for name in ("REACTION_DIR", "OUTPUT_DIR", "SPECTRUM_DIR", "TLC_DIR", "SCOPE_DIR", "ANKI_DIR",
                 "PLOT_DIR", "THREED_DIR", "PROTEIN_DIR"):
        monkeypatch.setattr(server, name, tmp_path / name.lower())


@pytest.fixture(scope="module")
def full():
    return create_server("full")


@pytest.fixture(scope="module")
def hosted():
    return create_remote_server(("all",))


def _text(server, tool, **args) -> str:
    result = asyncio.run(server.call_tool(tool, args))
    content = result[0] if isinstance(result, tuple) else result.content
    return "".join(getattr(c, "text", "") or "" for c in content)


def _data(server, tool, **args) -> dict:
    result = asyncio.run(server.call_tool(tool, args))
    if isinstance(result, tuple):
        return result[1]
    return result.structured_content


def _error(server, tool, **args) -> str:
    with pytest.raises(ToolError) as caught:
        asyncio.run(server.call_tool(tool, args))
    return str(caught.value)


# --- Nicht-endliche Zahlen -------------------------------------------------------------------

@pytest.mark.parametrize("wert", [float("nan"), float("inf"), float("-inf")])
@pytest.mark.parametrize("srv", ["full", "hosted"])
def test_nicht_endliche_zahl_wird_abgelehnt(request, srv, wert):
    """Vorher: calculate_ph(strong_acid, nan) antwortete "pH = nan", inf "pH = -inf"."""
    server = request.getfixturevalue(srv)
    meldung = _error(server, "calculate_ph", topic="strong_acid", concentration=wert)
    assert "concentration" in meldung and "finite" in meldung


def test_nicht_endliche_zahl_in_liste_wird_abgelehnt(full):
    meldung = _error(full, "generate_titration_curve", substance="x", pka_values=[4.76, float("nan")],
                     c_acid=0.1, v_acid_ml=25, c_titrant=0.1)
    assert "pka_values" in meldung and "finite" in meldung


def test_nicht_endliche_zahl_im_objekt_wird_abgelehnt(full):
    meldung = _error(full, "calculate_lab", analysis={"method": "density", "mass_g": float("inf"), "volume_ml": 1})
    assert "mass_g" in meldung and "finite" in meldung


# --- Zahlenformat ----------------------------------------------------------------------------

def test_grosse_werte_ohne_exponent(full):
    """Vorher: "Loading dose = 1e+03 mg"."""
    text = _text(full, "calculate_pharmacokinetics", topic="loading_dose", target_mg_per_l=10, vd_l=50,
                 half_life_h=6, bioavailability=0.5)
    assert "Loading dose = 1000 mg" in text
    assert "e+" not in text


def test_pk_kurve_notizen_ohne_exponent(full):
    daten = _data(full, "generate_pk_curve", dose_mg=50000, vd_l=5, half_life_h=6, tau_h=6)
    notizen = " ".join(daten["notes"])
    assert "C0 = 10000 mg/L" in notizen
    assert "e+" not in notizen


def test_dosis_wirkung_notiz_ohne_exponent(full):
    daten = _data(full, "generate_dose_response", ec50=2500, antagonist_concentration=5000, antagonist_kb=10)
    assert "e+" not in " ".join(daten["notes"])


# --- pKa = 0 ---------------------------------------------------------------------------------

def test_pka_null_ist_eine_angabe(full):
    """Vorher: `pka or None` machte aus pKa 0 "fehlt" und das Werkzeug verlangte einen pKa."""
    text = _text(full, "calculate_ph", topic="weak_acid", concentration=0.1, pka=0)
    # c = 0,1; Ka = 1: x² + x − 0,1 = 0 → x = 0,0916 → pH 1,04
    assert "**pH = 1.04**" in text


def test_pka_null_als_konjugierte_saeure(full):
    text = _text(full, "calculate_ph", topic="weak_base", concentration=0.1, pka=0)
    assert "pKb = 14" in text


# --- t-Test ohne Streuung --------------------------------------------------------------------

def test_t_test_ohne_streuung_ist_nicht_definiert(full):
    """Vorher: "t = 0.000, t_crit = 0.000" und darunter "significantly different"."""
    text = _text(full, "calculate_content", method="titration", weights_mg=[500.0, 500.0, 500.0],
                 measurements=[27.5, 27.5, 27.5], factor_mg_per_ml=18.02)
    abschnitt = text[text.index("## t-test"):]
    assert "t = 0.000" not in abschnitt
    assert "not defined" in abschnitt
    assert "significantly different" not in abschnitt


# --- Deutsche Reste in englischen Texten -----------------------------------------------------

def test_formel_ohne_deutsches_kuerzel(full):
    text = _text(full, "calculate_content", method="titration", weights_mg=[500.0], measurements=[27.5],
                 factor_mg_per_ml=18.02)
    assert "V_blind" not in text and "V_blank" in text


@pytest.mark.parametrize("args, wort", [
    (dict(method="titration", weights_mg=[0.0, 500, 500], measurements=[27.5, 27.6, 27.4], factor_mg_per_ml=18.02),
     "weights_mg"),
    (dict(method="titration", weights_mg=[500.0, 501, 499], measurements=[27.5, 27.6, 27.4],
          factor_mg_per_ml=18.02, blank_ml=30), "measurements"),
])
def test_fehlermeldung_nennt_den_parameter(full, args, wort):
    meldung = _error(full, "calculate_content", **args)
    assert not re.search(r"einwaagen|volumina", meldung)
    assert wort in meldung


# --- Kurven ohne Zahlen fürs Modell ----------------------------------------------------------

def test_titrationskurve_nennt_aequivalenzpunkt_und_ph(full):
    """Vorher: notes = [] — das Modell bekam eine Kurve ohne eine einzige Zahl dazu."""
    daten = _data(full, "generate_titration_curve", substance="Acetic acid", pka_values=[4.76],
                  c_acid=0.1, v_acid_ml=25, c_titrant=0.1)
    notizen = " ".join(daten["notes"])
    # 25 mL 0,1 M Essigsäure mit 0,1 M NaOH: ÄP bei 25 mL, dort 0,05 M Acetat: [OH⁻] = √(Kb·c) = 5,36·10⁻⁶ → pH 8,73
    assert "25 mL" in notizen and "pH 8.73" in notizen
    # Start: 0,1 M schwache Säure, pKa 4,76 → pH 2,88; Halbäquivalenz bei 12,5 mL
    assert "pH 2.88" in notizen and "12.5 mL" in notizen


def test_titrationskurve_gehostet_hat_dieselben_notizen(full, hosted):
    args = dict(substance="H3PO4", pka_values=[2.15, 7.2, 12.35], c_acid=0.1, v_acid_ml=25, c_titrant=0.1)
    lokal = _data(full, "generate_titration_curve", **args)["notes"]
    assert lokal and lokal == _data(hosted, "generate_titration_curve", **args)["notes"]
    assert sum("Equivalence point" in n for n in lokal) == 3


def test_indikator_wird_gegen_den_aequivalenzpunkt_gelesen(full):
    args = dict(substance="Acetic acid", pka_values=[4.76], c_acid=0.1, v_acid_ml=25, c_titrant=0.1)
    passt = " ".join(_data(full, "generate_titration_curve", **args,
                           indicator={"name": "Phenolphthalein", "ph_range": [8.2, 10.0]})["notes"])
    assert "Phenolphthalein" in passt and "includes equivalence point 1" in passt
    daneben = " ".join(_data(full, "generate_titration_curve", **args,
                             indicator={"name": "Methyl orange", "ph_range": [3.1, 4.4]})["notes"])
    # Methylorange schlägt bei Essigsäure schon im Pufferbereich um, weit vor 25 mL.
    assert "Methyl orange" in daneben and "nearest equivalence point 1 is at 25 mL" in daneben
    assert re.search(r"[6-9]\d\.\d % of that volume away", daneben)


def test_indikatorbereich_verkehrt_herum_wird_abgelehnt(full):
    meldung = _error(full, "generate_titration_curve", substance="x", pka_values=[4.76], c_acid=0.1,
                     v_acid_ml=25, c_titrant=0.1, indicator={"name": "p", "ph_range": [10, 8]})
    assert "ph_range" in meldung and "low" in meldung


def test_speziesverteilung_nennt_die_bereiche(full):
    daten = _data(full, "generate_species_distribution", substance="Phosphoric acid", pka_values=[2.15, 7.2, 12.35])
    notizen = " ".join(daten["notes"])
    assert "below pH 2.15" in notizen and "above pH 12.35" in notizen
    # H₂A⁻ hat sein Maximum bei pH (2,15 + 7,2) / 2 = 4,675 ≈ 4,67/4,68
    assert re.search(r"pH 4\.6[78]", notizen)


# --- Reaktionsbilanz -------------------------------------------------------------------------

def test_atomoekonomie_nennt_wasser_beim_namen(full):
    """Vorher: "Atom economy for  as the desired product" — Wasser hat keine Beschriftung."""
    daten = _data(full, "generate_reaction", reactants=["[H][H]", "O=O"], products=["O"], coefficients=[2, 1, 2])
    assert "Atom economy for H₂O as the desired product" in daten["balance"]["atomEconomyNote"]


def test_geladene_summenformel_ganz_gesetzt(full):
    """Vorher: "C₂H₃O2-" — Tiefziffern bis zur letzten Zahl, die als Ladung galt."""
    daten = _data(full, "generate_reaction", reactants=["CC(=O)O", "[OH-]"], products=["CC(=O)[O-]", "O"])
    assert daten["products"][0]["name"] == "C₂H₃O₂⁻"
    assert "C₂H₃O₂⁻" in daten["balance"]["atomEconomyNote"]


@pytest.mark.parametrize("smiles, erwartet", [
    ("[O-]S(=O)(=O)[O-]", "O₄S²⁻"), ("C[N+](C)(C)C", "C₄H₁₂N⁺"), ("CCO", "C₂H₆O"),
])
def test_summenformel_mit_ladung(smiles, erwartet):
    from rdkit import Chem

    from chempane.server import _species_label

    assert _species_label(smiles, smiles, Chem.MolFromSmiles(smiles)) == erwartet


# --- Pharmakokinetik-Kurve -------------------------------------------------------------------

def test_mec_ueber_mtc_wird_abgelehnt(full):
    """Vorher gezeichnet: ein therapeutisches Fenster mit der Untergrenze über der Obergrenze."""
    meldung = _error(full, "generate_pk_curve", dose_mg=500, vd_l=50, half_life_h=6,
                     mec_mg_per_l=20, mtc_mg_per_l=5)
    assert "mec_mg_per_l" in meldung and "mtc_mg_per_l" in meldung


# --- Spektrum: unmögliche Peaks --------------------------------------------------------------

@pytest.mark.parametrize("typ, peak, wort", [
    ("ms", {"position": -5, "intensity": 1}, "position"),      # negatives m/z drehte die Achse um
    ("ir", {"position": 0, "intensity": 1}, "position"),       # Wellenzahl 0
    ("uv_vis", {"position": -280, "intensity": 1}, "position"),
    ("ir", {"position": 1700, "intensity": 1, "width": -30}, "width"),
])
def test_unmoeglicher_peak_wird_abgelehnt(full, typ, peak, wort):
    meldung = _error(full, "generate_spectrum", spectrum_type=typ, peaks=[peak])
    assert wort in meldung and "greater than zero" in meldung


def test_negative_verschiebung_im_nmr_bleibt_erlaubt(full):
    """TMS-nahe und abgeschirmte Protonen liegen unter 0 ppm."""
    daten = _data(full, "generate_spectrum", spectrum_type="nmr_1h", peaks=[{"position": -0.5, "intensity": 1}])
    assert daten["svg"]


# --- Größe der Diagramme im Ergebnis ---------------------------------------------------------

_DIAGRAMME = {
    "generate_titration_curve": dict(substance="Acetic acid", pka_values=[4.76], c_acid=0.1, v_acid_ml=25,
                                     c_titrant=0.1),
    "generate_species_distribution": dict(substance="H3PO4", pka_values=[2.15, 7.2, 12.35]),
    "generate_spectrum": dict(spectrum_type="ir", peaks=[{"position": 1750, "intensity": 0.9, "label": "C=O"}]),
    "generate_tlc": dict(lanes=[{"name": "A", "spots": [{"rf": 0.3}]}, {"name": "B", "spots": [{"rf": 0.65}]}]),
    "generate_calibration_curve": dict(concentrations=[1, 2, 4, 6, 8],
                                       signals=[0.101, 0.199, 0.402, 0.598, 0.803], unknown_signals=[0.35]),
    "generate_pk_curve": dict(dose_mg=500, vd_l=50, half_life_h=6, ka_per_h=1.2, tau_h=8),
    "generate_dose_response": dict(ec50=10, antagonist_concentration=100, antagonist_kb=10),
    "generate_energy_profile": dict(energies=[0, 80, 30, 60, -20]),
}


def _zahlen(text: str) -> list[float]:
    return [float(z) for z in re.findall(r"-?\d+(?:\.\d+)?", text)]


@pytest.mark.parametrize("tool", sorted(_DIAGRAMME))
def test_diagramm_svg_gekuerzt_und_gleich(hosted, tool):
    """Das SVG im Ergebnis ist kürzer, aber dieselbe Zeichnung: gleiche Elemente, gleiche Texte,
    Koordinaten höchstens 0,005 pt verschoben, kein Datumsblock mehr."""
    import xml.etree.ElementTree as ET

    import chempane.plot_svg as plot_svg

    roh: list[str] = []
    echt = plot_svg.compact_plot_svg

    def mitschreiben(svg: str) -> str:
        if plot_svg._MARKER in svg:
            roh.append(svg)
        return echt(svg)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("chempane.payloads.compact_plot_svg", mitschreiben)
        kurz = _data(hosted, tool, **_DIAGRAMME[tool])["svg"]
    original = roh[0]

    assert "<metadata>" not in kurz and "<metadata>" in original
    assert len(kurz) < 0.8 * len(original), (len(kurz), len(original))

    def elemente(svg: str):
        ausser = ("metadata", "RDF", "Work", "type", "date", "format", "creator", "Agent", "title")
        return [e for e in ET.fromstring(svg).iter() if e.tag.rsplit("}", 1)[-1] not in ausser]

    a, b = elemente(original), elemente(kurz)
    assert [e.tag for e in a] == [e.tag for e in b]
    for vorher, nachher in zip(a, b):
        assert (vorher.text or "").strip() == (nachher.text or "").strip()
        assert set(vorher.attrib) == set(nachher.attrib)
        for name, wert in vorher.attrib.items():
            if name == "style":
                continue
            x, y = _zahlen(wert), _zahlen(nachher.attrib[name])
            assert len(x) == len(y), name
            assert all(abs(p - q) <= 0.0051 for p, q in zip(x, y)), (name, wert[:80])


def test_diagramm_svg_ist_reproduzierbar(hosted):
    """Ohne den Datumsblock ergibt derselbe Aufruf dasselbe SVG, bis auf Matplotlibs Zufalls-IDs."""
    def ohne_ids(svg: str) -> str:
        return re.sub(r'(id="|href="#|url\(#)[a-z]?[0-9a-f]{10}', r"\1ID", svg)

    args = _DIAGRAMME["generate_titration_curve"]
    erstes = _data(hosted, "generate_titration_curve", **args)["svg"]
    zweites = _data(hosted, "generate_titration_curve", **args)["svg"]
    assert ohne_ids(erstes) == ohne_ids(zweites)


def test_fremdes_svg_bleibt_unveraendert():
    from chempane.plot_svg import compact_plot_svg

    rdkit = "<svg>\n<path d='M 1.23456,2.34567 L 3.45678,4.56789'/>\n</svg>"
    assert compact_plot_svg(rdkit) == rdkit


def test_zahl_im_diagrammtext_wird_nicht_gerundet(hosted):
    """Die Geradengleichung steht als Text im SVG — gerundet wird nur Geometrie."""
    svg = _data(hosted, "generate_calibration_curve", **_DIAGRAMME["generate_calibration_curve"])["svg"]
    assert "0.100195" in svg


# --- Kleine Lesbarkeitsfehler ----------------------------------------------------------------

def test_keine_negative_null_bei_der_abweichung(full):
    """Vorher: "(-0.00 % off the target)"."""
    text = _text(full, "calculate_solution", topic="concentration", substance="NaCl", mass_g=5.844,
                 volume_ml=1000, target=0.1)
    assert "-0.00 %" not in text and "+0.00 %" not in text
    assert "0.00 % off the target" in text


def test_verduennung_nennt_die_parameter_des_werkzeugs(full):
    """Vorher: "Give exactly three of c1, v1_ml, c2, v2_ml … Missing right now: 0."""
    meldung = _error(full, "calculate_solution", topic="dilution", stock_concentration=1.0, stock_volume_ml=25,
                     final_concentration=0.1, final_volume_ml=250)
    assert "stock_concentration" in meldung and "final_volume_ml" in meldung
    assert "all four" in meldung


# --- Gemeinsamer Diagrammstil ----------------------------------------------------------------

@pytest.mark.parametrize("tool", sorted(_DIAGRAMME))
def test_diagramm_hat_hoechstens_drei_schriftgroessen(hosted, tool):
    """Titel/Achsentitel, Anmerkungen, Achsenzahlen — und nichts unter der kleinsten Stufe.

    Vorher fünf Größen zwischen 8 und 14 pt, je Modul verschieden (Sichtprüfung 19.12.2026).
    Hoch- und Tiefstellung in Mathtext (10² an der Log-Achse, ΔG‡) zählt nicht als Stufe.
    """
    from chempane import plot_style

    svg = _data(hosted, tool, **_DIAGRAMME[tool])["svg"]
    groessen = {float(g) for g in re.findall(r"font-size: ([\d.]+)px", svg)}
    stufen = {g for g in groessen if g >= plot_style.TICK}
    if tool == "generate_tlc":
        return  # eigene, kleinere Zeichenfläche mit eigener Leiter
    assert stufen <= {plot_style.BASE, plot_style.NOTE, plot_style.TICK}, stufen
    assert all(g >= 0.65 * plot_style.TICK for g in groessen), groessen


@pytest.mark.parametrize("tool", sorted(_DIAGRAMME))
def test_diagramm_ohne_rot_gruen_paar(hosted, tool):
    """Die alten Matplotlib-Töne Rot (#d62728) und Grün (#2ca02c) standen als Gegensatzpaar."""
    svg = _data(hosted, tool, **_DIAGRAMME[tool])["svg"].lower()
    assert "#d62728" not in svg and "#2ca02c" not in svg


def test_dosis_wirkung_nutzt_die_breite(hosted):
    """Vorher nahm die Legende rechts 40 % der Breite; jetzt steht sie über der Achse."""
    from chempane import pk_plots

    fig = pk_plots.build_dose_response_figure(10, antagonist=100, kb=10, drug="Isoprenaline")
    fig.canvas.draw()
    ax = fig.axes[0]
    assert ax.get_window_extent().width >= 0.85 * fig.get_window_extent().width
    assert ax.get_legend().get_window_extent().y0 >= ax.get_window_extent().y1 - 1


def test_titrationskurve_ep_beschriftung_neben_der_linie():
    """Vorher lief die gestrichelte Linie mitten durch "EP 1"."""
    from chempane.ph_plots import build_titration_figure

    fig = build_titration_figure([2.15, 7.2, 12.35], 0.1, 25, 0.1, "Phosphoric acid")
    fig.canvas.draw()
    ax = fig.axes[0]
    for text in (t for t in ax.texts if t.get_text().startswith("EP")):
        linie = ax.transData.transform((text.xy[0], 0))[0]
        assert text.get_window_extent().x0 > linie


# --- Kurvenwerte im SVG (Wertanzeige im Panel) -----------------------------------------------

def _readout(svg: str) -> dict | None:
    import html
    import json

    treffer = re.search(r'<desc id="chempane-readout">(.*?)</desc>', svg)
    return json.loads(html.unescape(treffer.group(1))) if treffer else None


def _wert(serie: dict, x: float) -> float:
    xs, ys = serie["x"], serie["y"]
    for (x0, y0), (x1, y1) in zip(zip(xs, ys), zip(xs[1:], ys[1:])):
        if min(x0, x1) <= x <= max(x0, x1) and x0 != x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    raise AssertionError(f"{x} liegt außerhalb der Kurve")


def test_titrationskurve_traegt_ihre_werte_im_svg(hosted):
    """Aus den Stützpunkten im SVG lässt sich der pH an jeder Stelle auf 0,02 genau ablesen —
    auch im Sprung am Äquivalenzpunkt, wo ein gleichmäßiges Raster danebenläge."""
    from chempane.ph_core import exact_ph

    svg = _data(hosted, "generate_titration_curve", substance="Acetic acid", pka_values=[4.76],
                c_acid=0.1, v_acid_ml=25, c_titrant=0.1)["svg"]
    daten = _readout(svg)
    assert daten["x"]["label"] == "Titrant volume [mL]" and daten["y"]["lim"] == [0.0, 14.0]
    (kurve,) = daten["series"]
    assert len(kurve["x"]) < 120, "ausgedünnt, nicht alle 400 Punkte"
    for v in (0.5, 5, 12.5, 20, 24, 24.9, 25.1, 26, 30, 37):
        total = 25 + v
        exakt = exact_ph([4.76], c_acid=0.1 * 25 / total, c_na=0.1 * v / total)
        assert abs(_wert(kurve, v) - exakt) < 0.02, v


def test_achsenflaeche_im_svg_stimmt_mit_der_zeichnung(hosted):
    """Die gemeldete Achsenfläche ist die gezeichnete: dort beginnt und endet die x-Achse."""
    svg = _data(hosted, "generate_species_distribution", substance="H3PO4", pka_values=[2.15, 7.2, 12.35])["svg"]
    x0, y0, x1, y1 = _readout(svg)["box"]
    # Matplotlib zeichnet die untere Achsenlinie als Pfad "M x0 y1 L x1 y1".
    assert re.search(rf'd="M {x0:g} {y1:g} L {x1:g} {y1:g}', svg), (x0, y1, x1)
    assert [s["name"] for s in _readout(svg)["series"]] == ["H₃A", "H₂A⁻", "HA²⁻", "A³⁻"]


def test_log_achse_und_umgekehrte_achse_werden_gemeldet(hosted):
    dosis = _readout(_data(hosted, "generate_dose_response", ec50=10)["svg"])
    assert dosis["x"]["log"] is True and dosis["x"]["lim"][0] < dosis["x"]["lim"][1]
    ir = _readout(_data(hosted, "generate_spectrum", spectrum_type="ir",
                        peaks=[{"position": 1750, "intensity": 0.9}])["svg"])
    assert ir["x"]["lim"] == [4000.0, 400.0], "IR: Wellenzahl fällt nach rechts"


@pytest.mark.parametrize("tool, args", [
    ("generate_energy_profile", dict(energies=[0, 80, -20])),          # Achse ohne Skala
    ("generate_tlc", dict(lanes=[{"name": "A", "spots": [{"rf": 0.3}]}])),
    ("generate_spectrum", dict(spectrum_type="ms", peaks=[{"position": 77, "intensity": 1}])),  # Striche
])
def test_ohne_kurve_keine_werte_im_svg(hosted, tool, args):
    assert _readout(_data(hosted, tool, **args)["svg"]) is None


def test_dc_platte_langer_titel_verschiebt_die_platte_nicht():
    """Eine Bahn, Titel 120 Zeichen (größter gehosteter Fall): mit linksbündigem Titel gab
    tight_layout auf, die Platte rutschte nach rechts und "Rf value" aus dem Bild
    (Abnahme 19.12.2026). Die DC-Platte behält deshalb ihren mittigen Titel."""
    import warnings

    from chempane import tlc

    bahn = [{"name": "A", "spots": [{"rf": 0.3}]}]
    kurz = tlc.build_figure(bahn, "TLC")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        lang = tlc.build_figure(bahn, "Reaction monitoring " * 6)
    assert lang.axes[0].get_position().x0 == pytest.approx(kurz.axes[0].get_position().x0, abs=0.01)


def test_svg_datei_behaelt_matplotlib_format(full):
    from pathlib import Path

    data = _data(full, "generate_titration_curve", **_DIAGRAMME["generate_titration_curve"])
    assert "<metadata>" not in data["svg"]
    assert "<metadata>" in Path(data["files"]["svg"]).read_text()


@pytest.mark.parametrize("bounds", [[0, 1], [13, 14]])
def test_indikator_ausserhalb_der_kurve(bounds):
    from chempane.server import _titration_notes

    note = _titration_notes([4.76], 0.1, 25, 0.1, {"ph_range": bounds})[-1]
    assert "outside" in note and "changes between" not in note


def test_speziesmaximum_bei_nahen_stufen():
    from chempane.server import _species_notes

    # Bei pH 4,25 ist der mittlere Ladungsbetrag schon größer als eins.
    note = _species_notes([4, 4.5, 5], None)[1]
    assert "at most" in note and "at pH 4.25" not in note


def test_gleiche_pka_kein_dominanzbereich():
    from chempane.server import _species_notes

    assert "predominates between" not in _species_notes([4, 4], None)[1]


@pytest.mark.parametrize("typ,width", [("ir", 0), ("ms", -1)])
def test_explizite_breite_muss_positiv_sein(full, typ, width):
    error = _error(full, "generate_spectrum", spectrum_type=typ, peaks=[{"position": 100, "width": width}])
    assert "width" in error


def test_anti_stokes_verschiebung_ist_negativ(full):
    data = _data(full, "generate_spectrum", spectrum_type="raman", peaks=[{"position": -500}])
    assert data["svg"]


def test_ablesen_im_steilen_sprung(hosted):
    from chempane.ph_core import exact_ph

    svg = _data(hosted, "generate_titration_curve", **_DIAGRAMME["generate_titration_curve"])["svg"]
    series = _readout(svg)["series"][0]
    for v in [24.95, 24.99, 24.999, 25, 25.001, 25.01, 25.05]:
        exact = exact_ph([4.76], 2.5 / (25 + v), 0.1 * v / (25 + v))
        assert _wert(series, v) == pytest.approx(exact, abs=0.02), v


def test_identische_dezimalwerte_keine_rundungsstreuung():
    from chempane.calculator.stats import one_sample_t_test

    assert not one_sample_t_test([99.1] * 3, 100)["defined"]


def test_sechs_stufen_sieben_ladungen(hosted):
    data = _data(hosted, "generate_species_distribution", substance="H6A", pka_values=[1, 3, 5, 7, 9, 11])
    assert data["notes"][-3].startswith("HA⁵⁻ ") and data["notes"][-2].startswith("A⁶⁻ ")


def test_sechs_stufen_sieben_ablesbare_kurven(hosted):
    data = _data(hosted, "generate_species_distribution", substance="H6A", pka_values=[1, 3, 5, 7, 9, 11])
    assert len(_readout(data["svg"])["series"]) == 7


@pytest.mark.parametrize("srv", ["full", "hosted"])
@pytest.mark.parametrize("value", ["nan", "NaN", "Infinity", "inf", "1e999", "-inf"])
@pytest.mark.parametrize("tool,kwargs", [
    ("calculate_ph", lambda v: dict(topic="strong_acid", concentration=v)),
    ("calculate_ph", lambda v: dict(topic="buffer", pka=v, acid_concentration=0.1, base_concentration=0.1)),
    ("generate_titration_curve", lambda v: dict(substance="X", pka_values=[v], c_acid=0.1,
                                                v_acid_ml=25, c_titrant=0.1)),
    ("generate_pk_curve", lambda v: dict(dose_mg=v, vd_l=50, half_life_h=6)),
    ("generate_spectrum", lambda v: dict(spectrum_type="ir", peaks=[{"position": v}])),
])
def test_zahlentext_wie_float(request, srv, value, tool, kwargs):
    server = request.getfixturevalue(srv)
    expected = _error(server, tool, **kwargs(float(value)))
    assert "not a finite number" in expected
    assert _error(server, tool, **kwargs(value)) == expected


@pytest.mark.parametrize("srv", ["full", "hosted"])
def test_nan_als_stoffname_bleibt_text(request, srv):
    data = _data(request.getfixturevalue(srv), "generate_species_distribution", substance="NaN", pka_values=[4])
    assert data["name"] == "NaN"


@pytest.mark.parametrize("srv", ["full", "hosted"])
def test_inf_als_peaklabel_bleibt_text(request, srv):
    data = _data(request.getfixturevalue(srv), "generate_spectrum", spectrum_type="ir",
                 peaks=[{"position": 1750, "label": "inf"}])
    assert ">inf<" in data["svg"]


@pytest.mark.parametrize("pkas", [[4.76], [2.15, 7.2, 12.35]])
def test_pixelraster_gegen_ladungsbilanz(hosted, pkas):
    import math

    from chempane.ph_core import exact_ph

    svg = _data(hosted, "generate_titration_curve", substance="X", pka_values=pkas,
                c_acid=0.1, v_acid_ml=25, c_titrant=0.1)["svg"]
    data = _readout(svg)
    curve = data["series"][0]
    # Im Chat bei 1000 px wird die 720×468-Zeichnung zentriert mit 400 px Höhe angezeigt.
    left, right = [500 + (x - 360) * 400 / 468 for x in data["box"][::2]]
    for pixel in range(math.ceil(left), math.floor(right) + 1):
        v = round((pixel - left) / (right - left) * data["x"]["lim"][1], 2)
        shown = round(_wert(curve, v), 2)
        exact = exact_ph(pkas, 2.5 / (25 + v), 0.1 * v / (25 + v))
        assert abs(shown - exact) < 0.01, (pixel, v, shown, exact)


def _panelwerte(data, xs, *, text=False):
    """Echte Panelrechnung auf den ausgelieferten Stützpunkten."""
    import json
    import subprocess

    script = """
        import { valueAt, readoutText } from './chempane/ui/src/utils/plotReadout.js';
        import { readFileSync } from 'node:fs';
        const [d, xs, text] = JSON.parse(readFileSync(0, 'utf8'));
        console.log(JSON.stringify(xs.map(x => text ? readoutText(d, x) : valueAt(d.series.at(-1), x, d))));
    """
    return json.loads(subprocess.check_output(
        ["node", "--input-type=module", "-e", script], text=True, input=json.dumps([data, xs, text])
    ))


@pytest.mark.parametrize("tau,ka", [(8, None), (6, None), (8, 1.2)])
def test_pk_pixelspalten(tau, ka):
    from chempane import pk, pk_plots, plot_readout

    fig = pk_plots.build_pk_figure(100, 10, 0.1, tau=tau, ka=ka)
    data = _readout(plot_readout.embed("<svg></svg>", fig))
    n, end = pk_plots.pk_plan(0.1, tau, ka)
    doses = [k * tau for k in range(1, n)]
    xs = [i * end / 614 for i in range(615)] + doses + [x - 1e-8 for x in doses]
    expected = pk.concentration_profile(100, 1, 10, 0.1, ka, xs, tau, n)
    error = max(abs(a - b) for a, b in zip(_panelwerte(data, xs), expected)) / data["y"]["lim"][1]
    print(tau, ka, error)
    assert error <= 0.005
    for x in doses:
        for grid in (list(fig.axes[0].lines[1].get_xdata()), data["series"][1]["x"]):
            assert grid.count(x) == (2 if ka is None else 1)


@pytest.mark.parametrize("kind,positions,width", [
    ("nmr_1h", [10.125, 11.235], None), ("nmr_1h", [10.125, 11.235], 0.01),
    ("nmr_13c", [128.45, 170.25], None), ("ir", [1750, 2950], None),
    ("nir", [5100, 7300], None), ("raman", [750, 1550], None), ("uv_vis", [280, 450], None),
])
def test_spektrum_pixelspalten(kind, positions, width):
    import numpy as np

    from chempane import plot_readout, spectrum

    peaks = [dict(position=x, intensity=1, **({"width": width} if width else {})) for x in positions]
    fig = spectrum._build_figure(kind, peaks, "", (10, 6.5))
    ax = fig.axes[0]
    line = ax.get_lines()[0]
    xs = list(np.linspace(*ax.get_xlim(), 615)) + positions
    expected = np.interp(xs, line.get_xdata(), line.get_ydata())
    actual = _panelwerte(plot_readout.readout(fig), xs)
    error = max(abs(expected - actual)) / abs(np.ptp(ax.get_ylim()))
    print(kind, width, error)
    assert error <= 0.002
    for peak in peaks:
        single = spectrum._build_figure(kind, [peak], "", (10, 6.5))
        ys = single.axes[0].lines[0].get_ydata()
        apex = min(ys) if kind == "ir" else max(ys)
        assert _wert(plot_readout.readout(single)["series"][0], peak["position"]) == pytest.approx(apex, rel=0.005)


@pytest.mark.parametrize("acid,volume,titrant,scale,step", [
    (0.001, 1, 1, 100000, 1),
    (0.01, 1, 0.03, 1000, 5),
    (0.1, 0.66, 0.1, 1000, 5),
    (0.1, 1, 1, 1000, 1),
    (0.0987, 0.5, 0.1021, 1000, 5),
])
def test_kleines_titrationsvolumen(hosted, acid, volume, titrant, scale, step):
    from chempane.ph_plots import exact_ph

    data = _readout(_data(hosted, "generate_titration_curve", substance="Acetic acid",
                          pka_values=[4.76], c_acid=acid, v_acid_ml=volume, c_titrant=titrant)["svg"])
    end = data["x"]["lim"][1]
    rows = _panelwerte(data, [end * i / 614 for i in range(615)], text=True)
    grid = [i * step / scale for i in range(251) if i * step / scale <= end]
    assert len(set(rows)) >= 101
    errors = []
    for row in rows:
        assert re.fullmatch(r"\d+(\.\d+)? mL · pH -?\d+\.\d\d", row)
        label, ph = row.split(" mL · pH ")
        assert len(label) <= 8, row
        assert len(label.partition(".")[2]) <= len(str(scale)) - 1
        v = float(label)
        total = volume + v
        errors.append(abs(float(ph) - exact_ph([4.76], acid * volume / total, titrant * v / total)))
    assert sorted({float(row.split()[0]) for row in rows}) == grid
    assert set(grid) <= set(data["series"][0]["x"])
    assert float(rows[-1].split()[0]) == grid[-1]
    print(end, len(set(rows)), max(len(row.split()[0]) for row in rows), max(errors))
    assert max(errors) <= 0.005


@pytest.mark.parametrize("pkas,c,volume", [
    ([-7], 0.1, 10), ([-7], 1, 10), ([-7], 5, 10), ([-7], 1, 0.5),
    ([4.76], 0.1, 25), ([2.15, 7.2, 12.35], 0.1, 25),
])
def test_panel_am_aequivalenzpunkt(hosted, pkas, c, volume):
    from chempane.ph_plots import exact_ph

    data = _readout(_data(hosted, "generate_titration_curve", substance="X",
                          pka_values=pkas, c_acid=c, v_acid_ml=volume, c_titrant=c)["svg"])
    volumes = [i * volume for i in range(1, len(pkas) + 1)]
    for v, row in zip(volumes, _panelwerte(data, volumes, text=True), strict=True):
        total = volume + v
        ph = exact_ph(pkas, c * volume / total, c * v / total)
        assert row == f"{v:g} mL · pH {ph:.2f}"
    xs = data["series"][0]["x"]
    assert len(xs) == len(set(xs))


@pytest.mark.parametrize("srv", ["full", "hosted"])
def test_pk_gabezeiten_im_panel(request, srv):
    from pathlib import Path

    data = _data(request.getfixturevalue(srv), "generate_pk_curve", dose_mg=400, bioavailability=0.8,
                 vd_l=35, half_life_h=5, ka_per_h=1.2, tau_h=8, mec_mg_per_l=5, mtc_mg_per_l=15)
    panel = _readout(data["svg"])
    doses = panel.pop("doses")
    for row, expected in zip(doses, [
        (8, 3.40925, 3.40925), (16, 1.12486, 4.53412),
        (24, 0.37107, 4.90518), (32, 0.12241, 5.02759),
    ], strict=True):
        assert row == pytest.approx(expected, abs=0.000005)
    if srv == "full":
        assert _readout(Path(data["files"]["svg"]).read_text()) == panel
