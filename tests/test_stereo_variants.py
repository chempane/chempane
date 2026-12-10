"""Stereo-Varianten zeigen (Grundlagen, Etappe 3).

Ein Stoff mit offenen Stereoelementen (Ibuprofen aus PubChem, ein getipptes
SMILES ohne @) bekommt im Panel „Show variants“: alle Stereoisomere als
Vorschaubilder mit R/S- bzw. E/Z-Label, ein Klick zeichnet das gewählte mit
Keilen. Höchstens 3 offene Elemente = 8 Bilder.
"""

import subprocess
import sys
from unittest.mock import patch

import pytest
from rdkit import Chem

from chempane.generator import MAX_STEREO_VARIANTS, stereo_variants
from chempane.server import generate_molecule

IBUPROFEN = "CC(C)Cc1ccc(cc1)C(C)C(=O)O"
TARTARIC = "OC(C(O)C(=O)O)C(=O)O"


def _labels(smiles: str) -> list[str]:
    return [v["descriptor"] for v in stereo_variants(Chem.MolFromSmiles(smiles))]


# --- Aufzählen ----------------------------------------------------------------


def test_one_center_gives_r_and_s():
    assert sorted(_labels(IBUPROFEN)) == ["(R)", "(S)"]


def test_double_bond_gives_e_and_z():
    assert sorted(_labels("CC=CC")) == ["(E)", "(Z)"]


def test_three_centers_give_eight():
    # 2,3,4-Trihydroxypentansäure: drei verschiedene Zentren.
    assert len(_labels("OC(=O)C(O)C(O)C(O)C")) == 8 == MAX_STEREO_VARIANTS


def test_meso_form_is_counted_once():
    # Weinsäure: (R,R), (S,S), meso — drei, nicht vier.
    assert len(_labels(TARTARIC)) == 3


def test_more_than_three_open_elements_give_nothing():
    # Glucose offenkettig: vier offene Zentren = 16, über der Grenze.
    assert _labels("OCC(O)C(O)C(O)C(O)C=O") == []


def test_fully_specified_molecule_has_no_variants():
    assert _labels("C[C@H](N)C(=O)O") == []


def test_only_open_centers_vary():
    # Ein Zentrum fest (S), eines offen: zwei Varianten, beide behalten das feste.
    mol = Chem.MolFromSmiles("C[C@H](O)C(C)N")
    variants = stereo_variants(mol)
    assert len(variants) == 2
    for v in variants:
        # Das feste Zentrum passt nur mit gleicher Konfiguration.
        assert Chem.MolFromSmiles(v["smiles"]).HasSubstructMatch(mol, useChirality=True)
    flipped = Chem.MolFromSmiles("C[C@@H](O)C(C)N")
    assert not any(
        Chem.MolFromSmiles(v["smiles"]).HasSubstructMatch(flipped, useChirality=True)
        for v in variants
    )


def test_input_molecule_stays_untouched():
    mol = Chem.MolFromSmiles(IBUPROFEN)
    before = Chem.MolToSmiles(mol)
    stereo_variants(mol)
    assert Chem.MolToSmiles(mol) == before


def test_variant_smiles_are_fully_specified():
    for v in stereo_variants(Chem.MolFromSmiles(TARTARIC)):
        assert "@" in v["smiles"]


# --- Reihenfolge und RDKit-Schnittstelle ---------------------------------------

