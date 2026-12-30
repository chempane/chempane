"""Unterschiede im Strukturvergleich als benannte Punkte (W25), im Format von `plot_points`.

Ausgangspunkt sind die Zuordnung und die Markierungen, die `image_export` ohnehin zeichnet. Hier werden sie zu
Unterschieden zusammengefasst: Was am selben gemeinsamen Atom hängt, ist einer, auch wenn es in beiden
Zeichnungen markiert ist („OH → OCOCH₃“). Zusätzlich zu `plot_points`:

    "plot": "comparison", "between": ["salicylic acid", "aspirin"], "scale": 2,
    "points": [{…, "at": [x, y], "also": [x, y]}]

- `at` liegt immer auf einer gezeichneten Markierung. `also` ist dieselbe Stelle in der anderen Zeichnung: auf
  deren Markierung oder, wo dort nur ein H sitzt, auf dem Atom, das sich entspricht. Fehlt bei einem freien Teilchen.
- `scale`: Ringe und Schrift im Panel; diese Zeichnung ist größer angelegt als die Diagramme.

Einen Namen gibt es nur, wo er aus der Struktur folgt: ein Austausch an genau einem Atom mit bekannten
Gruppen und aufgehender Wasserstoffzahl, genau eine geänderte Bindung, genau ein Atom mit anderer Ladung oder
anderem Isotop. Alles andere heißt „difference n“, mit der Zahl der markierten Atome oder Bindungen.
"""
from __future__ import annotations

import math
from collections import Counter

from rdkit import Chem

_SUB = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_SUP = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_LINE = {Chem.BondType.SINGLE: "–", Chem.BondType.DOUBLE: "=", Chem.BondType.TRIPLE: "≡"}
_HETERO = {"O", "N", "S"}
_ELEMENT = {"C": "carbon", "N": "nitrogen", "O": "oxygen", "S": "sulfur", "P": "phosphorus", "Si": "silicon", "B": "boron"}

# Rest als SMILES, * = Atom, an dem er hängt
_GROUPS = {
    "*F": "F", "*Cl": "Cl", "*Br": "Br", "*I": "I",
    "*O": "OH", "*[O-]": "O⁻", "*OC": "OCH₃", "*OCC": "OCH₂CH₃", "*Oc1ccccc1": "OC₆H₅", "*=O": "=O",
    "*S": "SH", "*SC": "SCH₃", "*=S": "=S",
    "*N": "NH₂", "*NC": "NHCH₃", "*N(C)C": "N(CH₃)₂", "*[NH3+]": "NH₃⁺", "*=N": "=NH", "*NN": "NHNH₂",
    "*C": "CH₃", "*CC": "CH₂CH₃", "*CCC": "CH₂CH₂CH₃", "*C(C)C": "CH(CH₃)₂", "*CC(C)C": "CH₂CH(CH₃)₂",
    "*C(C)CC": "CH(CH₃)CH₂CH₃", "*C(C)(C)C": "C(CH₃)₃", "*=C": "=CH₂", "*C=C": "CH=CH₂", "*C#C": "C≡CH",
    "*CF": "CH₂F", "*C(F)F": "CHF₂", "*C(F)(F)F": "CF₃", "*CCl": "CH₂Cl", "*C(Cl)(Cl)Cl": "CCl₃",
    "*CO": "CH₂OH", "*CCO": "CH₂CH₂OH", "*COC": "CH₂OCH₃", "*CN": "CH₂NH₂", "*CS": "CH₂SH",
    "*C=O": "CHO", "*C(C)=O": "COCH₃", "*C(=O)CC": "COCH₂CH₃", "*C(=O)c1ccccc1": "COC₆H₅",
    "*C(=O)O": "COOH", "*C(=O)[O-]": "COO⁻", "*C(=O)OC": "COOCH₃", "*C(=O)OCC": "COOCH₂CH₃", "*C(N)=O": "CONH₂",
    "*CC(=O)O": "CH₂COOH", "*C#N": "CN", "*[N+](=O)[O-]": "NO₂", "*N=[N+]=[N-]": "N₃",
    "*OC(C)=O": "OCOCH₃", "*NC(C)=O": "NHCOCH₃",
    "*S(=O)(=O)O": "SO₃H", "*S(N)(=O)=O": "SO₂NH₂", "*S(C)(=O)=O": "SO₂CH₃", "*P(=O)(O)O": "PO(OH)₂",
    "*OP(=O)(O)O": "OPO(OH)₂", "*OS(=O)(=O)O": "OSO₃H",
    "*c1ccccc1": "C₆H₅", "*Cc1ccccc1": "CH₂C₆H₅",
}
_NAMES = {Chem.CanonSmiles(smiles): name for smiles, name in _GROUPS.items()}


