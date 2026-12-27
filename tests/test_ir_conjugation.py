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
    ("COc1cc(C=O)ccc1O", "aldehyde", 1660, 1700),
    ("COC(=O)c1ccccc1", "ester", 1715, 1730),
    ("C=CC(=O)OC", "ester", 1710, 1730),
    ("Nc1ccc(C(=O)OCC)cc1", "ester", 1675, 1715),
    ("O=C(O)c1ccccc1", "carboxylic acid", 1680, 1700),
    ("C=CC(=O)O", "carboxylic acid", 1690, 1715),
    ("O=C(O)c1ccccc1O", "carboxylic acid", 1650, 1675),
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
    assert ranges("CC(=O)Oc1ccccc1C(=O)O") == [(1750, 1770), (1680, 1700)]
    assert ranges("CC(=O)Cc1ccccc1") == [(1705, 1725)]
    assert ranges("C=CCC=O") == [(1720, 1740)]
    assert ranges("O=C(O)c1ccc(O)cc1") == [(1680, 1700)]
    assert ranges("COC(=O)c1ccc(N)cc1") == [(1675, 1715)]
    assert ranges("COc1ccc(C=O)cc1") == [(1660, 1700)]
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


@pytest.mark.parametrize("smiles,low,high", [
    ("CCOC(=O)c1ccc(N)cc1", 1675, 1715),
    ("CCN(CC)CCOC(=O)c1ccc(N)cc1", 1675, 1715),
    ("COC(=O)c1ccc(N)cc1", 1675, 1715),
    ("COC(=O)c1ccc(O)cc1", 1675, 1715),
    ("COC(=O)c1ccccc1NC", 1675, 1715),
    ("O=Cc1ccc(O)c(OC)c1", 1660, 1700),
    ("O=Cc1ccc(O)cc1", 1660, 1700),
    ("COc1ccc(C=O)cc1", 1660, 1700),
    ("O=Cc1ccccc1OC", 1660, 1700),
    ("CC(=O)c1ccc(N)cc1", 1645, 1685),
    ("CC(=O)c1ccc(OC)cc1", 1645, 1685),
    ("CC(=O)c1ccccc1O", 1645, 1685),
    ("CC(=O)c1ccc(N(C)C)cc1", 1645, 1685),
])
def test_aryl_donor_class(smiles, low, high):
    band, = _carbonyls(smiles)
    assert "donor" in band["group"]
    assert (band["low"], band["high"]) == (low, high)
    assert "hydrogen bonding" in band["hint"].lower()
    assert "solid" in band["hint"].lower()
    assert "benzocaine" not in str(band).lower() and "vanillin" not in str(band).lower()


def test_donor_position_charge_and_ester_side():
    for s in ("O=Cc1cccc(O)c1", "O=Cc1ccc([NH3+])cc1", "O=Cc1ccc(OC(C)=O)cc1",
              "O=Cc1ccc(NC(C)=O)cc1", "O=Cc1ccc(CO)cc1", "O=Cc1ccc([N+](=O)[O-])cc1"):
        assert not any("donor" in b["group"] for b in _carbonyls(s))
    assert "donor" in _carbonyls("O=C(O)c1ccc(O)cc1")[0]["hint"]
    assert "internal H bond" in _carbonyls("O=Cc1ccccc1O")[0]["group"]
    assert "internal H bond" in _carbonyls("COC(=O)c1ccccc1O")[0]["group"]
    assert len(_carbonyls("O=Cc1ccc(O)cc1.CC(=O)Oc1ccccc1")) == 2


def test_distinct_ester_oxygen_effect_and_mixed_sites():
    for s in ("CC(=O)Oc1ccccc1", "CC(=O)OC=C", "CC(=O)Oc1ccccc1C(=O)O"):
        ester = next(b for b in _carbonyls(s) if "ester" in b["group"])
        assert "O-aryl" in ester["group"] and (ester["low"], ester["high"]) == (1750, 1770)
        assert "Do not raise this range again" in ester["hint"]
        assert "can lower" not in ester["hint"] and "solution" in ester["hint"]
    for s in ("CC(=O)OCc1ccccc1", "CC(=O)OCC=C"):
        assert _carbonyls(s)[0]["group"] == "C=O (ester)"
    assert len(_carbonyls("CC(=O)Oc1ccc(C(=O)OC)cc1")) == 2
    assert "both" in _carbonyls("O=C(Oc1ccccc1)c1ccccc1")[0]["hint"].lower()


def test_donor_and_oxygen_side_in_reverse_lookup():
    assert any("O-aryl" in h["group"] for h in assign_wavenumber(1766))
    assert any("donor" in h["group"] and "ester" in h["group"] for h in assign_wavenumber(1685))
    assert assign_wavenumber(1685)[0]["group"] == "C=O (ketone) — conjugated"
