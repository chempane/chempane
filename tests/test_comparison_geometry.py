'''Geometrie und Stereochemie im tatsächlich an den Zeichner übergebenen Paar.'''

from itertools import combinations
from statistics import median

import pytest
from rdkit import Chem
from rdkit.Chem.Draw import rdMolDraw2D

from chempane.generator import generate_2d
from chempane.image_export import render_comparison_svg

PAIRS = [
    # PubChem CID 54675776 und 54671203. Die kürzer benannten Testfälle
    # weiter unten haben andere Stereozentren und bleiben eigene Eingaben.
    pytest.param(
        "C[C@@]1([C@H]2C[C@H]3[C@@H](C(=O)C(=C([C@]3(C(=O)C2=C(C4=C1C=CC=C4O)O)O)O)C(=O)N)N(C)C)O",
        "C[C@@H]1[C@H]2[C@@H]([C@H]3[C@@H](C(=O)C(=C([C@]3(C(=O)C2=C(C4=C1C=CC=C4O)O)O)O)C(=O)N)N(C)C)O",
        id="tetracycline-doxycycline-pubchem",
    ),
    pytest.param(
        "C1CCCC1",
        "C1CCCCC1",
        id="cyclopentan-cyclohexan",
    ),
    pytest.param(
        "c1ccc2[nH]ccc2c1",
        "c1ccc2ncccc2c1",
        id="indol-chinolin",
    ),
    pytest.param(
        "NCCc1c[nH]c2ccc(O)cc12",
        "NCCc1ccc(O)c(O)c1",
        id="serotonin-dopamin",
    ),
    pytest.param(
        "CN1CC[C@]23c4c5ccc(O)c4O[C@H]2[C@@H](O)C=C[C@H]3[C@H]1C5",
        "C[C@]12CCC(=O)C=C1CC[C@@H]1[C@@H]2[C@@H](O)C[C@@]2(C)[C@H]1CC[C@]2(O)C(=O)CO",
        id="morphine-cortisol",
    ),
    pytest.param(
        "COc1ccc2cc(ccc2c1)[C@H](C)C(=O)O",
        "COc1ccc2nccc([C@@H](O)[C@@H]3C[C@@H]4CCN3C[C@@H]4C=C)c2c1",
        id="nap-quin",
    ),
    pytest.param(
        "C[C@]12CC[C@@H]3c4ccc(O)cc4CC[C@H]3[C@@H]1CC[C@@H]2O",
        "C[C@]1(O)c2cccc(O)c2C(=O)C2=C(O)[C@]3(O)C(=O)C(C(N)=O)=C(O)[C@@H](N(C)C)[C@@H]3C[C@@H]12",
        id="estradiol-tetra",
    ),
    pytest.param(
        "C[C@]1(O)c2cccc(O)c2C(=O)C2=C(O)[C@]3(O)C(=O)C(C(N)=O)=C(O)[C@@H](N(C)C)[C@@H]3C[C@@H]12",
        "C[C@H]1c2cccc(O)c2C(=O)C2=C(O)[C@]3(O)C(=O)C(C(N)=O)=C(O)[C@@H](N(C)C)[C@@H]3[C@@H](O)[C@@H]12",
        id="tetra-doxy",
    ),
    pytest.param(
        "OC[C@@]1(O)OC[C@@H](O)[C@@H](O)[C@@H]1O",
        "OC[C@H]1O[C@H](O)[C@H](O)[C@@H](O)[C@@H]1O",
        id="fructose-glc",
    ),
    pytest.param(
        "C[C@]12CCC(=O)C=C1CC[C@@H]1[C@@H]2[C@@H](O)C[C@@]2(C)[C@H]1CC[C@]2(O)C(=O)CO",
        "C[C@H]1c2cccc(O)c2C(=O)C2=C(O)[C@]3(O)C(=O)C(C(N)=O)=C(O)[C@@H](N(C)C)[C@@H]3[C@@H](O)[C@@H]12",
        id="cortisol-doxy",
    ),
    pytest.param(
        "C[C@]12C=CC(=O)C=C1CC[C@@H]1[C@@H]2[C@@H](O)C[C@@]2(C)[C@H]1CC[C@]2(O)C(=O)CO",
        "C[C@]1(O)c2cccc(O)c2C(=O)C2=C(O)[C@]3(O)C(=O)C(C(N)=O)=C(O)[C@@H](N(C)C)[C@@H]3C[C@@H]12",
        id="pred-tetra",
    ),
    pytest.param(
        "CC(C)CCC[C@@H](C)[C@H]1CC[C@H]2[C@@H]3CC=C4C[C@@H](O)CC[C@]4(C)[C@H]3CC[C@]12C",
        "C[C@H](/C=C/[C@H](C)C(C)C)[C@H]1CC[C@@H]2[C@@]1(CC[C@H]3C2=CC=C4[C@@]3(CC[C@@H](C4)O)C)C",
        id="cholesterol-ergosterol",
    ),
    pytest.param(
        "CC1([C@@H](N2[C@H](S1)[C@@H](C2=O)NC(=O)CC3=CC=CC=C3)C(=O)O)C",
        "CC1([C@@H](N2[C@H](S1)[C@@H](C2=O)NC(=O)[C@@H](C3=CC=C(C=C3)O)N)C(=O)O)C",
        id="penicillin G-amoxicillin",
    ),
    pytest.param(
        "C[C@]12CC[C@H]3[C@H]([C@@H]1CC[C@@H]2O)CCC4=CC(=O)CC[C@]34C",
        "C[C@]12CC[C@H]3[C@H]([C@@H]1CC[C@@H]2O)CCC4=C3C=CC(=C4)O",
        id="testosterone-estradiol",
    ),
    pytest.param(
        "C1=CC(O)=C2C=3[C@@]45[C@@H](O2)[C@@H](O)C=C[C@H]4[C@@H](CC13)N(C)CC5",
        "C1=CC(OC)=C2C=3[C@@]45[C@@H](O2)[C@@H](O)C=C[C@H]4[C@@H](CC13)N(C)CC5",
        id="morphine-codeine",
    ),
    pytest.param(
        "CNC[C@@H](C1=CC(=C(C=C1)O)O)O",
        "C1=CC(=C(C=C1[C@H](CN)O)O)O",
        id="epinephrine-norepinephrine",
    ),
]