def _hs(n: int) -> str:
    return f"H{str(n).translate(_SUB) if n > 1 else ''}" if n else ""


def _charge(atom: Chem.Atom) -> str:
    q = atom.GetFormalCharge()
    return f"{str(abs(q)).translate(_SUP) if abs(q) > 1 else ''}{'⁺' if q > 0 else '⁻'}" if q else ""


def _atom(atom: Chem.Atom) -> str:
    """„OH“, „NH₃⁺“, „¹³CH₃“."""
    mass = str(atom.GetIsotope()).translate(_SUP) if atom.GetIsotope() else ""
    return f"{mass}{atom.GetSymbol()}{_hs(atom.GetTotalNumHs())}{_charge(atom)}"


def _group_name(mol: Chem.Mol, anchor: int, atoms: set[int]) -> str:
    """Name des Rests `atoms` am Atom `anchor`; leer, wenn er nicht in der Tabelle steht."""
    rest = Chem.RWMol(mol)
    dummy = rest.GetAtomWithIdx(anchor)
    if any(rest.GetAtomWithIdx(i).GetIsotope() or rest.GetAtomWithIdx(i).GetNumRadicalElectrons() for i in atoms):
        return ""
    for bond in list(dummy.GetBonds()):
        if bond.GetOtherAtomIdx(anchor) not in atoms:
            rest.RemoveBond(anchor, bond.GetOtherAtomIdx(anchor))
    blank = Chem.Atom(0)
    rest.ReplaceAtom(anchor, blank)
    for i in sorted(set(range(mol.GetNumAtoms())) - atoms - {anchor}, reverse=True):
        rest.RemoveAtom(i)
    smiles = Chem.MolToSmiles(rest, isomericSmiles=False)
    if name := _NAMES.get(smiles):
        return name
    # Unverzweigte Kette: bis auf die Länge eindeutig
    n = smiles.count("C")
    return f"(CH₂){str(n - 1).translate(_SUB)}CH₃" if n > 3 and smiles in ("*" + "C" * n, "C" * n + "*") else ""


def _multiset(names: list[str]) -> str:
    order = Counter(sorted(names, key=lambda s: (s == "H", s)))
    return " + ".join(f"{n} {name}" if n > 1 else name for name, n in order.items())


def _on_hetero(atom: Chem.Atom, names: list[str]) -> str:
    """O, N oder S gehört zur Gruppe: „OH“ und „OCOCH₃“ statt „H“ und „COCH₃“."""
    text = atom.GetSymbol() + _hs(atom.GetTotalNumHs())
    for name, n in Counter(sorted(names)).items():
        text += name if len(names) == 1 else f"({name})" if n == 1 else f"({name}){str(n).translate(_SUB)}"
    return text


def _place(atom: Chem.Atom) -> str:
    if atom.GetSymbol() not in _ELEMENT:
        return ""
    kind = "aromatic " if atom.GetIsAromatic() else "ring " if atom.IsInRing() else ""
    if not kind and atom.GetSymbol() == "C":
        double = any(b.GetBondType() == Chem.BondType.DOUBLE and b.GetOtherAtom(atom).GetSymbol() == "O" for b in atom.GetBonds())
        kind = "C=O " if double else "chain "
    return f"on {'an' if kind.startswith('a') else 'a'} {kind}{_ELEMENT[atom.GetSymbol()]}"


