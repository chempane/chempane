"""Lokal gerechnete Deskriptoren im Ergebnis von generate_molecule.

Erwartungen von Hand an der Strukturformel gezählt.
"""

import pytest
from rdkit import Chem

from chempane.descriptors import local_descriptors


def _d(smiles):
    return local_descriptors(Chem.MolFromSmiles(smiles))


def test_aspirin_von_hand():
    d = _d("CC(=O)Oc1ccccc1C(=O)O")
    # ein Ring, aromatisch; ein sp³-C (Methyl) von neun C; keine Stereozentren
    assert d["rings"] == 1 and d["aromaticRings"] == 1
    assert d["fractionSp3"] == pytest.approx(1 / 9, abs=0.005)
    assert d["stereocenters"] == 0
    # Veber-Zählung: Einfachbindung außerhalb eines Rings zwischen zwei
    # nicht endständigen Schweratomen — Ar–O, O–C(=O) und Ar–COOH; die
    # Bindungen zum Methyl-C und zum OH zählen nicht (endständig).
    assert d["rotatableBonds"] == 3


def test_ibuprofen_ein_stereozentrum_offen():
    d = _d("CC(C)Cc1ccc(cc1)C(C)C(=O)O")
    assert d["stereocenters"] == 1
    assert d["rotatableBonds"] == 4
    assert d["fractionSp3"] == pytest.approx(6 / 13, abs=0.005)


def test_cholesterin_ringe_und_zentren():
    d = _d("C[C@H](CCCC(C)C)[C@H]1CC[C@@H]2[C@@]1(CC[C@H]3[C@H]2CC=C4[C@@]3(CC[C@@H](C4)O)C)C")
    assert d["rings"] == 4 and d["aromaticRings"] == 0
    assert d["stereocenters"] == 8
    assert d["fractionSp3"] == pytest.approx(25 / 27, abs=0.005)
    assert d["rotatableBonds"] == 5        # die fünf Kettenbindungen C17–C20 … C24–C25


def test_ethan_ohne_kohlenstoffbruch_bei_wasser():
    assert _d("O")["fractionSp3"] is None      # kein C: kein Anteil
    assert _d("CC")["rotatableBonds"] == 0


def test_im_ergebnis_von_generate_molecule(tmp_path, monkeypatch):
    from chempane import server

    for const in ("OUTPUT_DIR", "REACTION_DIR", "PLOT_DIR", "ANKI_DIR"):
        monkeypatch.setattr(server, const, tmp_path)
    monkeypatch.setattr(server, "_enrich_properties", lambda smiles: {})
    payload = server.generate_molecule("CC(=O)Oc1ccccc1C(=O)O")
    assert payload.descriptors["rings"] == 1
    from chempane.payloads import MoleculeCore

    assert "descriptors" not in MoleculeCore.model_fields