def _bounds(mol):
    conf = mol.GetConformer()
    points = [conf.GetAtomPosition(i) for i in range(mol.GetNumAtoms())]
    lengths = [points[b.GetBeginAtomIdx()].Distance(points[b.GetEndAtomIdx()]) for b in mol.GetBonds()]
    scale = median(lengths)
    return min(lengths) / scale, max(lengths) / scale, min(a.Distance(b) for a, b in combinations(points, 2)) / scale


def _read_drawing(prepared):
    # Keile aus dem Zeichner übernehmen, nie die ursprünglichen Chiralitätstags.
    drawing = Chem.Mol(prepared)
    for atom in drawing.GetAtoms():
        atom.SetChiralTag(Chem.ChiralType.CHI_UNSPECIFIED)
    Chem.AssignChiralTypesFromBondDirs(drawing, replaceExistingTags=True)
    return Chem.MolToSmiles(Chem.MolFromMolBlock(Chem.MolToMolBlock(drawing)))


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("left,right", PAIRS)
def test_comparison_drawing(monkeypatch, left, right, reverse):
    originals = [generate_2d(Chem.MolFromSmiles(s)) for s in (left, right)]
    if reverse:
        originals.reverse()
    drawn = []
    draw = rdMolDraw2D.MolDraw2DSVG.DrawMolecules

    def capture(self, prepared, **kwargs):
        drawn.append(prepared)
        return draw(self, prepared, **kwargs)

    monkeypatch.setattr(rdMolDraw2D.MolDraw2DSVG, "DrawMolecules", capture)
    render_comparison_svg(originals, mcs_timeout=1)
    pictures = drawn[0]  # was danach kommt, misst nur Orte für die benannten Unterschiede (W25)
    assert len(pictures) == 2
    for original, prepared in zip(originals, pictures):
        assert _read_drawing(prepared) == Chem.MolToSmiles(original)
        low, high, gap = _bounds(Chem.RemoveHs(prepared))
        assert low >= 0.75
        assert high <= 1.25
        assert gap >= 0.2


