"""Elektronenpfeile in Worten (W24): damit das Panel nach genau einem Pfeil fragen kann.

`data-geometry` sagt, wo ein Pfeil liegt, aber nur Map-Nummern, keine Elemente. Jeder Schritt mit Pfeilen
trägt deshalb ein eigenes `<desc id="chempane-arrows">`, in der Reihenfolge der gezeichneten Pfeile:

    {"v": 1, "arrows": [{"id": "arrow1", "electrons": 2, "from": "lone pair on O⁻", "to": "C",
                         "detail": "from a lone pair on O⁻ (HO⁻) to C (CH₂, bonded to CH₃ and Br)"}]}

`from` und `to` stehen auf dem Knopf, `detail` im Satz an Claude; dort unterscheiden Wasserstoffe und
Nachbarn zwei gleiche Elemente. Der Block ist eine Zusage nach außen wie `plot_points`: `v`, `id`, `from`,
`to` und `detail` bleiben. JSON mit Escapes, weil RDKit das SVG als iso-8859-1 deklariert.
"""
from __future__ import annotations

import json
import re
from collections.abc import Sequence
from xml.sax.saxutils import escape

from rdkit import Chem

DESC_ID = "chempane-arrows"
VERSION = 1
_SUB = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_SUP = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_BOND = {1: "–", 2: "=", 3: "≡"}
_HALOGENS = {"F", "Cl", "Br", "I"}


def _charge(atom: Chem.Atom) -> str:
    q = atom.GetFormalCharge()
    return f"{str(abs(q)).translate(_SUP) if abs(q) > 1 else ''}{'⁺' if q > 0 else '⁻'}" if q else ""


def _short(atom: Chem.Atom) -> str:
    return atom.GetSymbol() + _charge(atom)


def _heavy(atom: Chem.Atom) -> list[Chem.Atom]:
    return [n for n in atom.GetNeighbors() if n.GetAtomicNum() > 1]


def _group(atom: Chem.Atom) -> str:
    """„CH₃“, „OH“, „H₂O“, „HO⁻“: das Atom mit seinen Wasserstoffen, allein stehend in Formelschreibweise.

    Halogene stehen immer ohne H da: Der Nachbar ist in „H–Br“ schon genannt.
    """
    counted = atom.GetAtomicNum() > 1 and atom.GetSymbol() not in _HALOGENS
    h = atom.GetTotalNumHs(includeNeighbors=True) if counted else 0
    hs = f"H{str(h).translate(_SUB) if h > 1 else ''}" if h else ""
    alone = not _heavy(atom) and atom.GetSymbol() != "C"
    return (hs + atom.GetSymbol() if alone else atom.GetSymbol() + hs) + _charge(atom)


def _joined(words: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(words[:-1]), words[-1]])) if words else ""


def _atom(atom: Chem.Atom) -> str:
    # Die Wasserstoffe eines Schweratoms stehen schon in der Gruppe, außer bei Halogenen
    counted = atom.GetAtomicNum() > 1 and atom.GetSymbol() not in _HALOGENS
    near = _heavy(atom) if counted else list(atom.GetNeighbors())
    about = [_group(atom)] if _group(atom) != _short(atom) else []
    if atom.GetSymbol() == "H" and near and near[0].GetSymbol() not in _HALOGENS:
        about.append(f"in {_group(near[0])}")  # die Gruppe zählt dieses H schon mit
    elif near:
        about.append("bonded to " + _joined(sorted(map(_group, near), key=lambda g: (g[0] != "C", g))))
    return _short(atom) + (f" ({', '.join(about)})" if about else "")


def _pair(a: Chem.Atom, b: Chem.Atom, gain: int = 0) -> tuple[str, str]:
    """(„C–Br bond“, „CH₂–Br“) in üblicher Schreibweise: O–H, C–H, aber H–Br."""
    if a.GetSymbol() == "H" and b.GetSymbol() not in _HALOGENS | {"H"}:
        a, b = b, a
    bond = a.GetOwningMol().GetBondBetweenAtoms(a.GetIdx(), b.GetIdx())
    line = _BOND.get(int(bond.GetBondTypeAsDouble() if bond else 1) + gain, "–")
    return f"{a.GetSymbol()}{line}{b.GetSymbol()} bond", f"{_group(a)}{line}{_group(b)}"


def _bond(a: Chem.Atom, b: Chem.Atom) -> str:
    text, groups = _pair(a, b)
    heavy = [x for x in (a, b) if x.GetSymbol() != "H"]
    if len(heavy) == 1 and heavy[0].GetSymbol() not in _HALOGENS:
        groups = f"in {_group(heavy[0])}"
    return f"the {text}" + ("" if groups == text.removesuffix(" bond") else f" ({groups})")


def describe(placed: dict, atoms: dict[int, Chem.Atom], number: int) -> dict:
    """Ein gezeichneter Pfeil (`mechanism_renderer._place_arrow`) in Worten."""
    source = atoms[placed["src_map"]]
    if placed["bond"]:
        ends = [atoms[m] for m in placed["bond"]]
        start, start_long = _pair(*ends)[0], _bond(*ends)
    elif placed["kind"] == "lone_pair":
        start, start_long = f"lone pair on {_short(source)}", f"a lone pair on {_atom(source)}"
    else:
        start, start_long = _short(source), _atom(source)
    if placed["tgt_bond"]:
        ends = [atoms[m] for m in placed["tgt_bond"]]
        end = _pair(*ends)[0]
        end_long = f"{_bond(*ends)}, which becomes {_pair(*ends, gain=1)[0].removesuffix(' bond')}"
    else:
        target = atoms[placed["tgt_map"]]
        end, end_long = _short(target), _atom(target)
    return {"id": f"arrow{number}", "electrons": 2 if placed["style"] == "full" else 1,
            "from": start, "to": end, "detail": f"from {start_long} to {end_long}"}


def entries(placed: Sequence[dict], mols: Sequence[Chem.Mol]) -> list[dict]:
    atoms = {a.GetAtomMapNum(): a for mol in mols for a in mol.GetAtoms() if a.GetAtomMapNum()}
    return [describe(p, atoms, i) for i, p in enumerate(placed, start=1)]


def embed(svg: str, found: Sequence[dict]) -> str:
    """Hängt den Block hinter das `<svg>`-Tag; ohne Pfeile unverändert."""
    if not found:
        return svg
    end = svg.index(">", svg.index("<svg")) + 1
    text = escape(json.dumps({"v": VERSION, "arrows": list(found)}, separators=(",", ":")))
    return f'{svg[:end]}<desc id="{DESC_ID}">{text}</desc>{svg[end:]}'


def strip(svg: str) -> str:
    """Das SVG ohne Block: Der gehostete Server lässt ihn weg, bevor er ein zu großes Ergebnis ablehnt."""
    return re.sub(rf'<desc id="{DESC_ID}">[^<]*</desc>', "", svg, count=1)
