"""Ausbeute: limitierendes Edukt, theoretische und prozentuale Ausbeute.

Handwerte (Standard-Atommassen):
Salicylsäure C7H6O3 138,12 g/mol, Acetanhydrid C4H6O3 102,09 g/mol,
Acetylsalicylsäure C9H8O4 180,16 g/mol.
2,00 g Salicylsäure = 14,48 mmol; 5,00 g Acetanhydrid = 48,98 mmol →
Salicylsäure limitiert; theoretisch 14,48 mmol · 180,16 = 2,609 g;
2,10 g erhalten = 80,5 %.
"""

import pytest

from chempane import solution as sol


def test_aspirin_handwert():
    r = sol.reaction_yield(
        reactants=["C7H6O3", "C4H6O3"], masses_g=[2.00, 5.00], product="C9H8O4",
        actual_g=2.10,
    )
    assert r["limiting"] == "C7H6O3"
    assert r["theoretical_g"] == pytest.approx(2.609, abs=0.002)
    assert r["percent"] == pytest.approx(80.5, abs=0.1)
    assert len(r["steps"]) >= 4


def test_koeffizienten_entscheiden_ueber_das_limitierende_edukt():
    # 2 H2 + O2 → 2 H2O: 4,00 g H2 (1,984 mol; /2 = 0,992) gegen 16,00 g O2
    # (0,500 mol; /1 = 0,500) → O2 limitiert, 2 · 0,500 mol · 18,015 = 18,02 g
    r = sol.reaction_yield(
        reactants=["H2", "O2"], masses_g=[4.00, 16.00], product="H2O",
        coefficients=[2, 1, 2],
    )
    assert r["limiting"] == "O2"
    assert r["theoretical_g"] == pytest.approx(18.02, abs=0.01)
    assert r["percent"] is None


def test_fehler_bei_ungleichen_listen_und_falscher_koeffizientenzahl():
    with pytest.raises(ValueError, match="one mass per reactant"):
        sol.reaction_yield(reactants=["H2", "O2"], masses_g=[1.0], product="H2O")
    with pytest.raises(ValueError, match="coefficients"):
        sol.reaction_yield(reactants=["H2", "O2"], masses_g=[1.0, 1.0], product="H2O", coefficients=[2, 1])
    with pytest.raises(ValueError, match="greater than 0"):
        sol.reaction_yield(reactants=["H2"], masses_g=[0.0], product="H2O")


def test_mehr_als_hundert_prozent_bekommt_einen_hinweis():
    r = sol.reaction_yield(reactants=["C7H6O3"], masses_g=[1.0], product="C9H8O4", actual_g=2.0)
    assert r["percent"] > 100
    assert any("above 100" in n for n in r["notes"])


def test_werkzeug_gibt_den_rechenweg_aus():
    from chempane import server

    text = server.calculate_solution(
        topic="yield", reactants=["C7H6O3", "C4H6O3"], reactant_masses_g=[2.0, 5.0],
        substance="C9H8O4", mass_g=2.10,
    ).text
    assert "80.5 %" in text and "limiting" in text.lower() and "2.61 g" in text
