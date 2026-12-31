"""Atomökonomie an der Reaktionsbilanz.

Definition (Trost, Science 1991, 254, 1471; Lehrbuchform): Molmasse des
Zielprodukts mal Koeffizient, geteilt durch die Summe der Molmassen aller
Edukte mal Koeffizient. Die Erwartungswerte unten sind von Hand aus den
Standard-Atommassen gerechnet, nicht aus dem geprüften Code.
"""

import pytest
from rdkit import Chem

from chempane.reaction_balance import check_balance


def _mols(*smiles):
    return [Chem.MolFromSmiles(s) for s in smiles]


def _check(left, right, labels=None, arrow="forward", coefficients=None):
    return check_balance(
        _mols(*left), _mols(*right), arrow=arrow, coefficients=coefficients, labels=labels
    )


def test_fischer_veresterung_handwert():
    # 88,11 / (60,05 + 46,07) = 83,0 %
    b = _check(
        ["CC(=O)O", "CCO"], ["CC(=O)OCC", "O"],
        labels=["Acetic acid", "Ethanol", "Ethyl acetate", "Water"],
    )
    assert b.balanced
    assert b.atomEconomy == pytest.approx(83.0, abs=0.05)
    assert "Ethyl acetate" in b.atomEconomyNote
    assert "88.1" in b.atomEconomyNote and "106.1" in b.atomEconomyNote
    assert "83.0 %" in b.atomEconomyNote


def test_gezeichnete_koeffizienten_zaehlen_mit():
    # 2 H2 + O2 → 2 H2O: alles landet im Produkt, 100 %
    b = _check(["[H][H]", "O=O"], ["O"], coefficients=[2, 1, 2])
    assert b.balanced
    assert b.atomEconomy == pytest.approx(100.0, abs=0.01)


def test_koeffizient_ungleich_eins_am_zielprodukt():
    # CH4 + 2 Cl2 → CH2Cl2 + 2 HCl: 84,93 / (16,04 + 2·70,90) = 53,8 %
    b = _check(["C", "ClCl"], ["ClCCl", "Cl"], coefficients=[1, 2, 1, 2])
    assert b.balanced
    assert b.atomEconomy == pytest.approx(53.8, abs=0.05)


def test_unausgeglichen_mit_vorschlag_rechnet_mit_dem_vorschlag_und_sagt_es():
    b = _check(["[H][H]", "O=O"], ["O"])
    assert not b.balanced
    assert b.suggestedCoefficients == [2, 1, 2]
    assert b.atomEconomy == pytest.approx(100.0, abs=0.01)
    assert "suggested coefficients" in b.atomEconomyNote


def test_unausgeglichen_ohne_vorschlag_nennt_keine_zahl():
    b = _check(["CC(=O)O", "CCO"], ["CC(=O)OCC"])  # Wasser fehlt
    assert not b.balanced and b.suggestedCoefficients is None
    assert b.atomEconomy is None
    assert "balanced equation" in b.atomEconomyNote


def test_retropfeil_ziel_steht_links():
    # Ziel ⇒ Vorstufen: Ethylacetat ⇒ Essigsäure + Ethanol ist nicht
    # ausgeglichen; mit Wasser links wäre das Ziel trotzdem das erste links.
    b = _check(
        ["CC(=O)OCC", "O"], ["CC(=O)O", "CCO"], arrow="retro",
        labels=["Ethyl acetate", "Water", "Acetic acid", "Ethanol"],
    )
    assert b.atomEconomy == pytest.approx(83.0, abs=0.05)
    assert "Ethyl acetate" in b.atomEconomyNote


def test_hinweis_auf_reagenzien_am_pfeil():
    b = _check(["CC(=O)O", "CCO"], ["CC(=O)OCC", "O"])
    assert "over the arrow" in b.atomEconomyNote


@pytest.mark.parametrize("inputs,outputs,formulas,product,coeffs", [
    (["CC(=O)C", "O=Cc1ccccc1"], ["O=C(/C=C/c1ccccc1)/C=C/c1ccccc1", "O"],
     ["C3H6O", "C7H6O"], "C17H14O", [1, 2, 1, 2]),
    (["C=CCCCCCCCC", "[H][H]"], ["CCCCCCCCCC"], ["C10H20", "H2"], "C10H22", [1, 1, 1]),
    (["C=CCCCCCCCCCCC", "[H][H]"], ["CCCCCCCCCCCCC"], ["C13H26", "H2"], "C13H28", [1, 1, 1]),
])
def test_product_mass_in_both_tools(inputs, outputs, formulas, product, coeffs, monkeypatch, tmp_path):
    from chempane import server

    monkeypatch.setattr(server, "REACTION_DIR", tmp_path)
    reaction = server.generate_reaction(inputs, outputs, coefficients=coeffs, formats=["svg"])
    calculation = server.calculate_solution("yield", substance=product, reactants=formulas,
                                            reactant_masses_g=[1, 1], coefficients=coeffs[:3]).text
    mass = reaction.balance.atomEconomyNote.split(": ")[1].split(" /")[0]
    assert f"· {mass} g/mol" in calculation
