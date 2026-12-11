"""Newman-Projektion entlang einer C–C-Einfachbindung der Hauptkette.

Darstellung nach IUPAC (Gold Book „Newman projection“, N04134; PAC 1996, 68,
2193, S. 2212): Blick entlang der Bindung, die Bindungen des vorderen Atoms
treffen sich in der Mitte, das hintere Atom ist ein Kreis, seine Bindungen
beginnen am Kreisrand. Torsionswinkel und Vorzeichen nach Gold Book „torsion
angle“ (T06406; PAC 1996, 68, 2193, S. 2220): positiv, wenn die vordere
Bindung im Uhrzeigersinn um weniger als 180° gedreht werden muss, um die
hintere zu verdecken.

Die Reihenfolge der Substituenten im Uhrzeigersinn kommt aus dem
Chiralitätstag (wie in `projection.py`, ohne 3D): RDKit liest den Drehsinn
vom ersten Nachbarn aus. Für das hintere Atom ist das der Blick des
Betrachters (vom vorderen Atom her), für das vordere Atom der Gegenblick.
Geprüft wird das nicht mit diesem Code, sondern gegen eine ETKDG-Einbettung
(tests/test_newman.py).

Wählbar sind nur Bindungen der Hauptkette zwischen zwei sp³-Kohlenstoffen
außerhalb von Ringen: Das Modell kennt bei Namenseingabe keine Atomindizes,
nur Lokanten, und die zählen entlang der Kohlenstoffkette. C–N und C–O
bleiben draußen, weil N und O im Neutralmolekül statt eines dritten
Substituenten ein freies Elektronenpaar tragen.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from rdkit import Chem

from chempane.projection import (
    _CHAIR_LEFT,
    _FONT,
    _FONT_SIZE,
    _STROKE,
    _UNSPECIFIED,
    _Box,
    _chair_label,
    _chair_text_width,
    _clockwise_in,
    _h_count,
    _line,
    _text,
    _with_h,
    _wrap,
)
from chempane.svg_renderer import BOND_LINE_WIDTH

# --- Hauptkette und Lokanten --------------------------------------------------

_PREFIX = {
    "F": "fluoro",
    "Cl": "chloro",
    "Br": "bromo",
    "I": "iodo",
    "OH": "hydroxy",
    "NH2": "amino",
    "OCH3": "methoxy",
    "CH3": "methyl",
    "CH2CH3": "ethyl",
    "CH(CH3)2": "isopropyl",
    "C(CH3)3": "tert-butyl",
    "Ph": "phenyl",
    "CN": "cyano",
}


def _chain_carbons(m: Chem.Mol) -> dict[int, list[int]]:
    """Kohlenstoffe außerhalb von Ringen und ihre Kohlenstoff-Nachbarn derselben Art."""
    acyclic = {
        a.GetIdx()
        for a in m.GetAtoms()
        if a.GetAtomicNum() == 6 and not a.IsInRing()
    }
    return {
        c: [
            n.GetIdx()
            for n in m.GetAtomWithIdx(c).GetNeighbors()
            if n.GetIdx() in acyclic
        ]
        for c in acyclic
    }


def _tree_paths(adj: dict[int, list[int]]) -> list[list[int]]:
    """Alle Wege zwischen zwei Enden (Grad ≤ 1) in einem Wald, dazu Einzelatome."""
    ends = [c for c, nb in adj.items() if len(nb) <= 1]
    paths = []
    for start in ends:
        if not adj[start]:
            paths.append([start])
            continue
        prev = {start: None}
        stack = [start]
        while stack:
            cur = stack.pop()
            for n in adj[cur]:
                if n not in prev:
                    prev[n] = cur
                    stack.append(n)
        for end in ends:
            if end <= start or end not in prev:
                continue
            path = [end]
            while path[-1] != start:
                path.append(prev[path[-1]])
            paths.append(path[::-1])
    return paths


def _principal_class(m: Chem.Mol, c: int, on: set[int]) -> int:
    """Rang der Suffix-Gruppe an c: 4 Säure, 3 C=O, 2 OH, 1 NH2/NH, 0 keine.

    Gekürzte IUPAC-Seniorität (P-41): nur was in Lehrbuch-Newman-Fällen vorkommt.
    """
    double_o = hydroxy = amine = False
    for nbr in m.GetAtomWithIdx(c).GetNeighbors():
        if nbr.GetIdx() in on or nbr.GetAtomicNum() not in (7, 8):
            continue
        order = m.GetBondBetweenAtoms(c, nbr.GetIdx()).GetBondTypeAsDouble()
        protic = _h_count(m, nbr.GetIdx()) > 0 or nbr.GetFormalCharge() < 0
        if nbr.GetAtomicNum() == 8:
            double_o |= order == 2
            hydroxy |= order == 1 and protic
        else:
            amine |= order == 1 and protic
    if double_o and hydroxy:
        return 4
    return 3 if double_o else 2 if hydroxy else 1 if amine else 0


def _chain_key(m: Chem.Mol, path: list[int]):
    on = set(path)
    classes = [_principal_class(m, c, on) for c in path]
    best = max(classes)
    principal = [pos for pos, k in enumerate(classes, start=1) if best and k == best]
    multiple, subs, named = [], [], []
    for pos, c in enumerate(path, start=1):
        atom = m.GetAtomWithIdx(c)
        for nbr in atom.GetNeighbors():
            if nbr.GetIdx() in on or nbr.GetAtomicNum() == 1:
                continue
            subs.append(pos)
            label = substituent_label(m, nbr.GetIdx(), c)
            named.append((_PREFIX.get(label, label), pos))
        if pos < len(path):
            if m.GetBondBetweenAtoms(c, path[pos]).GetBondTypeAsDouble() > 1:
                multiple.append(pos)
    return (
        -best,
        -len(principal),
        -len(path),
        -len(subs),
        sorted(principal),
        sorted(multiple),
        sorted(subs),
        [pos for _, pos in sorted(named)],
        path,
    )


def main_chain(m: Chem.Mol) -> list[int]:
    """Hauptkette C1…Cn (Atomindizes in `m`), gezählt nach den kleinsten Lokanten.

    Vereinfachte IUPAC-Reihenfolge: meiste Suffix-Gruppen (OH, NH2, =O, COOH),
    dann längste Kette, dann meiste Substituenten; Zählrichtung nach den
    kleinsten Lokanten der Suffix-Gruppen, der Mehrfachbindungen, aller
    Substituenten, dann alphabetisch. Bei vollständigem Gleichstand
    entscheiden die Atomindizes — das macht das Ergebnis reproduzierbar.
    """
    paths = _tree_paths(_chain_carbons(m))
    candidates = [p for path in paths for p in (path, path[::-1])]
    if not candidates:
        return []
    return min(candidates, key=lambda p: _chain_key(m, p))


# --- Etiketten -----------------------------------------------------------------

_HILL_ORDER = ("C", "H")


def _branch(m: Chem.Mol, start: int, anchor: int) -> list[int]:
    seen, stack = {anchor, start}, [start]
    out = [start]
    while stack:
        cur = stack.pop()
        for n in m.GetAtomWithIdx(cur).GetNeighbors():
            if n.GetIdx() not in seen:
                seen.add(n.GetIdx())
                out.append(n.GetIdx())
                stack.append(n.GetIdx())
    return out


def _alkyl(m: Chem.Mol, start: int, anchor: int) -> str | None:
    """Unverzweigte Alkylkette: CH2CH2CH3, (CH2)3CH3 …"""
    prev, cur, n = anchor, start, 0
    while True:
        atom = m.GetAtomWithIdx(cur)
        if atom.GetAtomicNum() != 6 or atom.GetFormalCharge() or atom.IsInRing():
            return None
        heavy = [x for x in atom.GetNeighbors() if x.GetAtomicNum() != 1 and x.GetIdx() != prev]
        hs = _h_count(m, cur)
        if not heavy:
            if hs != 3:
                return None
            break
        if len(heavy) != 1 or hs != 2 or heavy[0].GetAtomicNum() != 6:
            return None
        if m.GetBondBetweenAtoms(cur, heavy[0].GetIdx()).GetBondTypeAsDouble() != 1:
            return None
        n += 1
        prev, cur = cur, heavy[0].GetIdx()
    if n == 0:
        return "CH3"
    return "CH2" * n + "CH3" if n <= 2 else f"(CH2){n}CH3"


def _phenyl(m: Chem.Mol, start: int, anchor: int) -> bool:
    atom = m.GetAtomWithIdx(start)
    if not atom.GetIsAromatic() or atom.GetAtomicNum() != 6:
        return False
    branch = _branch(m, start, anchor)
    heavy = [i for i in branch if m.GetAtomWithIdx(i).GetAtomicNum() != 1]
    return len(heavy) == 6 and all(
        m.GetAtomWithIdx(i).GetAtomicNum() == 6 and m.GetAtomWithIdx(i).GetIsAromatic()
        for i in heavy
    )


def _formula(m: Chem.Mol, start: int, anchor: int) -> str:
    """Summenformel des Astes in Hill-Reihenfolge — die Rückfallschreibweise."""
    counts: dict[str, int] = {}
    for i in _branch(m, start, anchor):
        sym = m.GetAtomWithIdx(i).GetSymbol()
        counts[sym] = counts.get(sym, 0) + 1
    order = [s for s in _HILL_ORDER if s in counts] if "C" in counts else []
    order += sorted(s for s in counts if s not in order)
    return "".join(s + (str(counts[s]) if counts[s] > 1 else "") for s in order)


def substituent_label(m: Chem.Mol, idx: int, anchor: int) -> str:
    """Kondensierte Formel des Substituenten `idx` an `anchor` (nie leer)."""
    atom = m.GetAtomWithIdx(idx)
    label = _chair_label(m, atom, anchor)
    if label is not None:
        return label
    alkyl = _alkyl(m, idx, anchor)
    if alkyl is not None:
        return alkyl
    if _phenyl(m, idx, anchor):
        return "Ph"
    return _formula(m, idx, anchor)


def _left_label(label: str) -> str:
    """Schreibweise links der Bindung (die Bindung kommt von rechts)."""
    if label in _CHAIR_LEFT:
        return _CHAIR_LEFT[label]
    match = re.fullmatch(r"\(CH2\)(\d+)CH3", label)
    if match:
        return f"H3C(H2C){match.group(1)}"
    if re.fullmatch(r"(CH2)+CH3", label):
        return "H3C" + "H2C" * label.count("CH2")
    return label


# --- Bindungen -----------------------------------------------------------------


def _is_rotor_atom(m: Chem.Mol, idx: int) -> bool:
    atom = m.GetAtomWithIdx(idx)
    return (
        atom.GetAtomicNum() == 6
        and atom.GetDegree() == 4
        and not atom.IsInRing()
        and all(b.GetBondType() == Chem.BondType.SINGLE for b in atom.GetBonds())
    )


@dataclass
class _Setup:
    m: Chem.Mol  # Molekül mit expliziten H (Indizes wie Chem.AddHs(mol))
    chain: list[int]
    bonds: list[tuple[int, int]]  # Positionen (0-basiert) k, k+1 in der Kette
    default: tuple[int, int] = field(default=(0, 1))


def _bond_name(pair: tuple[int, int]) -> str:
    return f"C{pair[0] + 1}-C{pair[1] + 1}"


def _setup(mol: Chem.Mol) -> _Setup | None:
    if mol is None:
        return None
    m = _with_h(mol)
    chain = main_chain(m)
    bonds = [
        (k, k + 1)
        for k in range(len(chain) - 1)
        if _is_rotor_atom(m, chain[k]) and _is_rotor_atom(m, chain[k + 1])
    ]
    if not bonds:
        return None
    mid = (len(chain) - 1) / 2

    def heavy_subs(pair):
        a, b = chain[pair[0]], chain[pair[1]]
        return sum(
            n.GetAtomicNum() != 1 and n.GetIdx() not in (a, b)
            for x in (a, b)
            for n in m.GetAtomWithIdx(x).GetNeighbors()
        )

    # Standard: am höchsten substituiert, dann am nächsten an der Kettenmitte,
    # dann der kleinere Lokant.
    default = min(
        bonds, key=lambda p: (-heavy_subs(p), abs((p[0] + p[1]) / 2 - mid), p[0])
    )
    return _Setup(m=m, chain=chain, bonds=bonds, default=default)


def newman_bonds(mol: Chem.Mol) -> list[str]:
    """Wählbare Bindungen als "C2-C3", leer wenn es keine gibt."""
    setup = _setup(mol)
    return [] if setup is None else [_bond_name(p) for p in setup.bonds]


_BOND_RE = re.compile(r"^\s*C?(\d+)\s*[-–—]\s*C?(\d+)\s*$", re.IGNORECASE)


def _pick_bond(setup: _Setup, bond: str) -> tuple[int, int]:
    if not bond.strip():
        return setup.default
    match = _BOND_RE.match(bond)
    available = ", ".join(_bond_name(p) for p in setup.bonds)
    if match:
        lo, hi = sorted((int(match.group(1)) - 1, int(match.group(2)) - 1))
        if (lo, hi) in setup.bonds:
            return (lo, hi)
    raise ValueError(
        f"No Newman projection along '{bond}'. Available bonds: {available}."
    )


# --- Projektion ----------------------------------------------------------------


def _cip_key(m: Chem.Mol, start: int, origin: int, depth: int = 6) -> tuple:
    """Priorität des Astes ab `start` (von `origin` aus), CIP-Regel 1 als Näherung.

    Sphäre für Sphäre die Ordnungszahlen absteigend, Mehrfachbindungen mit
    Duplikatatomen. Das reicht, um Cl vor OH vor CH3 vor H zu ordnen; die volle
    hierarchische Auswertung (Regeln 1b–5) braucht ein Bezugssubstituent nicht.
    """
    key = [(m.GetAtomWithIdx(start).GetAtomicNum(),)]
    seen = {origin, start}
    frontier = [start]
    for _ in range(depth):
        zs, nxt = [], []
        for a in frontier:
            for bond in m.GetAtomWithIdx(a).GetBonds():
                n = bond.GetOtherAtom(m.GetAtomWithIdx(a))
                if n.GetIdx() in seen:
                    continue
                order = int(round(bond.GetBondTypeAsDouble())) if not bond.GetIsAromatic() else 1
                zs.extend([n.GetAtomicNum()] * max(order, 1))
                seen.add(n.GetIdx())
                nxt.append(n.GetIdx())
        if not zs:
            break
        key.append(tuple(sorted(zs, reverse=True)))
        frontier = nxt
    return tuple(key)


def _reference(m, chain, pos, partner, subs, ranks) -> tuple[int, bool]:
    """Bezugssubstituent: weiterlaufende Hauptkette, sonst höchste CIP-Priorität.

    Zweiter Wert: ob der Bezug eindeutig ist (drei H haben keinen).
    """
    step = pos - partner  # vom Partner weg
    nxt = pos + step
    if 0 <= nxt < len(chain) and chain[nxt] in subs:
        return chain[nxt], True
    best = max(subs, key=lambda s: (ranks[s], -s))
    unique = sum(ranks[s] == ranks[best] for s in subs) == 1
    return best, unique


def _unspecified(m: Chem.Mol, idx: int, subs: list[int], partner: int, sym) -> bool:
    """Drei verschiedene Substituenten (plus Partner), aber kein Tag."""
    if m.GetAtomWithIdx(idx).GetChiralTag() != _UNSPECIFIED:
        return False
    return len({sym[s] for s in subs + [partner]}) == 4


@dataclass
class NewmanProjection:
    bond: str
    front_locant: int
    rear_locant: int
    # Je Substituent: (Atomindex in Chem.AddHs(mol), Etikett, Winkel im Uhrzeigersinn von oben)
    front: list[tuple[int, str, float]]
    rear: list[tuple[int, str, float]]
    front_index: int
    rear_index: int
    dihedral: int
    has_reference: bool
    front_unspecified: bool
    rear_unspecified: bool
    bonds: list[str]
    default_bond: str
    conformation: str = ""
    staggered: bool = False
    eclipsed: bool = False


def _norm(angle: float) -> float:
    """Auf (-180, 180] bringen."""
    a = math.fmod(angle, 360.0)
    if a <= -180:
        a += 360
    elif a > 180:
        a -= 360
    return a


# Klyne–Prelog-Namen nur an den genauen Winkeln (Auftrag); das Gold Book
# definiert Bereiche (T06406), andere Winkel bleiben hier ohne Namen.
_CONFORMATIONS = {
    180: "antiperiplanar (anti)",
    60: "synclinal (gauche)",
    -60: "synclinal (gauche)",
    120: "anticlinal (eclipsed)",
    -120: "anticlinal (eclipsed)",
    0: "synperiplanar (eclipsed)",
}


def newman_projection(
    mol: Chem.Mol, bond: str = "", dihedral: int | None = None
) -> NewmanProjection | None:
    """Projektion entlang `bond` bei Diederwinkel `dihedral`; None ohne wählbare Bindung."""
    setup = _setup(mol)
    if setup is None:
        return None
    m, chain = setup.m, setup.chain
    k_front, k_rear = _pick_bond(setup, bond)
    f, r = chain[k_front], chain[k_rear]
    sym = list(Chem.CanonicalRankAtoms(m, breakTies=False, includeChirality=False))

    def side(pos, idx, partner_pos, partner, viewer_side: bool):
        subs = [n.GetIdx() for n in m.GetAtomWithIdx(idx).GetNeighbors() if n.GetIdx() != partner]
        ranks = {s: _cip_key(m, s, idx) for s in subs}
        ref, unique = _reference(m, chain, pos, partner_pos, subs, ranks)
        others = sorted((s for s in subs if s != ref), key=lambda s: (ranks[s], -s), reverse=True)
        order = [ref, *others]
        if m.GetAtomWithIdx(idx).GetChiralTag() != _UNSPECIFIED:
            # RDKit: Drehsinn gesehen vom ersten Nachbarn (dem Partner) aus.
            cw_from_partner = _clockwise_in(m, idx, [partner, *order])
            # Hinten blickt der Betrachter wie der Partner, vorn entgegengesetzt.
            if cw_from_partner != viewer_side:
                order = [ref, others[1], others[0]]
        return order, unique, _unspecified(m, idx, subs, partner, sym)

    front_order, front_unique, front_open = side(k_front, f, k_rear, r, False)
    rear_order, rear_unique, rear_open = side(k_rear, r, k_front, f, True)
    has_reference = front_unique and rear_unique
    if dihedral is None:
        dihedral = 180 if has_reference else 60
    theta = int(round(_norm(float(dihedral))))

    front = [
        (s, substituent_label(m, s, f), 120.0 * i) for i, s in enumerate(front_order)
    ]
    rear = [
        (s, substituent_label(m, s, r), (theta + 120.0 * i) % 360)
        for i, s in enumerate(rear_order)
    ]
    eclipsed = theta % 120 == 0
    staggered = theta % 120 == 60
    return NewmanProjection(
        bond=_bond_name((k_front, k_rear)),
        front_locant=k_front + 1,
        rear_locant=k_rear + 1,
        front=front,
        rear=rear,
        front_index=f,
        rear_index=r,
        dihedral=theta,
        has_reference=has_reference,
        front_unspecified=front_open,
        rear_unspecified=rear_open,
        bonds=[_bond_name(p) for p in setup.bonds],
        default_bond=_bond_name(setup.default),
        conformation=_CONFORMATIONS.get(theta, "") if has_reference else "",
        staggered=staggered,
        eclipsed=eclipsed,
    )


# --- Zeichnung -----------------------------------------------------------------

_CIRCLE = 26.0  # Radius des hinteren Atoms
_BOND = 58.0  # Bindungslänge ab Mitte
_LABEL_GAP = 5.0
# Verdeckte Stellung: hintere Bindungen so weit gedreht, dass sie neben den
# vorderen sichtbar bleiben. Nur Zeichnung — der gemeldete Winkel bleibt exakt.
_ECLIPSE_OFFSET = 16.0


def _drawn_rear_angle(angle: float, front_angles: list[float]) -> float:
    for fa in front_angles:
        d = _norm(angle - fa)
        if abs(d) < _ECLIPSE_OFFSET:
            return (fa + (_ECLIPSE_OFFSET if d >= 0 else -_ECLIPSE_OFFSET)) % 360
    return angle


def drawn_positions(p: NewmanProjection) -> dict[int, tuple[float, float]]:
    """Endpunkte jeder Bindung (x, y) im SVG — dieselbe Geometrie wie `newman_svg`."""
    front_angles = [a for _, _, a in p.front]
    out = {}
    for idx, _, angle in p.front:
        out[idx] = _point(angle, _BOND)
    for idx, _, angle in p.rear:
        out[idx] = _point(_drawn_rear_angle(angle, front_angles), _BOND)
    return out


def _point(angle: float, radius: float) -> tuple[float, float]:
    rad = math.radians(angle)
    # Im Uhrzeigersinn von oben; SVG zählt y nach unten.
    return radius * math.sin(rad), -radius * math.cos(rad)


def _circle_path(radius: float) -> str:
    return (
        f"<path d='M {-radius:.1f},0 A {radius:.1f},{radius:.1f} 0 1,0 {radius:.1f},0 "
        f"A {radius:.1f},{radius:.1f} 0 1,0 {-radius:.1f},0 Z' style='fill:none;"
        f"stroke:{_STROKE};stroke-width:{BOND_LINE_WIDTH}px' />"
    )


def _label_at(
    parts: list[str], box: _Box, label: str, angle: float, side: int = 0, *, rects: list
) -> None:
    x, y = _point(angle, _BOND + _LABEL_GAP)
    sx = math.sin(math.radians(angle))
    cy = -math.cos(math.radians(angle))
    if side and abs(sx) < 0.5:
        # Auseinandergerücktes Paar oben/unten: jedes Etikett zur eigenen Seite verankert.
        sx = 0.5 * side
    if sx > 0.35:
        anchor, text = "start", label
    elif sx < -0.35:
        anchor, text = "end", _left_label(label)
    else:
        anchor, text = "middle", label
    # Senkrecht: Grundlinie so legen, dass der Text vom Bindungsende weg steht.
    baseline = y + _FONT_SIZE * 0.35 + cy * _FONT_SIZE * 0.45
    parts.append(_text(text, x, baseline, anchor))
    w = _chair_text_width(text)
    left = {"start": x, "middle": x - w / 2, "end": x - w}[anchor]
    box.add(left, baseline - _FONT_SIZE, left + w, baseline + 6)
    rects.append((label, left, baseline - _FONT_SIZE * 0.75, left + w, baseline + 4))


# Etiketten zweier fast deckungsgleicher Bindungen (verdeckte Stellung)
# rücken auseinander, damit sie sich nicht überdecken.
_LABEL_SPREAD = 36.0


def _spread_labels(front: list[float], rear: list[float]) -> dict:
    """Winkel und Seite (−1 links, +1 rechts, 0 frei) je Etikett."""
    out = {("front", a): (a, 0) for a in front}
    out.update({("rear", a): (a, 0) for a in rear})
    for fa in front:
        for ra in rear:
            d = _norm(ra - fa)
            if abs(d) < _LABEL_SPREAD:
                mid = fa + d / 2
                sign = 1 if d >= 0 else -1
                lo = (mid - sign * _LABEL_SPREAD / 2) % 360
                hi = (mid + sign * _LABEL_SPREAD / 2) % 360
                # Seite folgt der Lage auf dem Bildschirm (x), nicht dem Drehsinn.
                lo_x, hi_x = math.sin(math.radians(lo)), math.sin(math.radians(hi))
                out["front", fa] = (lo, -1 if lo_x < hi_x else 1)
                out["rear", ra] = (hi, 1 if lo_x < hi_x else -1)
    return out


def label_boxes(p: NewmanProjection) -> list[tuple]:
    """Etikett-Rechtecke (label, x0, y0, x1, y1) — dieselbe Lage wie im SVG."""
    return _drawing(p)[2]


def newman_svg(p: NewmanProjection) -> str:
    """Newman-Projektion als SVG (Strichstärke aus BOND_LINE_WIDTH)."""
    parts, box, _ = _drawing(p)
    return _wrap(parts, box)


def _drawing(p: NewmanProjection):
    parts, box, rects = [], _Box(), []
    box.add(-_CIRCLE, -_CIRCLE, _CIRCLE, _CIRCLE)
    positions = drawn_positions(p)
    # Hinten zuerst: die vorderen Bindungen liegen darüber.
    parts.append(_circle_path(_CIRCLE))
    front_angles = [a for _, _, a in p.front]
    rear_drawn = [_drawn_rear_angle(a, front_angles) for _, _, a in p.rear]
    label_angle = _spread_labels(front_angles, rear_drawn)
    for (idx, label, _), drawn in zip(p.rear, rear_drawn):
        x0, y0 = _point(drawn, _CIRCLE)
        x1, y1 = positions[idx]
        parts.append(_line(x0, y0, x1, y1))
        box.add(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        _label_at(parts, box, label, *label_angle[("rear", drawn)], rects=rects)
    for idx, label, angle in p.front:
        x1, y1 = positions[idx]
        parts.append(_line(0, 0, x1, y1, cap="round"))
        box.add(min(0, x1), min(0, y1), max(0, x1), max(0, y1))
        _label_at(parts, box, label, *label_angle[("front", angle)], rects=rects)
    caption_y = box.y1 + _FONT_SIZE + 4
    caption = f"view along {p.bond.replace('-', '–')}: front C{p.front_locant}, rear C{p.rear_locant}"
    parts.append(
        f"<text x='0' y='{caption_y:.1f}' font-family='{_FONT}' font-size='12' "
        f"text-anchor='middle' fill='{_STROKE}'>{caption}</text>"
    )
    half = len(caption) * 12 * 0.55 / 2
    box.add(-half, caption_y - 12, half, caption_y + 4)
    return parts, box, rects


def newman_note(p: NewmanProjection) -> str:
    """Ein Satz fürs Modell: was gezeichnet ist."""

    def describe(locant, subs):
        return f"C{locant} ({', '.join(label for _, label, _ in subs)})"

    angle = f"{p.dihedral}°"
    if p.has_reference:
        ref = f"{p.front[0][1]}/{p.rear[0][1]}"
        name = p.conformation or ("staggered" if p.staggered else "eclipsed" if p.eclipsed else "no named conformation")
        what = f"dihedral {ref} {angle}: {name}"
    else:
        what = f"{'staggered' if p.staggered else 'eclipsed' if p.eclipsed else 'rotated'} ({angle})"
    text = (
        f"Newman projection along {p.bond}: front {describe(p.front_locant, p.front)}, "
        f"rear {describe(p.rear_locant, p.rear)} (clockwise, reference first); {what}."
    )
    others = [b for b in p.bonds if b != p.bond]
    if others:
        text += f" Other bonds: {', '.join(others)}."
    for locant, open_ in ((p.front_locant, p.front_unspecified), (p.rear_locant, p.rear_unspecified)):
        if open_:
            text += f" The input leaves the configuration at C{locant} open; the arrangement there is one of two."
    return text