# Die Auswahlliste im Panel zeigt die Varianten in dieser Reihenfolge. Sie ist
# die Zählreihenfolge der offenen Elemente (erstes Element wechselt am
# schnellsten) und darf sich mit einem RDKit-Update nicht still ändern: die neue
# Aufzählung (rdEnumerateStereoisomers) liefert dieselben Isomere gemischt.
VARIANT_ORDER = {
    TARTARIC: ["(S,R)", "(S,S)", "(R,R)"],
    "CC=CC(C)O": ["(S,E)", "(R,E)", "(S,Z)", "(R,Z)"],
    "CC(O)C(N)C(=O)O": ["(S,S)", "(R,S)", "(S,R)", "(R,R)"],
    "CC(C)C1CCC(C)CC1O": [
        "(S,S,S)", "(R,S,S)", "(S,R,S)", "(R,R,S)",
        "(S,S,R)", "(R,S,R)", "(S,R,R)", "(R,R,R)",
    ],
    "C[C@H](O)C(N)C=CC": ["(R,S,E)", "(S,S,E)", "(R,S,Z)", "(S,S,Z)"],
    # Bezugsatom der Doppelbindung ist nicht der ranghöchste Substituent:
    "CC=C(C)Cl": ["(E)", "(Z)"],
    "CC(O)C=C(C)Cl": ["(S,E)", "(R,E)", "(S,Z)", "(R,Z)"],
    "CC(=NO)N": ["(E)", "(Z)"],
    # RDKit legt im Isomer andere Bezugsatome an die Bindung als in der Eingabe:
    "ClC(C)=CC(F)=CC": ["(Z,E)", "(Z,Z)", "(E,E)", "(E,Z)"],
    "CCN(CC)CCOC1=CC=C(C=C1)C(=C(C2=CC=CC=C2)Cl)C3=CC=CC=C3": ["(Z)", "(E)"],
    # Zentren, an denen CW/CCW und R/S auseinanderlaufen:
    "CCC1(CC(=O)NC1=O)C": ["(S)", "(R)"],
    "CNC1(CCCCC1=O)C2=CC=CC=C2Cl": ["(R)", "(S)"],
}


@pytest.mark.parametrize("smiles", list(VARIANT_ORDER))
def test_variants_keep_their_counting_order(smiles):
    assert _labels(smiles) == VARIANT_ORDER[smiles]


