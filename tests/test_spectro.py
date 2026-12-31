"""Was man im Spektrum erwarten sollte — aus der Struktur abgeleitet.

Zwei Richtungen, beide Prüfungsstoff:
* Struktur → erwartete IR-Banden und Anzahl der ¹H-Signale
* gemessene Wellenzahl → welche Gruppe kommt infrage

Bewusst deterministisch: Bandenlagen aus einer kuratierten Tabelle, Signalzahl
aus der topologischen Äquivalenz der Protonen. Keine Verschiebungen in ppm —
die kämen nur aus einem ML-Modell und wären geraten.
"""

import pytest

from chempane.spectro import (
    assign_wavenumber,
    expected_ir_bands,
    proton_signals,
)

# --- IR aus der Struktur ----------------------------------------------------


def test_carboxylic_acid_shows_its_two_giveaway_bands():
    bands = expected_ir_bands("CC(=O)O")
    labels = " ".join(b["group"] for b in bands)
    assert "O–H" in labels or "O-H" in labels
    assert "C=O" in labels


def test_ester_carbonyl_sits_higher_than_a_ketone():
    """Die Lage der Carbonylbande unterscheidet die Stoffklassen — genau das
    wird geprüft."""
    ester = [b for b in expected_ir_bands("CC(=O)OC") if "C=O" in b["group"]][0]
    ketone = [b for b in expected_ir_bands("CC(=O)C") if "C=O" in b["group"]][0]
    assert ester["low"] > ketone["low"]


def test_nitrile_is_found():
    assert any("C≡N" in b["group"] for b in expected_ir_bands("CC#N"))


def test_aromatic_ring_is_reported():
    bands = expected_ir_bands("c1ccccc1")
    assert any("aromatic" in b["group"].lower() for b in bands)


def test_alkane_without_functional_groups_still_shows_ch():
    bands = expected_ir_bands("CCCC")
    assert any("C–H" in b["group"] or "C-H" in b["group"] for b in bands)


def test_every_band_carries_range_intensity_and_shape():
    """Ohne Intensität und Form ist eine Bandenlage nicht zuzuordnen."""
    for band in expected_ir_bands("CC(=O)O"):
        assert band["low"] < band["high"]
        assert band["intensity"]
        assert band["shape"]


def test_bands_come_sorted_from_high_to_low_wavenumber():
    """Wie im Spektrum gelesen wird."""
    bands = expected_ir_bands("CC(=O)Oc1ccccc1C(=O)O")
    highs = [b["high"] for b in bands]
    assert highs == sorted(highs, reverse=True)


def test_unparseable_structure_fails_with_a_useful_message():
    with pytest.raises(ValueError, match="not|parse"):
        expected_ir_bands("Q%%%")


# --- Wellenzahl zuordnen ----------------------------------------------------


def test_wavenumber_1715_suggests_a_carbonyl():
    hits = assign_wavenumber(1715)
    assert any("C=O" in h["group"] for h in hits)


def test_wavenumber_3300_offers_the_competing_assignments():
    """3300 ist mehrdeutig — O–H, N–H und Alkin-C–H. Alle drei nennen."""
    groups = " ".join(h["group"] for h in assign_wavenumber(3300))
    assert "O" in groups and "N" in groups


def test_assignment_is_ordered_by_how_central_the_band_sits():
    """Der Treffer, dessen Bereich die Zahl am besten trifft, kommt zuerst."""
    hits = assign_wavenumber(1740)
    assert "C=O" in hits[0]["group"]


def test_wavenumber_outside_the_ir_range_says_so():
    assert assign_wavenumber(50) == []


# --- ¹H-Signale -------------------------------------------------------------


@pytest.mark.parametrize(
    "smiles,signals,integrals",
    [
        ("CCO", 3, [3, 2, 1]),  # Ethanol
        ("Cc1ccccc1", 4, [3, 2, 2, 1]),  # Toluol
        ("CC(C)(C)O", 2, [9, 1]),  # tert-Butanol
        ("CCOC(C)=O", 3, [3, 3, 2]),  # Essigsäureethylester
        ("c1ccccc1", 1, [6]),  # Benzol
    ],
)
def test_proton_signal_counts_match_the_textbook(smiles, signals, integrals):
    r = proton_signals(smiles)
    assert r["count"] == signals
    assert sorted(r["integrals"], reverse=True) == sorted(integrals, reverse=True)


