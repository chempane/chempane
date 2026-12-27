"""Konjugation an der Acylseite, getrennt für jedes Carbonyl."""

import pytest

from chempane.spectro import assign_wavenumber, expected_ir_bands


def _carbonyls(smiles):
    return [b for b in expected_ir_bands(smiles) if b["group"].startswith("C=O")]


@pytest.mark.parametrize("smiles,kind,low,high", [
    ("CC(=O)c1ccccc1", "ketone", 1665, 1700),
    ("C=CC(C)=O", "ketone", 1665, 1700),
    ("O=Cc1ccccc1", "aldehyde", 1685, 1710),
    ("C=CC=O", "aldehyde", 1685, 1710),
    ("O=C/C=C/c1ccccc1", "aldehyde", 1660, 1695),
    ("COc1cc(C=O)ccc1O", "aldehyde", 1665, 1670),
    ("COC(=O)c1ccccc1", "ester", 1715, 1730),
    ("C=CC(=O)OC", "ester", 1710, 1730),
    ("Nc1ccc(C(=O)OCC)cc1", "ester", 1678, 1711),
    ("O=C(O)c1ccccc1", "carboxylic acid", 1680, 1700),
    ("C=CC(=O)O", "carboxylic acid", 1690, 1715),
    ("O=C(O)c1ccccc1O", "carboxylic acid", 1650, 1670),
    ("NC(=O)c1ccccc1", "amide", 1630, 1690),
])
def test_acyl_conjugation(smiles, kind, low, high):
    band, = _carbonyls(smiles)
    assert kind in band["group"] and "conjugated" in band["group"]
    assert (band["low"], band["high"]) == (low, high)
    assert "Conjugation can lower" not in band["hint"]
    assert "Do not shift" in band["hint"]


def test_each_carbonyl_keeps_its_own_environment():
    def ranges(s):
        return [(b["low"], b["high"]) for b in _carbonyls(s)]

    assert ranges("CC(=O)CC(=O)c1ccccc1") == [(1705, 1725), (1665, 1700)]
    assert ranges("CC(=O)Oc1ccccc1C(=O)O") == [(1735, 1750), (1680, 1700)]
    assert ranges("CC(=O)Cc1ccccc1") == [(1705, 1725)]
    assert ranges("C=CCC=O") == [(1720, 1740)]
    assert ranges("O=C(O)c1ccc(O)cc1") == [(1680, 1700)]
    assert ranges("COC(=O)c1ccc(N)cc1") == [(1715, 1730)]
    assert ranges("COc1ccc(C=O)cc1") == [(1685, 1710)]
    assert sorted(ranges("CC(=O)c1ccc(=O)[nH]c1")) == [(1640, 1700), (1665, 1700)]


def test_conjugated_classes_before_ring_systems_without_naming_individual_compounds():
    groups = [b["group"] for b in assign_wavenumber(1685)]
    ring = groups.index("C=O (conjugated ring lactam)")
    for kind in ("ketone", "aldehyde", "carboxylic acid"):
        assert any(kind in group and "conjugated" in group for group in groups[:ring])
    assert assign_wavenumber(1715)[0]["group"] == "C=O (ketone)"
    assert not any("benzocaine" in g.lower() or "vanillin" in g.lower() for g in groups)


def test_salicylate_and_ordinary_ester_in_same_molecule():
    bands = _carbonyls("COC(=O)c1ccc(C(=O)OC)cc1O")
    assert [(b["low"], b["high"]) for b in bands] == [(1715, 1730), (1670, 1690)]
    assert "internal H bond" in bands[1]["group"]


def test_amide_i_is_not_doubled_without_a_structure():
    assert sum("amide, band I" in h["group"] for h in assign_wavenumber(1685)) == 1
