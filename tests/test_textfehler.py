"""Drei alte Textfehler, beim Rechen-Panel (W26) aufgefallen, korrigiert am 31.12.2026."""

import pytest

from chempane import server
from chempane.tlc import _plate_title


@pytest.mark.parametrize("kw, zeichen, anzeige, wert", [
    (dict(stock_concentration=1, final_concentration=0.1, final_volume_ml=100), "V₁", "10 mL", 10),
    (dict(stock_concentration=1, stock_volume_ml=10, final_volume_ml=100), "c₂", "0.1 mol/L", 0.1),
    (dict(stock_concentration=1, stock_volume_ml=10, final_concentration=0.1), "V₂", "100 mL", 100),
    (dict(stock_volume_ml=10, final_concentration=0.1, final_volume_ml=100), "c₁", "1 mol/L", 1),
])
def test_verduennung_nennt_den_gesuchten_wert(kw, zeichen, anzeige, wert):
    p = server.calculate_solution("dilution", **kw)
    assert f"- Result: **{zeichen} = {anzeige}**" in p.text and "solved for" not in p.text
    schritt = next(s for s in p.steps if s.title == "Dilution law")
    assert schritt.value == pytest.approx(wert) and schritt.display in (anzeige, f"{zeichen} = {anzeige}")


ORAL = dict(topic="oral", dose_mg=500, vd_l=40, ke_per_h=0.5, time_h=2)


def test_oral_mit_ka_gleich_ke_zeigt_den_grenzfall_statt_null_durch_null():
    p = server.calculate_pharmacokinetics(**ORAL, ka_per_h=0.5)
    assert "- tmax = 1/ke = 1 / 0.5 = 2 h" in p.text
    assert "- C(t) = F·D·ka·t·e^(−ke·t) / Vd" in p.text
    assert "ka − ke" not in p.text and "0.5 − 0.5" not in p.text and "flip-flop" not in p.text
    assert "ka = ke" in p.text


@pytest.mark.parametrize("ka", [0.5 * (1 + 1e-10), 0.1 + 0.4])
def test_grenzfall_gilt_wo_auch_die_rechnung_ihn_nimmt(ka):
    assert "ka − ke" not in server.calculate_pharmacokinetics(**ORAL, ka_per_h=ka).text


def test_oral_sonst_unveraendert():
    schnell, langsam = (server.calculate_pharmacokinetics(**ORAL, ka_per_h=k).text for k in (1.5, 0.1))
    assert "ln(1.5/0.5) / (1.5 − 0.5)" in schnell and "flip-flop" not in schnell
    assert "ln(0.1/0.5) / (0.1 − 0.5)" in langsam and "ka < ke is the flip-flop case" in langsam


@pytest.mark.parametrize("titel, soll", [
    ("TLC of spinach pigments", "TLC of spinach pigments"), ("tlc: ester", "tlc: ester"), ("TLC", "TLC"),
    ("Spinach pigments", "TLC: Spinach pigments"), ("TLCK test", "TLC: TLCK test"), ("HPTLC plate", "TLC: HPTLC plate"), ("", "TLC plate"),
])
def test_dc_titel_nennt_tlc_nur_einmal(titel, soll):
    assert _plate_title(titel) == soll