def test_molecule_without_hydrogens_reports_zero():
    r = proton_signals("O=C=O")
    assert r["count"] == 0
    assert "no" in r["explanation"].lower() or "0" in r["explanation"]


def test_result_names_the_diastereotopic_limitation():
    """Die Grenze gehört in die Ausgabe, nicht nur in die Doku — sonst wirkt
    das Ergebnis genauer, als es ist."""
    r = proton_signals("CC(O)CC")
    assert "diastereotop" in r["limitation"].lower()


def test_integrals_sum_to_the_hydrogen_count():
    r = proton_signals("CCO")
    assert sum(r["integrals"]) == 6


def test_nitro_group_fires_on_rdkits_charge_separated_form():
    """Masse-Evaluation 04.11.2026: RDKit speichert jede Nitrogruppe als
    [N+](=O)[O-]; das SMARTS [NX3](=O)=O passte nie — die Regel war tot."""
    for smiles in ("c1ccccc1[N+](=O)[O-]", "C[N+](=O)[O-]"):
        labels = " ".join(b["group"] for b in expected_ir_bands(smiles))
        assert "nitro, antisymmetric" in labels, smiles
        assert "nitro, symmetric" in labels, smiles


@pytest.mark.parametrize(
    "smiles,group,low,high",
    [
        ("CF", "C–F (fluoro compound)", 1000, 1400),
        ("Fc1ccccc1", "C–F (fluoro compound)", 1000, 1400),
        ("CCl", "C–Cl (chloro compound)", 550, 850),
        ("Clc1ccccc1", "C–Cl (chloro compound)", 550, 850),
        ("CBr", "C–Br (bromo compound)", 515, 690),
        ("Brc1ccccc1", "C–Br (bromo compound)", 515, 690),
        ("CI", "C–I (iodo compound)", 500, 600),
        ("Ic1ccccc1", "C–I (iodo compound)", 500, 600),
        ("CS(=O)(=O)N", "S=O (sulfonamide, antisymmetric)", 1335, 1370),
        ("CS(=O)(=O)N", "S=O (sulfonamide, symmetric)", 1155, 1170),
        ("CS(=O)(=O)C", "S=O (sulfone, antisymmetric)", 1300, 1350),
        ("CS(=O)(=O)C", "S=O (sulfone, symmetric)", 1120, 1160),
        ("CS(=O)C", "S=O (sulfoxide)", 1030, 1060),
        ("CC(=S)N", "C=S (thiocarbonyl)", 1050, 1200),
        ("CN=[N+]=[N-]", "N₃ (azide)", 2120, 2160),
        ("CC=NC", "C=N (imine / oxime)", 1640, 1690),
        ("CC=NO", "C=N (imine / oxime)", 1640, 1690),
        ("COP(=O)(OC)OC", "P=O (phosphate)", 1100, 1200),
        ("CP(=O)(OC)OC", "P=O (phosphonate)", 1230, 1260),
        ("CNP(=O)(OC)OC", "P=O (phosphoramide)", 1200, 1275),
        ("COP(=O)(OC)OC", "P–O (phosphorus ester)", 900, 1050),
    ],
)
def test_sourced_ir_extensions_match_distinct_functional_groups(smiles, group, low, high):
    bands = {b["group"]: b for b in expected_ir_bands(smiles)}
    assert group in bands
    assert (bands[group]["low"], bands[group]["high"]) == (low, high)