def test_comparison_explains_highlight_limit():
    from chempane.server import _comparison_figure

    payload, *_ = _comparison_figure(["C[C@H](F)Cl", "C[C@@H](F)Cl"], None, "")
    assert "stereochemistry not highlighted" in payload.subtitle


@pytest.mark.parametrize("n", [4, 5])
def test_verzweigte_gerueste_haben_eine_harte_frist(n):
    import subprocess
    import sys

    # Auch ein blockierter nativer Aufruf darf den Testlauf nicht festhalten.
    code = """
import sys
import time
from rdkit import Chem
from chempane import image_export as ie

prefix = "CC(C)(C)" + "C(C(C)(C)C)(C(C)(C)C)" * int(sys.argv[1])
mols = [Chem.MolFromSmiles(prefix + tail) for tail in ("C=CC(C)(C)C", "CC(C)C(C)C")]
for search in (lambda: ie._complete_scaffold(mols), lambda: ie._comparison_matches(mols, 1)):
    start = time.monotonic()
    try:
        search()
    except ValueError as exc:
        assert "timed out" in str(exc)
    assert time.monotonic() - start < 1.25
"""
    subprocess.run([sys.executable, "-c", code, str(n)], check=True, timeout=5)


def test_native_suche_wird_beendet_und_naechster_vergleich_gelingt(monkeypatch):
    import subprocess
    import sys

    from chempane import image_export as ie

    mols = [Chem.MolFromSmiles(s) for s in ("C1CC2CCC1C2", "C1CCCC2CCC12")]
    with subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(20)"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    ) as blocked:
        try:
            monkeypatch.setattr(ie, "_SEARCH_PROCESS", blocked)
            with pytest.raises(ValueError, match="timed out"):
                ie._comparison_matches(mols, 0.1)
            assert blocked.poll() is not None
        finally:
            blocked.kill()
    monkeypatch.undo()
    assert all(ie._comparison_matches(mols, 1))


def test_renumbering_never_creates_a_difference():
    import random
    from pathlib import Path

    from chempane.image_export import _mcs_diff_highlights

    rng = random.Random(1)
    rows = (Path(__file__).parent / "__fixtures__" / "comparison.tsv").read_text().splitlines()
    for row in rows:
        name, smiles = row.split("\t")
        mol = Chem.MolFromSmiles(smiles)
        for _ in range(12):
            order = list(range(mol.GetNumAtoms()))
            rng.shuffle(order)
            other = Chem.RenumberAtoms(mol, order)
            assert _mcs_diff_highlights([mol, other], mcs_timeout=1) == ([[], []], [[], []]), name


def test_hedta_edta_extra_oxygen_and_one_bond_only():
    import random

    from chempane.image_export import _mcs_diff_highlights

    rng = random.Random(3)
    a = Chem.MolFromSmiles("OCCN(CCN(CC(=O)O)CC(=O)O)CC(=O)O")
    b = Chem.MolFromSmiles("OC(=O)CN(CCN(CC(=O)O)CC(=O)O)CC(=O)O")
    for _ in range(40):
        order = list(range(b.GetNumAtoms()))
        rng.shuffle(order)
        other = Chem.MolFromSmiles(Chem.MolToSmiles(Chem.RenumberAtoms(b, order), canonical=False))
        for step in (1, -1):
            atoms, bonds = _mcs_diff_highlights([a, other][::step], mcs_timeout=1)
            assert list(map(len, atoms)) == [0, 1][::step]
            assert list(map(len, bonds)) == [0, 1][::step]


def test_local_timeout_keeps_a_picture_with_a_warning(monkeypatch):
    from chempane import image_export as ie
    from chempane import server

    def stop(*args):
        raise ValueError(ie._TIMEOUT)

    monkeypatch.setattr(ie, "_MCS_LAST", [])
    monkeypatch.setattr(ie, "_bounded_search", stop)
    payload, *_ = server._comparison_figure(["C1CC2CCC1C2", "C1CCCC2CCC12"], None, "")
    assert "<svg" in payload.svg and "incomplete" in payload.subtitle
    with pytest.raises(ValueError, match="timed out"):
        server._comparison_figure(["C1CC2CCC1C2", "C1CCCC2CCC12"], None, "", mcs_timeout=1)


