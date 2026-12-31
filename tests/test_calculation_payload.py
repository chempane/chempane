"""Rechnungen als Daten und als Text (W26): beides stammt aus denselben Feldern.

`__fixtures__/rechentexte.json` hält je Thema und Methode einen Text, gemessen auf der Fassung vor W26
(`cdcc055`). Claude antwortet aus diesem Text: Eine Änderung daran ist eine Entscheidung, kein Nebeneffekt.
"""

import json
import math
import re
from pathlib import Path

import pytest

from chempane import remote, server
from chempane.calculator.working import Caution, Step, Working
from chempane.result_budget import calculation_result, load_part

FAELLE = json.loads((Path(__file__).parent / "__fixtures__" / "rechentexte.json").read_text(encoding="utf-8"))
IDS = [f"{f['tool']}-{(f['kw'].get('analysis') or f['kw']).get('method') or f['kw'].get('topic')}" for f in FAELLE]
fall = pytest.mark.parametrize("fall", FAELLE, ids=IDS)


def _rechne(fall):
    return getattr(server, fall["tool"])(**fall["kw"])


def _texte(node, key=""):
    if isinstance(node, dict):
        return [t for k, v in node.items() for t in _texte(v, k)]
    if isinstance(node, list):
        return [t for v in node for t in _texte(v, key)]
    return [node] if isinstance(node, str) and key not in ("id", "type", "results", "unit") else []


def _glatt(text):
    return text.replace("`", "").replace("**", "")


def test_jedes_thema_und_jede_methode_hat_einen_festgehaltenen_text():
    from typing import get_args

    from chempane.calculator.lab import _ADAPTER

    methoden = set(_ADAPTER.json_schema()["discriminator"]["mapping"])
    erwartet = {f"calculate_lab-{m}" for m in methoden}
    for tool, werte in (("calculate_ph", server.PhTopic), ("calculate_solution", server.SolutionTopic),
                        ("calculate_content", server.ContentMethod), ("calculate_pharmacokinetics", server.PkTopic),
                        ("predict_spectrum", server.SpectroTopic)):
        erwartet |= {f"{tool}-{w}" for w in get_args(werte)}
    assert set(IDS) == erwartet


@fall
def test_text_ist_woertlich_der_von_vor_w26(fall):
    assert _rechne(fall).text == fall["text"]


@fall
def test_jede_zahl_im_panel_steht_im_text(fall):
    p = _rechne(fall)
    text = _glatt(p.text)
    for stueck in _texte(p.model_dump(exclude={"text"})):
        for zahl in re.findall(r"\d+(?:\.\d+)?(?:e[-+]?\d+)?", stueck):
            assert zahl in text, stueck


# Überschriften und Bindewörter, die nur den Text gliedern; das Panel hat dafür Kästen und Spalten
GERUEST = set("Formula Substituted Result Calculation Working Worth knowing Check before you weigh Individual measurements Spread "
              "From from gives at after What How to look first tell them apart Limitation Outlier check Against Mean Difference "
              "initially in water the contain and retains".split())


@fall
def test_keine_aussage_des_textes_fehlt_in_den_daten(fall):
    p = _rechne(fall)
    daten = _glatt(" ".join(_texte(p.model_dump(exclude={"text"}))))
    fehlt = [w for w in (wort.strip("(),.;:→—-=>#|·") for wort in _glatt(p.text).split()) if w and w not in daten and w not in GERUEST]
    fehlt = [w for w in fehlt if not re.fullmatch(r"\d+", w) or f"{w}." not in p.text]  # Nummern der Schritte
    assert not fehlt


@fall
def test_die_zahl_hinter_der_anzeige_ist_dieselbe(fall):
    for s in _rechne(fall).steps:
        if s.value is None:
            continue
        gezeigt = [float(z.replace("−", "-")) for z in re.findall(r"[-−]?\d+(?:\.\d+)?(?:e[-+]?\d+)?", s.display)]
        assert any(math.isclose(z, s.value, rel_tol=0.06, abs_tol=0.0051) for z in gezeigt), s


def test_drei_kanaele_tragen_text_und_daten():
    p = server.calculate_ph("buffer", acid_concentration=0.1, base_concentration=0.05, pka=4.76)
    r = calculation_result(p)
    text, daten = r.content
    assert text.text == p.text == r.structured_content["text"]
    assert json.loads(daten.text) == {k: v for k, v in r.structured_content.items() if k != "text"}
    assert daten.annotations.audience == ["user"] and text.annotations is None
    assert r.structured_content["type"] == "calculation"
    assert type(p)(**r.structured_content) == p  # leere Felder dürfen fehlen