@pytest.mark.parametrize(
    "smiles,excluded",
    [
        ("[F-]", "C–F (fluoro compound)"),
        ("[Cl-]", "C–Cl (chloro compound)"),
        ("CS(=O)(=O)N", "S=O (sulfone, antisymmetric)"),
        ("CS(=O)(=O)C", "S=O (sulfonamide, antisymmetric)"),
        ("CS(=O)(=O)O", "S=O (sulfone, antisymmetric)"),
        ("CS(=O)(=O)C", "S=O (sulfoxide)"),
        ("NC(=N)N", "C=N (imine / oxime)"),
        ("CC(=N)N", "C=N (imine / oxime)"),
        ("n1ccccc1", "C=N (imine / oxime)"),
        ("CC(=O)N", "C=N (imine / oxime)"),
        ("CP(=O)(OC)OC", "P=O (phosphate)"),
        ("COP(=O)(OC)OC", "P=O (phosphonate)"),
    ],
)
def test_ir_extensions_do_not_confuse_ions_or_neighbouring_classes(smiles, excluded):
    assert excluded not in {b["group"] for b in expected_ir_bands(smiles)}


def test_enamine_nh_has_secondary_amine_band_without_claiming_amide_is_amine():
    assert "N–H (secondary amine)" not in {b["group"] for b in expected_ir_bands("CC(=O)NC")}
    assert "N–H (secondary amine)" in {b["group"] for b in expected_ir_bands("C=CNC")}


_RING_DICARBONYL = {
    "C=O (uracil / xanthine ring, upper band)",
    "C=O (uracil / xanthine ring, lower band)",
}


@pytest.mark.parametrize(
    "smiles,upper,lower",
    [
        # Hanes et al. 2023, Tabelle I (in CH3CN)
        ("Cn1c(=O)c2c(ncn2C)n(C)c1=O", 1707, 1663),
        ("CN1C(=O)C2=C(N=CN2C)N(C)C1=O", 1707, 1663),
        ("Cn1c(=O)c2[nH]cnc2n(C)c1=O", 1710, 1666),
        ("Cn1cnc2c1c(=O)n(C)c(=O)[nH]2", 1719, 1672),
        # NIST WebBook, KBr
        ("O=c1cc[nH]c(=O)[nH]1", 1714, 1661),
        ("O=c1cc[nH]c(=O)[nH]1", 1734, 1645),  # beide Banden sind im KBr aufgespalten
        ("Cc1c[nH]c(=O)[nH]c1=O", 1729, 1671),
    ],
    ids=["koffein", "koffein-kekule", "theophyllin", "paraxanthin", "uracil", "uracil-aufspaltung",
         "thymin"],
)
def test_xanthines_and_uracils_show_both_ring_carbonyl_bands(smiles, upper, lower):
    """RDKit nimmt den Ring als aromatisch wahr; ein SMARTS mit [CX3]
    (aliphatisch) übersah beide C=O (Befund Koffein, 22.12.2026)."""
    bands = {b["group"]: b for b in expected_ir_bands(smiles) if "C=O" in b["group"]}
    assert set(bands) == _RING_DICARBONYL
    for suffix, measured in (("upper", upper), ("lower", lower)):
        band = bands[f"C=O (uracil / xanthine ring, {suffix} band)"]
        assert band["low"] <= measured <= band["high"]


@pytest.mark.parametrize(
    "smiles,carbonyls",
    [
        ("c1ncc2[nH]cnc2n1", set()),  # Purin: gleiches Gerüst, kein C=O
        ("COc1ccnc(OC)n1", set()),  # 2,4-Dimethoxypyrimidin: O am Ring, kein C=O
        ("c1c[nH]cn1", set()),  # Imidazol
        ("CC(N)=O", {"C=O (amide, band I)"}),  # Acetamid
        ("CCC1(CC)C(=O)NC(=O)NC1=O", {"C=O (amide, band I)"}),  # Barbital
    ],
    ids=["purin", "dimethoxypyrimidin", "imidazol", "acetamid", "barbital"],
)
def test_ring_carbonyl_bands_stay_out_of_other_structures(smiles, carbonyls):
    groups = {b["group"] for b in expected_ir_bands(smiles)}
    assert {g for g in groups if "C=O" in g} == carbonyls


def test_ring_carbonyl_does_not_outrank_the_ketone_at_1715():
    """Bei gleich mittiger Lage steht die häufigere Gruppe vorn."""
    assert assign_wavenumber(1715)[0]["group"] == "C=O (ketone)"


