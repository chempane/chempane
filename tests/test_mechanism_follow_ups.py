"""Folgeknöpfe „… mechanism“ im Molekül-Panel: nur Lieferbares.

Regel (CLAUDE.md, ContinueRow): ein Knopf schreibt einen Satz an Claude, und
der Wunsch darin muss sich erfüllen lassen. Dieser Test baut für echte Stoffe
das Panel-Payload mit generate_molecule, lässt die Knöpfe von
`ui/src/utils/followUps.js` berechnen (wie MoleculeView sie aufruft) und gibt
jeden angebotenen Mechanismus mit dem Partner aus dem Satz an
`mechanism_substrate.build_steps` — denselben Weg, den generate_mechanism geht.
Ein Knopf, den der Server ablehnt, ist rot.

Handgebaute Atomlisten in followUps.test.mjs haben die Fälle hier nicht
gesehen (Dichlormethan, Bernsteinsäure, Lacton, Umlagerung, Gemische).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from rdkit import RDLogger

ROOT = Path(__file__).resolve().parent.parent
FOLLOW_UPS = ROOT / "chempane" / "ui" / "src" / "utils" / "followUps.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")

# Stoffe, deren Knöpfe geprüft werden: Lehrbuchfälle und die Ränder jeder Familie.
CORPUS = [
    # Carbonsäuren und Alkohole (Fischer)
    "CC(=O)O", "OC(=O)CCC(=O)O", "OC(=O)C(=O)O", "OC(=O)CC(O)(CC(=O)O)C(=O)O",
    "CC(O)C(=O)O", "OC(=O)c1ccccc1", "CCO", "CC(C)O", "CC(C)(C)O", "OCc1ccccc1",
    "OCCO", "OCC(O)CO", "C1CCC(O)CC1",
    # Alkylhalogenide (SN2, SN1, E2)
    "CCCCBr", "CC(Br)CC", "CC(C)Br", "CC(C)(C)Cl", "BrCc1ccccc1", "CC(Cl)c1ccccc1",
    "ClC1CCCCC1", "CCl", "ClCCl", "ClC(Cl)Cl", "BrCCBr", "BrCCCl", "ClC(Cl)C",
    "FC(F)(F)Br", "CC(F)(F)Br", "CC(Cl)(O)C", "CC(C)(Cl)C=C", "CCC(Br)CCC",
    "CCCC(C)(Cl)CC", "C[C@H](Br)[C@H](C)CC", "C[C@@H]1CC[C@H](C(C)C)[C@@H](Cl)C1",
    # Ester (basische Hydrolyse)
    "CC(=O)OCC", "O=C1CCCO1", "COC(=O)c1ccccc1", "CC(=O)Oc1ccccc1", "CC(=O)OC=C",
    "CCOC(=O)CC(=O)OCC",
    # Alkene (HX-Addition)
    "CC=C", "CC(C)=C", "C1=CCCCC1", "CC=CC", "CC=CCC", "CC(C)C=C", "CC(C)(C)C=C",
    "C=CCC#C", "C=Cc1ccccc1", "C=C",
]

# Diese Knöpfe müssen bleiben: Lehrbuchfälle, die der Server zeichnet.
MUST_OFFER = {
    "CCCCBr": {"sn2", "e2"},
    "CC(Br)CC": {"sn2", "e2"},
    "CC(C)Br": {"sn2", "e2"},
    "CC(C)(C)Cl": {"sn1", "e2"},
    "C1=CCCCC1": {"addition_hx"},
    "CC(C)=C": {"addition_hx"},
    "CC(=O)OCC": {"ester_hydrolysis_base"},
    "CC(=O)O": {"fischer_ester:acid"},
    "CCO": {"fischer_ester:alcohol"},
}

# Partner, wie der Satz des Knopfs ihn nennt (Wort im Satz → SMILES).
PARTNERS = [
    ("with methanol", "CO"),
    ("for acetic acid with", "CC(=O)O"),
    ("with hydroxide", "[OH-]"),
    ("in water", "O"),
    ("with ethoxide", "CC[O-]"),
    ("addition of HBr", "Br"),
]

_NODE = """
import { readFileSync } from "node:fs";
const { moleculeFollowUps } = await import(process.argv[1]);
const payloads = JSON.parse(readFileSync(0, "utf8"));
const out = payloads.map((d) => moleculeFollowUps({
  name: "", smiles: d.smiles, groups: d.functionalGroups,
  mechanisms: d.followUpMechanisms, pinned: null,
}).filter((a) => a.id === "mechanism" || a.id === "elimination"));
process.stdout.write(JSON.stringify(out));
"""

_FAMILY = {
    "SN2 mechanism": "sn2",
    "SN1 mechanism": "sn1",
    "E2 mechanism": "e2",
    "Saponification mechanism": "ester_hydrolysis_base",
    "HBr addition mechanism": "addition_hx",
}


def _family(action: dict) -> str:
    if action["label"] == "Fischer esterification mechanism":
        return "fischer_ester:acid" if "with methanol" in action["text"] else "fischer_ester:alcohol"
    return _FAMILY[action["label"]]


def _partner(text: str) -> str:
    hits = [smi for words, smi in PARTNERS if words in text]
    assert len(hits) == 1, f"Partner im Satz nicht eindeutig: {text}"
    return hits[0]


@pytest.fixture(scope="module")
def offers(tmp_path_factory):
    import chempane.server as server

    out_dir = tmp_path_factory.mktemp("mech-follow-ups")
    mp = pytest.MonkeyPatch()
    for const in ("OUTPUT_DIR", "REACTION_DIR", "PLOT_DIR", "ANKI_DIR"):
        mp.setattr(server, const, out_dir)
    mp.setattr(server, "_enrich_properties", lambda smiles: {})
    try:
        payloads = []
        for smi in CORPUS:
            data = server.generate_molecule(smi, formats=["svg"]).model_dump()
            data["smiles"] = smi
            payloads.append(data)
    finally:
        mp.undo()
    run = subprocess.run(
        ["node", "--input-type=module", "-e", _NODE, FOLLOW_UPS.as_uri()],
        input=json.dumps(payloads), capture_output=True, text=True, timeout=60, check=False,
    )
    assert run.returncode == 0, run.stderr
    return dict(zip(CORPUS, json.loads(run.stdout)))


def test_jeder_angebotene_mechanismus_wird_gezeichnet(offers):
    from chempane.mechanism_substrate import UnsupportedSubstrates, build_steps

    RDLogger.DisableLog("rdApp.*")
    rejected = []
    for smi, actions in offers.items():
        for action in actions:
            family = _family(action)
            partner = _partner(action["text"])
            reaction_type = family.split(":")[0]
            subs = [partner, smi] if family == "fischer_ester:alcohol" else [smi, partner]
            try:
                build_steps(reaction_type, subs)
            except UnsupportedSubstrates as exc:
                rejected.append(f"{smi} → {family}: {exc}")
    assert not rejected, "Knopf angeboten, Server lehnt ab:\n" + "\n".join(rejected)


@pytest.mark.parametrize("smi", sorted(MUST_OFFER))
def test_lehrbuchfaelle_behalten_ihren_knopf(offers, smi):
    assert MUST_OFFER[smi] <= {_family(a) for a in offers[smi]}


def test_ohne_lieferbaren_mechanismus_fehlt_der_schluessel(tmp_path, monkeypatch):
    import chempane.server as server

    for const in ("OUTPUT_DIR", "REACTION_DIR", "PLOT_DIR", "ANKI_DIR"):
        monkeypatch.setattr(server, const, tmp_path)
    monkeypatch.setattr(server, "_enrich_properties", lambda smiles: {})
    # Benzol: keine Familie passt — das Ergebnis bleibt feldgleich zu vorher.
    assert "followUpMechanisms" not in server.generate_molecule("c1ccccc1", formats=["svg"]).model_dump()
    assert server.generate_molecule("CCCCBr", formats=["svg"]).model_dump()["followUpMechanisms"] == ["sn2", "e2"]


def test_stapel_traegt_dieselbe_liste(tmp_path, monkeypatch):
    import chempane.server as server

    for const in ("OUTPUT_DIR", "REACTION_DIR", "PLOT_DIR", "ANKI_DIR"):
        monkeypatch.setattr(server, const, tmp_path)
    monkeypatch.setattr(server, "_enrich_properties", lambda smiles: {})
    batch = server.batch_generate(["CCCCBr", "ClCCl"], formats=["svg"]).model_dump()
    assert [m.get("followUpMechanisms", []) for m in batch["molecules"]] == [["sn2", "e2"], []]