def _titration(n):
    return server.calculate_content("titration", [250.0] * n, [13.8 + i / 1000 for i in range(n)], factor_mg_per_ml=18.02)


@pytest.mark.parametrize("n", [140, 200, 300])
def test_lange_messreihe_bleibt_unter_der_desktop_grenze_und_ist_vollstaendig_nachladbar(n):
    """Codex-Befund 31.12.2026: 200 Messungen ergaben 172.224 Zeichen, Desktop zeigt dann kein Panel."""
    p = _titration(n)
    r = calculation_result(p)
    assert len(r.model_dump_json(by_alias=True)) < 120_000
    assert r.content[0].text == p.text == r.structured_content["text"]
    voll = dict(r.structured_content)
    assert json.loads(r.content[1].text) == {k: v for k, v in voll.items() if k != "text"}
    vermerk = voll.pop("_deferred")
    assert voll["name"] == p.name and voll["results"] == p.results  # lesbar bleibt, was oben steht
    block, offset = "", 0
    while offset is not None:
        teil = load_part(vermerk["token"], offset)
        block, offset = block + teil["text"], teil["next"]
    for pfad, wert in reversed(list(zip(vermerk["paths"], json.loads(block)))):
        ziel = voll
        for schritt in pfad[:-1]:
            ziel = ziel[schritt]
        ziel[pfad[-1]] = wert if isinstance(ziel[pfad[-1]], str) else json.loads(wert)
    assert type(p)(**voll) == p


def test_gehostet_wird_nichts_zurueckgehalten():
    """Dem gehosteten Server fehlt load_panel_part; seine Eingabegrenzen halten das Ergebnis klein."""
    assert "_deferred" not in calculation_result(_titration(200), defer=False).structured_content


def test_eine_berechnete_null_bleibt_eine_zahl():
    p = server.calculate_solution("dilution", stock_concentration=1, final_concentration=1, final_volume_ml=250)
    assert _wert(p, "Solvent to add") == 0
    [s] = [s for s in calculation_result(p).structured_content["steps"] if s.get("title") == "Solvent to add"]
    assert s["value"] == 0 and s["unit"] == "mL"


def test_lokal_und_gehostet_antworten_gleich():
    kw = dict(topic="weak_acid", concentration=0.1, pka=4.76)
    assert remote.remote_calculate_ph(**kw) == server.calculate_ph(**kw)


# --- Gegenrechnung ohne den Rechenkern ---------------------------------------------------------------


def _wert(p, name):
    [s] = [s for s in p.steps if name in (s.title, s.symbol)]
    return s.value


def test_gegenrechnung_puffer():
    p = server.calculate_ph("buffer", acid_concentration=0.1, base_concentration=0.05, pka=4.76)
    # Ladungsbilanz [Na+] + [H+] = [A-] + [OH-] durch Halbieren
    lo, hi, ka = 0.0, 14.0, 10**-4.76
    for _ in range(80):
        ph = (lo + hi) / 2
        h = 10**-ph
        lo, hi = (ph, hi) if 0.05 + h - 0.15 * ka / (ka + h) - 1e-14 / h > 0 else (lo, ph)
    assert _wert(p, "Exact (charge balance)") == pytest.approx(ph, abs=1e-6)
    assert _wert(p, "Henderson-Hasselbalch") == pytest.approx(4.76 + math.log10(0.5))
    assert _wert(p, "Buffer capacity") == pytest.approx(2.303 * 0.15 / 3 * 2 / 3)


def test_gegenrechnung_verduennung_und_mischungskreuz():
    p = server.calculate_solution("dilution", stock_concentration=1, final_concentration=0.1, final_volume_ml=250)
    assert (_wert(p, "Stock volume"), _wert(p, "Solvent to add")) == pytest.approx((25, 225))
    p = server.calculate_solution("mixing", high=96, low=0, target=70, total=1000)
    stark, schwach = _wert(p, "96 component"), _wert(p, "0 component")
    assert stark + schwach == pytest.approx(1000) and stark * 96 / 1000 == pytest.approx(70)


def test_gegenrechnung_titration_mit_blindwert():
    p = server.calculate_content("titration", [250.1], [13.85], factor_mg_per_ml=18.02, blank_ml=0.05)
    assert _wert(p, "Measurement 1") == pytest.approx(18.02 * 13.80 / 250.1 * 100)


