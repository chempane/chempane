"""Hybridisierung der Schweratome als Gruppen fürs Molekül-Panel.

Grundlage ist RDKits Zuordnung (SP, SP2, SP3), die Konjugation
berücksichtigt: ein Amid-, Anilin- oder Pyrrol-Stickstoff und der
Sauerstoff eines Esters oder Phenols gelten als sp², weil ihr freies
Elektronenpaar in das benachbarte π-System delokalisiert ist und das Atom
(nahezu) planar vorliegt. Die einfache Zählregel der Elektronendomänen
(3 σ-Bindungen + 1 freies Paar → sp³) kommt dort zum anderen Ergebnis;
beide Antworten begegnen in Lehrveranstaltungen. Deshalb bekommen diese
Atome eine eigene Hinweisgruppe statt einer stillen Festlegung.

Konventionen:

* Begriff nach IUPAC Gold Book H02874 („hybridization“; PAC 1994, 66, 1077):
  tetraedrische (sp³), trigonale (sp²) und digonale (sp) Atome.
* Endständige Atome (ein Bindungspartner: Halogen, Carbonyl-O, Nitril-N)
  tragen ihr Etikett nur formal — ohne Bindungswinkel legt keine Geometrie
  die Hybridisierung fest.
* Zentren mit fünf oder sechs Bindungspartnern (PCl₅, SF₆) bekommen kein
  sp³d/sp³d²-Etikett: d-Orbitale tragen kaum zur Bindung bei (Reed,
  Schleyer, J. Am. Chem. Soc. 1990, 112, 1434, doi:10.1021/ja00160a022).
* Metalle und einzelne Ionen bleiben ohne Etikett; H hat keines.

Gruppen statt Atomnummern: das Panel markiert die Atome, das Modell liest
die Indizes der Atomliste desselben Ergebnisses.
"""

from __future__ import annotations

from rdkit import Chem
from rdkit.Chem.rdchem import HybridizationType as Hyb

# Elemente, für die sp/sp²/sp³ eine sinnvolle Aussage ist.
_LABELLED = {"B", "C", "N", "O", "F", "Si", "P", "S", "Cl", "Ge", "As", "Se", "Br", "I"}
_LONE_PAIR_DONORS = {"N", "O", "S", "P", "Se"}
_NAMES = {Hyb.SP3: "sp³", Hyb.SP2: "sp²", Hyb.SP: "sp"}

_NONE = "no simple label"
_CONJ = "lone pair in conjugation"
_TERMINAL = "terminal atoms"

# Reihenfolge = Reihenfolge der Chips.
_ORDER = ["sp³", "sp²", "sp", _NONE, _CONJ, _TERMINAL]
_COLORS = {
    "sp³": "#4C78A8", "sp²": "#F58518", "sp": "#54A24B",
    _NONE: "#8C8C8C", _CONJ: "#B279A2", _TERMINAL: "#9D755D",
}
_NOTES = {
    "sp³": "Tetrahedral centres: four electron domains.",
    "sp²": "Trigonal planar centres: three electron domains, one p orbital in a π system.",
    "sp": "Linear centres: two electron domains, two p orbitals in π bonds.",
    _NONE: (
        "No sp/sp²/sp³ label: metals and single ions, and centres with five or "
        "six bonding partners. sp³d and sp³d² labels are outdated, because "
        "d orbitals contribute little to the bonding."
    ),
    _CONJ: (
        "Counted as sp² because the lone pair is delocalised into the "
        "neighbouring π system and the atom is (nearly) planar. Counting "
        "electron domains alone (σ bonds plus lone pairs) gives sp³; a course "
        "that teaches the counting rule may expect that answer."
    ),
    _TERMINAL: (
        "Formal label only: an atom with a single bonding partner has no bond "
        "angle that would fix its hybridization."
    ),
}


def _partners(atom: Chem.Atom) -> int:
    return atom.GetDegree() + atom.GetTotalNumHs()


def _label(atom: Chem.Atom) -> str:
    if atom.GetSymbol() not in _LABELLED or _partners(atom) > 4:
        return _NONE
    if atom.GetDegree() == 0 and atom.GetTotalNumHs() == 0:
        return _NONE  # einzelnes Ion
    return _NAMES.get(atom.GetHybridization(), _NONE)


def _lone_pair_in_conjugation(atom: Chem.Atom) -> bool:
    """sp² nur durch Delokalisierung: Donoratom ohne eigene Mehrfachbindung."""
    if atom.GetSymbol() not in _LONE_PAIR_DONORS or atom.GetFormalCharge() != 0:
        return False
    if atom.GetHybridization() != Hyb.SP2 or _partners(atom) < 2:
        return False
    if atom.GetIsAromatic():
        # Pyrrol-N (drei Partner) bzw. Furan-O/Thiophen-S (zwei): das Paar
        # zählt zum Sextett. Pyridin-N (zwei Partner) trägt die Doppelbindung.
        return _partners(atom) == (3 if atom.GetSymbol() in {"N", "P"} else 2)
    return all(b.GetBondTypeAsDouble() == 1.0 for b in atom.GetBonds())


def hybridization_groups(mol: Chem.Mol) -> list[dict]:
    """Gruppen {name, kind, atomIndices, count, color, note} der Schweratome.

    `kind="label"`: jedes Schweratom steht in genau einer dieser Gruppen.
    `kind="caveat"`: Hinweisgruppen über Atome, die schon ein Etikett tragen.
    """
    members: dict[str, list[int]] = {name: [] for name in _ORDER}
    for atom in mol.GetAtoms():
        if atom.GetAtomicNum() <= 1:
            continue
        idx = atom.GetIdx()
        label = _label(atom)
        members[label].append(idx)
        if label == _NONE:
            continue
        if _partners(atom) == 1:
            members[_TERMINAL].append(idx)
        elif _lone_pair_in_conjugation(atom):
            members[_CONJ].append(idx)
    return [
        {
            "name": name,
            "kind": "caveat" if name in (_CONJ, _TERMINAL) else "label",
            "atomIndices": members[name],
            "count": len(members[name]),
            "color": _COLORS[name],
            "note": _NOTES[name],
        }
        for name in _ORDER
        if members[name]
    ]