def test_enumeration_does_not_import_the_deprecated_module():
    """rdkit.Chem.EnumerateStereoisomers ist seit RDKit 2026.9.3 veraltet.

    Eigener Prozess: andere Tests dürfen das Modul geladen haben."""
    code = (
        "import sys\n"
        "from rdkit import Chem\n"
        "from chempane import generator\n"
        f"assert len(generator.stereo_variants(Chem.MolFromSmiles({IBUPROFEN!r}))) == 2\n"
        "cubane = Chem.MolFromSmiles('C12C3C4C1C5C2C3C45')\n"
        "assert generator._single_stereoisomer(cubane, 8) is True\n"
        "assert 'rdkit.Chem.EnumerateStereoisomers' not in sys.modules, 'deprecated module imported'\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr[-2000:]


# Brückenringe: die Brücke legt die Brückenköpfe gegeneinander fest. Die
# frühere Aufzählung bot auch die Kombinationen an, die sich nicht bauen lassen
# (Campher: vier statt zwei). Gegenprobe 10.12.2026: 3D-Einbettung liefert für
# diese Fälle dieselben Isomere wie der Ringfilter der Aufzählung.
CAMPHOR = "CC1(C)C2CCC1(C)C(=O)C2"
TROPANE_ESTER = "COC(=O)[C@@H]1C2CCC(C[C@@H]1OC(=O)c1ccccc1)N2C"
VARENICLINE = "C1C2CNCC1C3=CC4=NC=CN=C4C=C23"


def test_camphor_has_two_variants_not_four():
    assert sorted(_labels(CAMPHOR)) == ["(R,R)", "(S,S)"]


def test_bridged_ester_keeps_only_buildable_variants():
    assert len(_labels(TROPANE_ESTER)) == 2


def test_bridge_with_one_possible_form_reports_no_open_stereo():
    from chempane.generator import find_unspecified_stereo

    mol = Chem.MolFromSmiles(VARENICLINE)
    assert find_unspecified_stereo(mol) == []
    assert stereo_variants(mol) == []


def test_fused_rings_keep_cis_and_trans():
    # Decalin: cis und trans gibt es beide — der Ringfilter darf sie nicht werfen.
    assert len(_labels("C1CCC2CCCCC2C1")) == 2


# --- Tool: generate_molecule(stereo_variants=True) ----------------------------


@pytest.fixture
def _isolate(tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.OUTPUT_DIR", tmp_path / "mol")
    with patch("chempane.server._enrich_properties", return_value={}):
        yield tmp_path


def _resolve(text):
    if text == "ibuprofen":
        return IBUPROFEN, Chem.MolFromSmiles(IBUPROFEN)
    return text, Chem.MolFromSmiles(text)


@patch("chempane.server.resolve", side_effect=_resolve)
def test_tool_returns_a_pick_list_and_draws_nothing(_, _isolate):
    result = generate_molecule("ibuprofen", stereo_variants=True)
    assert result.type == "ambiguous"
    assert sorted(c.label for c in result.candidates) == ["(R)-ibuprofen", "(S)-ibuprofen"]
    assert all(c.svg.startswith("<?xml") and "@" in c.smiles for c in result.candidates)
    assert "2 stereoisomers" in result.message
    assert result.files == {}
    assert not (_isolate / "mol").exists()


@patch("chempane.server.resolve", side_effect=_resolve)
def test_smiles_input_labels_with_the_descriptor_only(_, _isolate):
    result = generate_molecule("CC=CC", stereo_variants=True)
    assert sorted(c.label for c in result.candidates) == ["(E)", "(Z)"]


@patch("chempane.server.resolve", side_effect=_resolve)
def test_too_many_open_elements_is_a_clear_error(_, _isolate):
    with pytest.raises(ValueError, match="at most 3"):
        generate_molecule("OCC(O)C(O)C(O)C(O)C=O", stereo_variants=True)


@patch("chempane.server.resolve", side_effect=_resolve)
def test_nothing_open_is_a_clear_error(_, _isolate):
    with pytest.raises(ValueError, match="no unspecified"):
        generate_molecule("C[C@H](N)C(=O)O", stereo_variants=True)


def test_cage_beside_a_center_gives_two_variants_with_one_descriptor_each():
    """Folgepunkt 10.12.2026: 1-Adamantylethanol hat ein offenes Zentrum. Die
    Brückenköpfe legt der Käfig fest; sie gehören weder in die Zählung noch
    in den Deskriptor."""
    found = stereo_variants(Chem.MolFromSmiles("CC(O)C12CC3CC(CC(C3)C1)C2"))
    assert sorted(v["descriptor"] for v in found) == ["(R)", "(S)"]
    assert len({Chem.CanonSmiles(v["smiles"]) for v in found}) == 2


def test_cage_beside_a_double_bond_gives_e_and_z():
    found = stereo_variants(Chem.MolFromSmiles("CC=CC12CC3CC(CC(C3)C1)C2"))
    assert sorted(v["descriptor"] for v in found) == ["(E)", "(Z)"]


def test_cage_variants_carry_no_tags_on_the_fixed_bridgeheads():
    """Sonst zeichnet die gewählte Variante vier Keile mit H an den Käfig,
    neben dem Hinweis „1 stereocenter“ (Bild angesehen 10.12.2026)."""
    from chempane.generator import find_unspecified_stereo

    for v in stereo_variants(Chem.MolFromSmiles("CC(O)C12CC3CC(CC(C3)C1)C2")):
        mol = Chem.MolFromSmiles(v["smiles"])
        tagged = [a.GetIdx() for a in mol.GetAtoms() if a.GetChiralTag() != Chem.ChiralType.CHI_UNSPECIFIED]
        assert len(tagged) == 1 and mol.GetAtomWithIdx(tagged[0]).GetDegree() == 3
        assert find_unspecified_stereo(mol) == []
    for v in stereo_variants(Chem.MolFromSmiles("CC=CC12CC3CC(CC(C3)C1)C2")):
        assert "@" not in v["smiles"] and ("/" in v["smiles"] or "\\" in v["smiles"])
