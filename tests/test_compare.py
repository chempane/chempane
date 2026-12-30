"""Tests für den Molekül-Vergleich (MCS-Differenz-Highlights, Panel-Grid).

Spec (2026-06-11): 2-4 Strukturen nebeneinander; das gemeinsame Gerüst
(Maximum Common Substructure) bleibt neutral, die UNTERSCHIEDE werden
hervorgehoben — didaktisch ist die Differenz das Lernziel ("Was
unterscheidet Ibuprofen von Naproxen?").
"""

from rdkit import Chem
from rdkit.Chem import AllChem

from chempane.image_export import (
    PNG_MAGIC,
    _mcs_diff_highlights,
    render_comparison_png,
    render_comparison_svg,
)


def _mols(*smiles_list):
    out = []
    for s in smiles_list:
        mol = Chem.MolFromSmiles(s)
        AllChem.Compute2DCoords(mol)
        out.append(mol)
    return out


def test_diff_highlights_mark_only_the_difference():
    """Toluol vs. Chlorbenzol: MCS ist der Benzolring — markiert wird je
    genau der Substituent (Atom 0 in beiden SMILES)."""
    mols = _mols("Cc1ccccc1", "Clc1ccccc1")
    atom_hl, bond_hl = _mcs_diff_highlights(mols)
    assert atom_hl == [[0], [0]]
    # die Bindung zum Substituenten gehört zur Differenz
    assert all(len(b) == 1 for b in bond_hl)


def test_identical_molecules_have_no_highlights():
    mols = _mols("CCO", "CCO")
    atom_hl, bond_hl = _mcs_diff_highlights(mols)
    assert atom_hl == [[], []]
    assert bond_hl == [[], []]


def test_subset_molecule_highlights_nothing_on_the_smaller():
    """Ethanol ⊂ Propanol: beim Ethanol ist nichts verschieden, beim
    Propanol genau ein C."""
    mols = _mols("CCO", "CCCO")
    atom_hl, _ = _mcs_diff_highlights(mols)
    assert atom_hl[0] == []
    assert len(atom_hl[1]) == 1


def test_render_comparison_png_and_svg():
    mols = _mols("Cc1ccccc1", "Clc1ccccc1", "Oc1ccccc1")
    png = render_comparison_png(mols, labels=["Toluene", "Chlorobenzene", "Phenol"])
    assert png[: len(PNG_MAGIC)] == PNG_MAGIC
    svg = render_comparison_svg(mols, labels=["Toluene", "Chlorobenzene", "Phenol"])
    assert "<svg" in svg
    # Highlights rendern als gefüllte Ellipsen hinter den Atomen
    assert "<ellipse" in svg


def _sterols():
    return _mols(
        "CC(C)CCC[C@@H](C)[C@H]1CC[C@H]2[C@@H]3CC=C4C[C@@H](O)CC[C@]4(C)[C@H]3CC[C@]12C",
        "C[C@H](/C=C/[C@H](C)C(C)C)[C@H]1CC[C@@H]2[C@@]1(CC[C@H]3C2=CC=C4[C@@]3(CC[C@@H](C4)O)C)C",
    )


def test_sterol_diff_only_extra_methyl_and_two_order_changes():
    mols = _sterols()
    # C22–C23 und C7–C8 auf beiden Seiten, zusätzlich C24–Methyl rechts.
    for step in (1, -1):
        for timeout in (1, None):
            atoms, bonds = _mcs_diff_highlights(mols[::step], mcs_timeout=timeout)
            assert atoms == [[], [5]][::step]
            assert bonds == [[4, 12], [2, 4, 17]][::step]


def test_ring_order_change_keeps_every_atom_in_scaffold():
    atoms, bonds = _mcs_diff_highlights(_mols("C1CCCCC1", "C1=CCCCC1"))
    assert atoms == [[], []]
    assert len(bonds[0]) == 1 and bonds[1] == [0]


def test_sterol_drawing_aligns_core_without_changing_input_or_stereo(monkeypatch):
    from rdkit.Chem.Draw import rdMolDraw2D

    mols = _sterols()
    original = [m.ToBinary() for m in mols]
    drawn = []
    draw = rdMolDraw2D.MolDraw2DSVG.DrawMolecules

    def capture(self, prepared, **kwargs):
        drawn.extend(prepared)
        return draw(self, prepared, **kwargs)

    monkeypatch.setattr(rdMolDraw2D.MolDraw2DSVG, "DrawMolecules", capture)
    render_comparison_svg(mols, mcs_timeout=1)
    del drawn[2:]  # danach die Probe mit getauschten Plätzen, die nur Orte liefert (W25)
    assert [m.ToBinary() for m in mols] == original
    assert [Chem.MolToSmiles(Chem.RemoveHs(m)) for m in drawn] == [Chem.MolToSmiles(m) for m in mols]
    left, right = (m.GetConformer() for m in drawn)
    for i, j in [(18, 26), (12, 17), (13, 18), (5, 2), (4, 3), (6, 1)]:
        assert left.GetAtomPosition(i).Distance(right.GetAtomPosition(j)) < 1e-5


def test_order_change_preserves_linear_alkyne_geometry():
    from chempane.image_export import _comparison_plan

    pair, _ = _comparison_plan(_mols("CCCC", "CC#CC"))
    assert AllChem.GetAngleDeg(pair[1].GetConformer(), 0, 1, 2) > 179
