"""Hybridisierung der Schweratome fürs Molekül-Panel.

Die Erwartungen sind von Hand festgelegt (Lehrbuchzuordnung), nicht aus dem
geprüften Code abgelesen. Koffein ist vollständig gepinnt.
"""

from rdkit import Chem

from chempane.hybridization import hybridization_groups


def _groups(smiles):
    return {g["name"]: g for g in hybridization_groups(Chem.MolFromSmiles(smiles))}


def _atoms(smiles, name):
    return _groups(smiles).get(name, {"atomIndices": []})["atomIndices"]


CAFFEINE = "CN1C=NC2=C1C(=O)N(C(=O)N2C)C"


def test_koffein_vollstaendig():
    g = _groups(CAFFEINE)
    # drei Methyl-C
    assert g["sp³"]["atomIndices"] == [0, 12, 13] and g["sp³"]["count"] == 3
    # fünf Ring-C, vier N, zwei Carbonyl-O
    assert g["sp²"]["atomIndices"] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
    assert "sp" not in g
    # N7 (methyliert, pyrrolartig) und die beiden Amid-N; das Imin-N (3) nicht
    assert g["lone pair in conjugation"]["atomIndices"] == [1, 8, 11]
    assert g["terminal atoms"]["atomIndices"] == [7, 10]
    assert "no simple label" not in g


def test_jedes_schweratom_steht_in_genau_einer_hauptgruppe():
    for smi in (CAFFEINE, "CC(=O)Oc1ccccc1C(=O)O", "C#CC=C=C", "FS(F)(F)(F)(F)F", "CC(=O)[O-].[Na+]"):
        mol = Chem.MolFromSmiles(smi)
        main = [g for g in hybridization_groups(mol) if g["kind"] == "label"]
        seen = sorted(i for g in main for i in g["atomIndices"])
        assert seen == list(range(mol.GetNumAtoms())), smi


def test_amid_anilin_pyrrol_ester_phenol_sind_sp2_mit_hinweis():
    assert _atoms("CC(=O)NC", "lone pair in conjugation") == [3]          # Amid-N
    assert _atoms("Nc1ccccc1", "lone pair in conjugation") == [0]         # Anilin-N
    assert _atoms("c1cc[nH]c1", "lone pair in conjugation") == [3]        # Pyrrol-N
    assert _atoms("c1ccoc1", "lone pair in conjugation") == [3]           # Furan-O
    assert _atoms("CC(=O)OC", "lone pair in conjugation") == [3]          # Ester-O
    assert _atoms("Oc1ccccc1", "lone pair in conjugation") == [0]         # Phenol-O
    for smi, idx in (("CC(=O)NC", 3), ("Nc1ccccc1", 0), ("CC(=O)OC", 3)):
        assert idx in _atoms(smi, "sp²")
    note = _groups("CC(=O)NC")["lone pair in conjugation"]["note"]
    assert "sp³" in note and "electron domains" in note


def test_pyridin_n_ist_gewoehnliches_sp2():
    g = _groups("c1ccncc1")
    assert 3 in g["sp²"]["atomIndices"]
    assert "lone pair in conjugation" not in g


def test_amin_alkohol_ether_bleiben_sp3_ohne_hinweis():
    for smi in ("CN(C)C", "CCO", "COC"):
        g = _groups(smi)
        assert set(g) == {"sp³"}, smi


def test_sp_zentren():
    assert _atoms("C=C=C", "sp") == [1]            # Allen-Mitte
    assert _atoms("CC#N", "sp") == [1, 2]          # Nitril C und N
    assert _atoms("O=C=O", "sp") == [1]
    assert _atoms("CC#N", "terminal atoms") == [2]


def test_endstaendige_atome_tragen_den_formalen_hinweis():
    assert _atoms("CCl", "terminal atoms") == [1]
    assert _atoms("CC=O", "terminal atoms") == [2]
    assert _atoms("CC(=O)[O-]", "terminal atoms") == [2, 3]
    assert "Formal label" in _groups("CCl")["terminal atoms"]["note"]


def test_hypervalent_ohne_spd_etikett():
    g = _groups("FS(F)(F)(F)(F)F")
    assert g["no simple label"]["atomIndices"] == [1]
    assert 1 not in g.get("sp³", {"atomIndices": []})["atomIndices"]
    assert all("d" not in name for name in g)       # kein sp³d² als Etikett
    assert "d orbitals" in g["no simple label"]["note"]
    assert _atoms("ClP(Cl)(Cl)(Cl)Cl", "no simple label") == [1]


def test_sulfon_und_phosphat_bleiben_vierbindig_sp3():
    assert 1 in _atoms("CS(=O)(=O)C", "sp³")
    assert 1 in _atoms("OP(=O)(O)O", "sp³")


def test_metall_und_einzelion_ohne_etikett():
    g = _groups("CC(=O)[O-].[Na+]")
    assert g["no simple label"]["atomIndices"] == [4]


def test_carbokation_ist_sp2_und_bor_auch():
    assert _atoms("C[C+](C)C", "sp²") == [1]
    assert _atoms("FB(F)F", "sp²") == [1]
    assert "lone pair in conjugation" not in _groups("FB(F)F")


def test_wasserstoff_kommt_nicht_vor():
    mol = Chem.AddHs(Chem.MolFromSmiles("CO"))
    idx = {i for g in hybridization_groups(mol) for i in g["atomIndices"]}
    assert idx == {0, 1}
