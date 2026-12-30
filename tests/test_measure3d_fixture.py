"""Vergleichswerte für die Abstände und Winkel im 3D-Panel (W24): RDKit auf denselben Koordinaten.

Das Panel rechnet in JavaScript (ui/src/utils/measure3d.js); seine Tests lesen dieselbe Datei. Hier wird
geprüft, dass die Werte darin wirklich die von RDKit sind. Neu schreiben: UPDATE_KONFORMERE=1.
"""

import json
import os
from pathlib import Path

import pytest
from rdkit import Chem
from rdkit.Chem import rdMolTransforms as geometry
from rdkit.Geometry import Point3D

from chempane.structure3d import atoms_and_bonds, embed_3d

FIXTURE = Path(__file__).resolve().parents[1] / "chempane" / "ui" / "src" / "utils" / "__fixtures__" / "konformere.json"
# Name, SMILES, gewählte Atome in der Reihenfolge des Antippens
CASES = [
    ("water", "O", [[0, 1], [1, 2], [1, 0, 2], [0, 1, 2]]),
    ("ethene", "C=C", [[0, 1], [0, 2], [2, 5], [2, 0, 1], [2, 0, 3], [2, 0, 1, 4], [2, 0, 1, 5]]),
    ("cyclohexane", "C1CCCCC1", [[0, 1], [0, 3], [0, 1, 2], [0, 1, 2, 3], [1, 2, 3, 4], [2, 3, 4, 5], [6, 0, 1, 8]]),
    ("biphenyl", "c1ccccc1-c1ccccc1", [[5, 6], [0, 9], [4, 5, 6], [4, 5, 6, 7], [0, 5, 6, 7], [0, 1, 2, 3]]),
    ("L-alanine", "C[C@H](N)C(=O)O", [[0, 1], [2, 1, 3], [0, 1, 3, 4], [2, 1, 3, 5]]),
]


def rdkit_value(atoms, ids):
    mol = Chem.RWMol()
    conf = Chem.Conformer(len(atoms))
    for i, a in enumerate(atoms):
        mol.AddAtom(Chem.Atom(a["symbol"]))
        conf.SetAtomPosition(i, Point3D(a["x"], a["y"], a["z"]))
    fn = {2: geometry.GetBondLength, 3: geometry.GetAngleDeg, 4: geometry.GetDihedralDeg}[len(ids)]
    # Die Funktionen verlangen eine Bindung zwischen Nachbarn der Liste; für die Zahl ist sie ohne Belang
    for a, b in zip(ids, ids[1:]):
        mol.AddBond(a, b, Chem.BondType.SINGLE)
    mol.AddConformer(conf)
    return fn(mol.GetConformer(), *ids)


def build():
    out = []
    for name, smiles, picks in CASES:
        atoms, _ = atoms_and_bonds(embed_3d(Chem.MolFromSmiles(smiles)))
        atoms = [{k: a[k] for k in ("symbol", "x", "y", "z")} for a in atoms]
        out.append({"name": name, "atoms": atoms,
                    "values": [{"ids": ids, "value": round(rdkit_value(atoms, ids), 6)} for ids in picks]})
    return out


if os.environ.get("UPDATE_KONFORMERE"):
    FIXTURE.write_text(json.dumps(build(), separators=(",", ":")) + "\n")


@pytest.mark.parametrize("case", json.loads(FIXTURE.read_text()) if FIXTURE.exists() else [], ids=lambda c: c["name"])
def test_fixture_values_come_from_rdkit(case):
    for entry in case["values"]:
        assert entry["value"] == pytest.approx(rdkit_value(case["atoms"], entry["ids"]), abs=1e-5)


def test_fixture_holds_every_case():
    assert [c["name"] for c in json.loads(FIXTURE.read_text())] == [name for name, *_ in CASES]