@pytest.mark.parametrize("pair", [["CC(=O)O", "CC(=O)[O-]"], ["[13CH3]CO", "CCO"]])
def test_charge_and_isotope_change_marked_on_both_sides(pair):
    from chempane.image_export import _mcs_diff_highlights

    atoms, _ = _mcs_diff_highlights([Chem.MolFromSmiles(s) for s in pair])
    assert list(map(len, atoms)) == [1, 1]


def test_symmetric_end_groups_do_not_mask_a_real_order_change():
    from chempane.image_export import _mcs_diff_highlights

    mols = [Chem.MolFromSmiles(s) for s in (
        "OC(=O)CN(CCN(CC(=O)O)CC(=O)O)CC(=O)O",
        "C(C(=O)O)N(C=CN(CC(=O)O)CC(O)=O)CC(O)=O",
    )]
    for step in (1, -1):
        atoms, bonds = _mcs_diff_highlights(mols[::step], mcs_timeout=1)
        assert not any(atoms)
        assert list(map(len, bonds)) == [1, 1]


def test_search_outlives_thread():
    import threading
    import time

    from rdkit import Chem

    from chempane import image_export as ie
    mols = [Chem.MolFromSmiles(s) for s in ("C1CC2CCC1C2", "C1CCCC2CCC12")]
    with ie._SEARCH_LOCK:
        if ie._SEARCH_PROCESS:
            ie._SEARCH_PROCESS.kill()
            ie._SEARCH_PROCESS.wait()
    thread = threading.Thread(target=ie._bounded_search, args=(mols, 1))
    thread.start()
    thread.join()
    time.sleep(0.1)
    proc = ie._SEARCH_PROCESS
    assert proc.poll() is None
    assert all(ie._bounded_search(mols, 1))
    assert ie._SEARCH_PROCESS is proc


def test_search_restarts_on_early_eof(monkeypatch):
    import subprocess
    import sys

    from chempane import image_export as ie

    dying = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    monkeypatch.setattr(ie, "_SEARCH_PROCESS", dying)
    try:
        assert all(ie._bounded_search([Chem.MolFromSmiles(s) for s in ("CCO", "CCN")], 5))
        assert ie.SEARCH_CPU.get() < 5
    finally:
        if ie._SEARCH_PROCESS:
            ie._SEARCH_PROCESS.kill()
            ie._SEARCH_PROCESS.wait()


@pytest.mark.parametrize("a,b,excluded", [
    ("OC(=O)CCC(=O)[O-]", "[O-]C(=O)CCCCCC(=O)O", ({0, 7}, {0, 10})),
    ("[13CH3]N(C)C=O", "CN([13CH3])C(=O)CCCC", ({0, 2}, {0, 2})),
    ("Nc1ncnc2c1ncn2C1OC(COP(=O)([O-])O)C(O)C1O",
     "Nc1nc2c(ncn2C2OC(COP(O)(=O)[O-])C(O)C2O)c(=O)[nH]1", ({17, 18}, {14, 16})),
])
def test_matched_atoms_prefer_same_charge_and_isotope(a, b, excluded):
    from chempane import image_export as ie

    mols = [Chem.MolFromSmiles(x) for x in (a, b)]
    hits = ie._search(mols, 1)
    for indices in zip(*hits):
        if any(i in group for i, group in zip(indices, excluded)):
            atoms = [m.GetAtomWithIdx(i) for m, i in zip(mols, indices)]
            assert len({(atom.GetFormalCharge(), atom.GetIsotope()) for atom in atoms}) == 1


def test_twice_dead_is_not_a_timeout_or_full_cpu_charge(monkeypatch):
    from chempane import image_export as ie

    attempts = []
    monkeypatch.setattr(ie, "_SEARCH_PROCESS", None)
    monkeypatch.setattr(ie, "_start_search", lambda: attempts.append(1))
    with pytest.raises(ValueError, match="stopped unexpectedly"):
        ie._bounded_search([Chem.MolFromSmiles("CC")], 1)
    assert len(attempts) == 2 and ie.SEARCH_CPU.get() == 0