def test_gegenrechnung_css():
    p = server.calculate_pharmacokinetics("steady_state", dose_mg=500, tau_h=8, vd_l=40, ke_per_h=0.15)
    # Im Fließgleichgewicht geht je Intervall eine Dosis verloren: Css · CL · τ = D
    assert _wert(p, "Css,av") * 0.15 * 40 * 8 == pytest.approx(500)
    assert _wert(p, "Accumulation") == pytest.approx(sum(math.exp(-0.15 * 8 * i) for i in range(200)))


# --- Warnungen, Fremdtext, Bausteine -----------------------------------------------------------------


@pytest.mark.parametrize("tool,kw,wort", [
    ("calculate_ph", dict(topic="buffer", acid_concentration=0.001, base_concentration=0.05, pka=4.76), "buffer range is left"),
    ("calculate_ph", dict(topic="weak_acid", concentration=1e-4, pka=2.1), "Use the exact value"),
    ("calculate_ph", dict(topic="strong_acid", concentration=12), "outside 0–14"),
    ("calculate_ph", dict(topic="buffer_recipe", target_ph=9, pka=4.76, total_concentration=0.1, volume_ml=100), "no longer a buffer"),
    ("calculate_solution", dict(topic="weigh_in", substance="NaCl", concentration=1e-6, volume_ml=10), "analytical balance"),
    ("calculate_solution", dict(topic="yield", substance="C9H8O4", reactants=["C7H6O3"], reactant_masses_g=[2], mass_g=9), "above 100 %"),
    ("calculate_content", dict(method="titration", weights_mg=[250], measurements=[13.8], factor_mg_per_ml=18.02), "Only one measurement"),
    ("calculate_content", dict(method="titration", weights_mg=[250] * 3, measurements=[13.8] * 3, factor_mg_per_ml=18.02), "no spread"),
    ("calculate_content", dict(method="titration", weights_mg=[250] * 6, measurements=[13.8, 13.81, 13.79, 13.8, 13.8, 15.2],
                               factor_mg_per_ml=18.02), "still include the flagged"),
    ("calculate_pharmacokinetics", dict(topic="oral", dose_mg=500, vd_l=40, ke_per_h=0.15, ka_per_h=0.05), "flip-flop"),
    ("calculate_lab", dict(analysis=dict(method="aas", standards_mg_l=[1.0, 2.0, 5.0, 10.0], signals=[0.11, 0.19, 0.52, 0.98],
                                         sample_signal=0.12)), "Content withheld"),
    ("calculate_lab", dict(analysis=dict(method="direct_titration", titrant_mol_l=0.1, titrant_ml=12.5, analyte_per_titrant=1.0,
                                         sample_mg=70.0, analyte_g_mol=60.0)), "Above 100%"),
    ("calculate_lab", dict(analysis=dict(method="arrhenius", temperature_k=[300.0, 310.0], rate_constants=[0.1, 0.2])), "cannot test linearity"),
])
def test_einschraenkungen_sind_als_warnung_gekennzeichnet(tool, kw, wort):
    p = getattr(server, tool)(**kw)
    [note] = [n for n in p.notes if wort in n.text]
    assert note.warn and wort in p.text


def test_nicht_bestandene_kriterien_und_ausreisser_am_schritt():
    p = server.calculate_lab(dict(method="grubbs", values=[1.0, 1.1, 1.05, 1.02, 9.0]))
    assert [s.warn for s in p.steps if s.display == "Flag for review"] == [True]
    p = server.calculate_lab(dict(method="system_suitability", areas=[100.0, 101.0, 99.0], max_rsd_pct=0.5, width_5_min=0.2, front_5_min=0.09,
                                  symmetry_limits=[0.8, 1.5], retention_min=[5.0, 5.2], half_widths_min=[0.1, 0.1], min_resolution=2.0))
    assert [(s.title, s.warn) for s in p.steps] == [("FAIL", True), ("PASS", False), ("FAIL", True)]


@pytest.mark.parametrize("name", ["{s.put}", "{", "<img src=x onerror=alert(1)>", "a | b `c` **d**"])
def test_fremdtext_ist_nie_vorlage(name):
    p = server.calculate_solution("weigh_in", substance=name, molar_mass_g=40, concentration=0.1, volume_ml=250)
    assert name in p.name and name in p.headline and name in p.text