class _Side:
    """Eine der beiden Strukturen mit dem, was an ihr markiert ist."""

    def __init__(self, mol, match, atoms, bonds):
        self.mol, self.match = mol, list(match)
        self.index = {atom: k for k, atom in enumerate(match)}  # Atom → gemeinsame Nummer
        self.extra = {i for i in atoms if i not in self.index}
        self.bonds = [mol.GetBondWithIdx(b) for b in bonds]

    def node(self, side: int, atom: int):
        return self.index[atom] if atom in self.index else (side, atom)


def _exchange(sides, shared: int, parts) -> tuple[str, str] | None:
    """Austausch am gemeinsamen Atom `shared`: („OH → OCOCH₃“, „on an aromatic carbon“) oder None."""
    anchors = [s.mol.GetAtomWithIdx(s.match[shared]) for s in sides]
    names, orders = [], []
    for side, anchor, atoms in zip(sides, anchors, parts):
        found, order = [], 0
        for bond in anchor.GetBonds():
            other = bond.GetOtherAtomIdx(anchor.GetIdx())
            if other not in atoms:
                continue
            rest, todo = set(), [other]
            while todo:
                i = todo.pop()
                if i not in rest:
                    rest.add(i)
                    todo += [n.GetIdx() for n in side.mol.GetAtomWithIdx(i).GetNeighbors() if n.GetIdx() != anchor.GetIdx()]
            # Der Rest darf nur aus Eigenem bestehen; über eine zweite Bindung hinge er am Gerüst
            name = _group_name(side.mol, anchor.GetIdx(), rest) if rest <= atoms else ""
            if not name:
                return None
            atoms = atoms - rest
            found.append(name)
            order += bond.GetBondTypeAsDouble()
        if atoms:
            return None
        names.append(found)
        orders.append(order)
    hydrogens = [a.GetTotalNumHs() for a in anchors]
    if orders[0] + hydrogens[0] != orders[1] + hydrogens[1]:
        return None
    if anchors[0].GetSymbol() in _HETERO and not anchors[0].GetFormalCharge() and not any("=" in n[:1] for f in names for n in f):
        labels = [_on_hetero(a, f) for a, f in zip(anchors, names)]
        kept = [[n for n in a.GetNeighbors() if n.GetIdx() in s.index] for a, s in zip(anchors, sides)]
        places = {_place(k[0]) if len(k) == 1 else _place(a) for a, k in zip(anchors, kept)}
    else:
        fewest = min(hydrogens)
        labels = [_multiset(f + ["H"] * (h - fewest)) for f, h in zip(names, hydrogens)]
        places = {_place(a) for a in anchors}
    if labels[0] == labels[1]:
        return None
    return " → ".join(labels), places.pop() if len(places) == 1 else ""


def _end(atom: Chem.Atom) -> str:
    return atom.GetSymbol() + (_hs(atom.GetTotalNumHs()) if atom.GetSymbol() in _HETERO and atom.GetDegree() == 1 else "") + _charge(atom)


def _changed_bond(sides, pair) -> tuple[str, str] | None:
    """„C=O → C–OH“, wenn die Bindung auf beiden Seiten da ist und keine aromatisch zählt."""
    labels, ring = [], set()
    ends = sorted(pair, key=lambda k: (sides[0].mol.GetAtomWithIdx(sides[0].match[k]).GetSymbol() != "C", k))
    for s in sides:
        a, b = (s.mol.GetAtomWithIdx(s.match[k]) for k in ends)
        bond = s.mol.GetBondBetweenAtoms(a.GetIdx(), b.GetIdx())
        if bond is None or bond.GetBondType() not in _LINE:
            return None
        labels.append(_end(a) + _LINE[bond.GetBondType()] + _end(b))
        ring.add(bond.IsInRing())
    return " → ".join(labels), "one bond" + (" in a ring" if ring == {True} else "")


def _count(side: _Side, atoms, bonds) -> str:
    n, word = (len(atoms), "atom") if atoms else (len(bonds), "bond")
    return f"{n} {word}{'' if n == 1 else 's'}" if n else "nothing"