@pytest.mark.parametrize("smiles", [
    "O=c1cccc[nH]1", "Nc1cc[nH]c(=O)n1", "Nc1nc2[nH]cnc2c(=O)[nH]1",
    "O=c1[nH]cnc2ccccc12", "O=c1cc[nH]c2ccccc12", "Cn1ccccc1=O",
])
def test_conjugated_ring_carbonyl_and_only_actual_ring_nh(smiles):
    bands = expected_ir_bands(smiles)
    assert len([b for b in bands if "C=O" in b["group"]]) == 1
    assert any("N–H (ring" in b["group"] for b in bands) == ("[nH]" in smiles)


@pytest.mark.parametrize("smiles", ["n1ccccc1", "COc1ccccn1", "Oc1ccccc1"])
def test_no_carbonyl_or_carbonyl_note(smiles):
    from chempane.server import predict_spectrum

    assert "C=O" not in predict_spectrum(topic="ir_bands", structure=smiles).text


def test_ring_lactam_ranges_cover_condensed_phase_only():
    # Matrixwerte (Cytosin 1720 / 3471 in Ar) liegen bewusst außerhalb:
    # die Tabelle beschreibt KBr, ATR und Lösung wie ihre übrigen Zeilen.
    bands = {b["group"]: (b["low"], b["high"]) for b in expected_ir_bands("O=c1cccc[nH]1")}
    assert bands["C=O (conjugated ring lactam)"] == (1640, 1700)
    assert bands["N–H (ring lactam)"] == (2840, 3250)


@pytest.mark.parametrize("wavenumber", [1715, 3300])
def test_ring_lactam_does_not_claim_ketone_or_free_nh_positions(wavenumber):
    assert all("ring lactam" not in h["group"] for h in assign_wavenumber(wavenumber))


@pytest.mark.parametrize(
    "smiles,blocked,ring,peak",
    [
        ("Cn1c(=O)c2[nH]cnc2n(C)c1=O", "Cn1c(=O)c2n(C)cnc2n(C)c1=O", "imidazole", 3120),
        ("Cn1cnc2c1c(=O)[nH]c(=O)n2C", "Cn1cnc2c1c(=O)n(C)c(=O)n2C", "imide", 3114),
        ("c1cnc[nH]1", "c1cncn1C", "imidazole", 2616),
        ("c1cc[nH]c1", "c1ccn(C)c1", "pyrrole", 3400),
        ("c1ccc2[nH]ccc2c1", "c1ccc2n(C)ccc2c1", "pyrrole", 3401),
    ],
    ids=["theophyllin", "theobromin", "imidazol", "pyrrol", "indol"],
)
def test_ring_nh_stretch_disappears_on_methylation(smiles, blocked, ring, peak):
    def stretches(structure):
        return [b for b in expected_ir_bands(structure) if "N–H" in b["group"]]

    assert len(stretches(smiles)) == 1
    band = stretches(smiles)[0]
    assert ring in band["group"]
    assert band["low"] <= peak <= band["high"]
    assert not stretches(blocked)
    assert band["group"] in {h["group"] for h in assign_wavenumber(peak)}


def test_theophylline_names_the_observed_peak_within_the_broad_class_range():
    from chempane.remote import remote_predict_spectrum
    from chempane.server import predict_spectrum

    structure = "N1(C)C(=O)N(C)C=2N=CNC2C1=O"
    result = predict_spectrum(topic="ir_bands", structure=structure).text
    assert "3120 cm⁻¹" in result
    assert result.count("| N–H (imidazole ring)") == 1
    assert result.count("| C=O (uracil / xanthine ring") == 2
    assert remote_predict_spectrum(topic="ir_bands", structure=structure).text == result


