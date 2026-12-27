"""Lage gemessener Banden in Vorhersage und Rückwärtssuche."""

import pytest

from chempane.spectro import assign_wavenumber, expected_ir_bands


@pytest.mark.parametrize("structure,fragment,peak", [
    ("CC(c1ccccc1)C", "aromatic ring", 1602),
    ("O=C/C=C/c1ccccc1", "aromatic ring", 1611),
    ("O=C(O)CCC(=O)c1ccc(-c2ccccc2)cc1", "aromatic ring", 1604),
    ("O=C(c1ccccc1)c1ccccc1", "diaryl", 1662),
    ("CC1=CC(=O)CCC1", "cyclic enone", 1660),
    ("CC(=O)C1CCC2C1CCC1C2CCC2=CC(=O)CCC21", "cyclic enone", 1662),
    ("CC(=O)C1CCC2C1CCC1C2CCC2=CC(=O)CCC21", "methyl ketone", 1700),
    ("O=C(c1ccccc1)n1cccc1", "N-aroyl", 1698),
    ("COc1ccc2c(c1)c(CC(=O)O)c(C)n2C(=O)c1ccc(Cl)cc1", "N-aroyl", 1691.5),
    ("O=C(c1ccccc1)n1ccc2ccccc21", "N-aroyl", 1680),
    ("CC(=O)n1ccc2ccccc21", "N-acetyl", 1728.4),
    ("CC(=O)n1c(CCc2ccccc2)cc2ccccc21", "N-acetyl", 1704),
    ("Cc1cccc(Nc2ccccc2C(=O)O)c1C", "fenamate", 1650),
    ("FC(F)(F)c1cccc(Nc2ccccc2C(=O)O)c1", "fenamate", 1654),
    ("O=C(O)c1ccccc1O", "internal H bond", 1671),
    ("COc1cc2c(cc1Cl)OC1(CC(=O)C=C(OC)C1C)C2=O", "benzofuran", 1708),
])
def test_measured_band_in_both_directions(structure, fragment, peak):
    matches = [b for b in expected_ir_bands(structure) if fragment in b["group"]]
    band, = matches
    assert band["low"] <= peak <= band["high"]
    assert any(all(hit[k] == band[k] for k in ("group", "low", "high"))
               for hit in assign_wavenumber(peak))


def test_arylpropionic_acid_solid_state_and_other_acids():
    def acid(s):
        return next(b for b in expected_ir_bands(s) if b["group"].startswith("C=O (carboxylic acid)"))

    for s in ("COc1ccc2cc(C(C)C(=O)O)ccc2c1", "CC(C(=O)O)c1ccccc1"):
        b = acid(s)
        assert (b["low"], b["high"]) == (1700, 1725)
        assert "solid" in b["hint"] and "1686" in b["hint"] and "1729" in b["hint"]
    assert "1729" not in acid("CCC(=O)O")["hint"]
    assert "fenamate" not in acid("CN(C)c1ccccc1C(=O)O")["group"]


def test_n_acyl_is_exocyclic_and_keeps_other_sites():
    def bands(s):
        return [b for b in expected_ir_bands(s) if b["group"].startswith("C=O")]

    mixed = bands("COc1ccc2c(c1)c(CC(=O)O)c(C)n2C(=O)c1ccc(Cl)cc1")
    assert len(mixed) == 2 and any("carboxylic acid" in b["group"] for b in mixed)
    for s in ("O=c1cccc[nH]1", "CC(=O)Nc1ccccc1", "Cn1c(=O)c2[nH]cnc2n(C)c1=O"):
        assert not any("N-acetyl" in b["group"] or "N-aroyl" in b["group"] for b in bands(s))
    assert "gas" in bands("CC(=O)n1cccc1")[0]["hint"]


def test_other_fenamate_crystal_and_paired_acid_bands():
    acid = next(b for b in expected_ir_bands("Cc1c(Cl)cccc1Nc1ccccc1C(=O)O")
                if "fenamate" in b["group"])
    assert acid["low"] <= 1661 <= acid["high"]
    assert any("fenamate" in b["group"] for b in assign_wavenumber(1661))


@pytest.mark.parametrize("peak", [1686, 1729])
def test_solid_acid_pair_is_an_alternative_in_reverse_lookup(peak):
    hits = assign_wavenumber(peak)
    pair, = [h for h in hits if "2-arylpropionic" in h["group"]]
    assert "solid" in pair["hint"] and "example" in pair["hint"]
    assert not any("2-arylpropionic" in h["group"] for h in assign_wavenumber(1696))