def _spot(side: _Side, atoms, bonds, shared, coords):
    """(Ort, markiert?) dieses Unterschieds in einer Zeichnung; ohne Gegenstück (freies Ion) kein Ort."""
    places = [coords[i] for i in sorted(atoms)] or [
        tuple((p + q) / 2 for p, q in zip(coords[b.GetBeginAtomIdx()], coords[b.GetEndAtomIdx()])) for b in bonds]
    if not places:
        return coords[side.match[min(shared)]] if shared else None, False
    centre = tuple(sum(v) / len(places) for v in zip(*places))
    return min(places, key=lambda p: math.dist(p, centre)), True


def differences(mols, matches, highlights, coords) -> list[dict]:
    """Die Unterschiede zweier Strukturen als Punkte. `coords`: je Struktur Atomnummer → Ort im SVG."""
    if len(mols) != 2 or not all(matches):
        return []
    sides = [_Side(m, hit, a, b) for m, hit, a, b in zip(mols, matches, *highlights)]
    changed = {s.index[i] for s, atoms in zip(sides, highlights[0]) for i in atoms if i in s.index}
    parent: dict = {k: k for k in changed}

    def root(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            x = parent[x]
        return x

    for n, side in enumerate(sides):
        for i in side.extra:
            root((n, i))
        for bond in side.bonds:
            a, b = (side.node(n, i) for i in (bond.GetBeginAtomIdx(), bond.GetEndAtomIdx()))
            parent[root(a)] = root(b)
    groups: dict = {}
    for node in list(parent):
        groups.setdefault(root(node), set()).add(node)

    found = []
    for nodes in groups.values():
        shared = {k for k in nodes if isinstance(k, int)}
        own = [{x[1] for x in nodes if not isinstance(x, int) and x[0] == n} for n in range(2)]
        bonds = [[b for b in s.bonds if s.node(n, b.GetBeginAtomIdx()) in nodes] for n, s in enumerate(sides)]
        between = {frozenset(s.index[i] for i in (b.GetBeginAtomIdx(), b.GetEndAtomIdx()))
                   for s, group in zip(sides, bonds) for b in group
                   if b.GetBeginAtomIdx() in s.index and b.GetEndAtomIdx() in s.index}
        named = None
        if len(shared) == 1 and not between and not shared & changed:
            named = _exchange(sides, *shared, own)
        elif len(between) == 1 and not any(own) and not shared & changed:
            named = _changed_bond(sides, *between)
        elif len(nodes) == 1 and shared:
            a, b = (s.mol.GetAtomWithIdx(s.match[k]) for s in sides for k in shared)
            named = f"{_atom(a)} → {_atom(b)}", "different charge" if a.GetFormalCharge() != b.GetFormalCharge() else "different isotope"
        marked = [atoms | {s.match[k] for k in shared & changed} for s, atoms in zip(sides, own)]
        spots = [_spot(s, m, b, shared, c) for s, m, b, c in zip(sides, marked, bonds, coords)]
        counts = [_count(s, m, b) for s, m, b in zip(sides, marked, bonds)]
        found.append({"named": named, "spots": spots, "text": f"marked: {counts[0]} left, {counts[1]} right"})
    # Leserichtung: links nach rechts, dann von oben
    found.sort(key=lambda d: [spot or (math.inf, 0) for spot, _ in d["spots"]])
    twins = Counter(d["named"] for d in found)
    seen: Counter = Counter()
    points = []
    for n, d in enumerate(found, start=1):
        label, text = d["named"] or (f"difference {n}", d["text"])
        if d["named"] and twins[d["named"]] > 1:
            seen[d["named"]] += 1
            label += f" ({seen[d['named']]})"
        (at, _), (also, _) = sorted(d["spots"], key=lambda s: not s[1])
        points.append({"id": f"diff{n}", "kind": "difference", "label": label, "text": text or d["text"],
                       "at": [round(v, 1) for v in at], **({"also": [round(v, 1) for v in also]} if also else {})})
    return points