@pytest.mark.parametrize(
    "peak,common,specific",
    [
        (2850, ["O–H (carboxylic acid)", "C–H (aldehyde)", "C–H (alkane, sp³)"], "imidazole ring"),
        (2870, ["O–H (carboxylic acid)", "C–H (alkane, sp³)"], "imidazole ring"),
        (3130, ["O–H (carboxylic acid)", "N–H (amide)"], "xanthine imide"),
        (3450, ["O–H (alcohol)", "O–H (phenol)", "N–H (primary amine)",
                "N–H (secondary amine)", "N–H (amide)"], "pyrrole ring"),
    ],
)
def test_unassigned_peak_lists_general_groups_before_specific_rings(peak, common, specific):
    groups = [h["group"] for h in assign_wavenumber(peak)]
    assert groups[:len(common)] == common
    assert f"N–H ({specific})" in groups[len(common):]


def test_assignment_explains_order_without_claiming_probabilities():
    from chempane.server import predict_spectrum

    result = predict_spectrum(topic="assign_wavenumber", wavenumber=3450).text
    assert "Most likely" not in result
    assert "General groups first" in result


@pytest.mark.parametrize("smiles", [
    "[2H]n1ccnc1", "[2H]n1cccc1", "[2H]n1c(=O)n(C)c2ncn(C)c2c1=O", "[2H]n1ccccc1=O",
])
def test_ring_nd_is_not_nh(smiles):
    assert not any(b["group"].startswith("N–H") for b in expected_ir_bands(smiles))


@pytest.mark.parametrize("smiles,peak", [("O=c1cc[nH]c(=O)[nH]1", 3106), ("Cc1c[nH]c(=O)[nH]c1=O", 3024)])
def test_pyrimidinediones_show_one_nh_envelope_and_keep_both_carbonyls(smiles, peak):
    bands = expected_ir_bands(smiles)
    nh = [b for b in bands if b["group"].startswith("N–H")]
    assert len(nh) == 1
    assert nh[0]["low"] <= peak <= nh[0]["high"]
    assert {b["group"] for b in bands if "C=O" in b["group"]} == _RING_DICARBONYL


@pytest.mark.parametrize(
    "smiles,peak",
    [
        ("c1cn[nH]c1", 3180),
        ("c1ccc2[nH]ncc2c1", 3410),
        ("[nH]1ncnc1", 2400),
        ("c1ccc2[nH]nnc2c1", 2991),
        ("[nH]1nnnc1", 2300),
        ("O=c1[nH]c2ccccc2[nH]1", 3250),
        ("O=c1[nH]c(=O)[nH]c2[nH]c(=O)[nH]c12", 3018),
    ],
    ids=["pyrazol", "indazol", "triazol", "benzotriazol", "tetrazol", "benzimidazolon", "harnsäure"],
)
def test_specific_ring_nh_covers_observation_and_requires_protium(smiles, peak):
    def nh(s):
        return [b for b in expected_ir_bands(s) if b["group"].startswith("N–H")]

    bands = nh(smiles)
    assert len(bands) == 1
    assert bands[0]["low"] <= peak <= bands[0]["high"]
    assert not nh(smiles.replace("[nH]", "n([2H])") if not smiles.startswith("[nH]")
                  else "[2H]n" + smiles[4:])


@pytest.mark.parametrize("smiles", [
    "O=Cc1ccc[nH]1",
    "C1=CC2=CC3=CC=C(N3)C=C4C=CC(=N4)C=C5C=CC(=N5)C=C1N2",
])
def test_pyrrole_range_is_not_transferred_to_formyl_or_macrocyclic_rings(smiles):
    assert "N–H (pyrrole ring)" not in {b["group"] for b in expected_ir_bands(smiles)}


# NIST WebBook, stärkste Absorption bei 2850–3000 geteilt durch die stärkste
# Bande des Spektrums: Ethylacetat (Gas) 0,17–0,18, Hexan und Decan 1,00.
@pytest.mark.parametrize("smiles", ["CCOC(C)=O", "CCCCCC"])
def test_alkane_ch_intensity_does_not_promise_a_dominant_band(smiles):
    band = next(b for b in expected_ir_bands(smiles) if b["group"] == "C–H (alkane, sp³)")
    assert band["intensity"] == "medium to strong"
    assert "ethyl acetate" in band["hint"]