def test_schritt_steht_einmal_in_den_daten_auch_wenn_der_text_ihn_zweimal_nennt():
    w = Working("T")
    c = Step("c", "a / b", "1 / 2", 0.5, "{:.2f} mol/L")
    w.head("{c.symbol} = {c.shown}", c=c)
    w.eq(c, bold=True, after=Caution(". Check it."))
    assert w.text == "# T\n\n**c = 0.50 mol/L**\n\nc = a / b = 1 / 2 = **0.50 mol/L**. Check it."
    d = w.data()
    assert d["results"] == ["s1"] and d["steps"] == [{
        "id": "s1", "symbol": "c", "formula": "a / b", "substituted": "1 / 2", "display": "0.50 mol/L", "value": 0.5, "unit": "mol/L"}]
    assert d["notes"] == [{"text": "Check it.", "warn": True}]


# --- Dieselben Ergebnisse prüft das Panel ------------------------------------------------------------

PANEL = Path(__file__).parent.parent / "chempane" / "ui" / "src" / "__tests__" / "calculations.json"
PANEL_FAELLE = {
    "buffer": ("calculate_ph", dict(topic="buffer", acid_concentration=0.001, base_concentration=0.05, pka=4.76)),
    "content": ("calculate_content", dict(method="titration", weights_mg=[250.0] * 8, factor_mg_per_ml=18.02,
                                          measurements=[13.8, 13.81, 13.79, 13.8, 13.82, 13.78, 13.8, 15.2])),
    "bands": ("predict_spectrum", dict(topic="ir_bands", structure="CCOC(C)=O")),
    "hostile": ("calculate_solution", dict(topic="weigh_in", substance="<img src=x onerror=alert(1)>", molar_mass_g=40,
                                           concentration=0.1, volume_ml=250)),
    # Schritte nur mit Formel, ohne Ergebnis: „Least squares“ (Titel und Zeichen), „SE“ (Zeichen, Zahlen)
    "mixture": ("calculate_lab", next(f["kw"] for f in FAELLE if f["kw"].get("analysis", {}).get("method") == "uv_multicomponent")),
    "ttest": ("calculate_lab", next(f["kw"] for f in FAELLE if f["kw"].get("analysis", {}).get("method") == "one_sample_t")),
}


def test_panel_tests_rechnen_mit_echten_ergebnissen():
    """Neu schreiben: `uv run python -m tests.test_calculation_payload`."""
    _gleich(json.loads(PANEL.read_text(encoding="utf-8")), _panel_daten())


@pytest.mark.parametrize("neu", [{"value": 2.4742}, {"value": 2}, {"display": "2.48"}, {"value": None}, {"mehr": 1}])
def test_vergleich_der_panel_daten_uebersieht_keine_echte_abweichung(neu):
    alt = {"value": 2.4741525120090433, "display": "2.47"}
    _gleich(alt, {"value": 2.474152512009039, "display": "2.47"})
    with pytest.raises(AssertionError):
        _gleich(alt, alt | neu)
    with pytest.raises(AssertionError):
        _gleich({"text": json.dumps(alt)}, {"text": json.dumps(alt | neu)})


def _gleich(soll, ist, ort=""):
    """Alles exakt, nur Kommazahlen auf 1e-12: `sum()` gleicht Rundungsfehler erst ab Python 3.12 aus."""
    assert type(soll) is type(ist), ort
    if isinstance(soll, dict):
        assert soll.keys() == ist.keys(), ort
        for k in soll:
            _gleich(soll[k], ist[k], f"{ort}/{k}")
    elif isinstance(soll, list):
        assert len(soll) == len(ist), ort
        for i, (a, b) in enumerate(zip(soll, ist)):
            _gleich(a, b, f"{ort}[{i}]")
    elif isinstance(soll, float):
        assert ist == pytest.approx(soll, rel=1e-12, abs=0), ort
    elif isinstance(soll, str) and soll.startswith("{") and soll != ist:  # Textblock mit denselben Daten als JSON
        _gleich(json.loads(soll), json.loads(ist), ort + "(JSON)")
    else:
        assert soll == ist, ort


def _panel_daten():
    return {k: calculation_result(getattr(server, tool)(**kw)).model_dump(mode="json", by_alias=True, exclude_none=True)
            for k, (tool, kw) in PANEL_FAELLE.items()}


if __name__ == "__main__":
    PANEL.write_text(json.dumps(_panel_daten(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
