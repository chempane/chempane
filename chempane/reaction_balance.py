"""Stoffbilanz einer gezeichneten Reaktionsgleichung.

Zwei getrennte Schritte:

1. **Erhaltung prüfen**, wie die Gleichung dasteht (alle Koeffizienten 1 —
   die Listen von generate_reaction haben keine). Ergebnis: ausgeglichen oder
   die Elementdifferenz je Seite.
2. **Koeffizienten vorschlagen**, nur wenn der rationale Nullraum der
   Elementmatrix genau eindimensional ist und alle Einträge positiv sind.

Gerechnet wird an den vollen Molekülen (vor einer Gruppenabkürzung), Isotope
zählen als ihr Element, die Ladung ist eine eigene Zeile. Reagenzien im
Pfeiltext sind keine Stoffe der Gleichung und kommen hier nie an.

Texte sprechen von links/rechts, nie von Edukten/Produkten — beim
Retropfeil liest man die Gleichung andersherum, die Bilanz bleibt dieselbe.
Die Molmassen stammen wie bei der Ausbeute aus molmass.

Die **Atomökonomie** hängt an derselben Bilanz: Molmasse des Zielprodukts
mal Koeffizient durch die Summe der Molmassen aller Edukte mal Koeffizient
(B. M. Trost, Science 1991, 254, 1471, doi:10.1126/science.1962206; in
dieser Prozentform in den Lehrbüchern der grünen Chemie). Sie braucht eine
ausgeglichene Gleichung; Zielprodukt ist das erstgenannte Produkt.
"""

from __future__ import annotations

from fractions import Fraction
from math import gcd, lcm

from rdkit import Chem
from rdkit.Chem import Descriptors, rdMolDescriptors

from chempane.payloads import ReactionBalance
from chempane.solution import molar_mass

Counts = tuple[dict[str, int], int]  # (Element → Anzahl, Gesamtladung)

_ARROWS = {"forward": "→", "equilibrium": "⇌", "retro": "⇒"}
_SUB = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_SUP = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")

# Kleine Moleküle/Ionen, die als „fehlt“ benannt werden dürfen. Alles andere
# bleibt eine Elementliste — kein Raten, welcher Stoff gemeint sein könnte.
# Formel in der üblichen Schreibweise (HCl, NH3), nicht in Hill-Ordnung.
_SIMPLE = {
    "O": "H2O", "[H][H]": "H2", "O=O": "O2", "N#N": "N2", "ClCl": "Cl2",
    "BrBr": "Br2", "II": "I2", "[C-]#[O+]": "CO", "O=C=O": "CO2", "N": "NH3",
    "Cl": "HCl", "Br": "HBr", "I": "HI", "F": "HF", "S": "H2S", "O=S=O": "SO2",
    "O=S(=O)=O": "SO3", "C": "CH4", "CO": "CH3OH", "[OH-]": "OH-",
}


def element_counts(mol: Chem.Mol) -> Counts:
    """Elemente inkl. impliziter H und Gesamtladung eines Moleküls.

    Explizite H-Atome im Graphen zählen als Atome; `GetTotalNumHs()` ohne
    Nachbarn ergänzt nur die angehängten H — so zählt nichts doppelt.
    """
    counts: dict[str, int] = {}
    charge = 0
    for atom in mol.GetAtoms():
        sym = atom.GetSymbol()
        counts[sym] = counts.get(sym, 0) + 1
        hs = atom.GetTotalNumHs()
        if hs:
            counts["H"] = counts.get("H", 0) + hs
        charge += atom.GetFormalCharge()
    return counts, charge


def _hill_order(elements) -> list[str]:
    els = set(elements)
    if "C" in els:
        return ["C"] + (["H"] if "H" in els else []) + sorted(els - {"C", "H"})
    return sorted(els)


def formula(counts: Counts) -> str:
    """Summenformel in Hill-Ordnung mit Ladung, z. B. 'H2O', 'H4N+'."""
    elements, charge = counts
    text = "".join(
        f"{el}{n if n != 1 else ''}" for el in _hill_order(elements) if (n := elements[el])
    )
    if charge:
        mag = abs(charge)
        text += f"{mag if mag != 1 else ''}{'+' if charge > 0 else '-'}"
    return text


def _display(counts: Counts) -> str:
    """Unicode-Formel fürs Panel; Ladungsziffern hochgestellt, nicht tief."""
    elements, charge = counts
    plain = formula((elements, 0))
    text = plain.translate(_SUB)
    if charge:
        mag = abs(charge)
        text += (f"{mag if mag != 1 else ''}{'+' if charge > 0 else '-'}").translate(_SUP)
    return text


def _simple_table() -> dict[tuple, str]:
    table = {}
    for smi, name in _SIMPLE.items():
        elements, charge = element_counts(Chem.MolFromSmiles(smi))
        table[(tuple(sorted(elements.items())), charge)] = name
    # H⁺ direkt: RDKit warnt beim Parsen eines nackten Protons.
    table[((("H", 1),), 1)] = "H+"
    return table


_SIMPLE_TABLE: dict[tuple, str] | None = None


def _match_simple(elements: dict[str, int], charge: int) -> str | None:
    global _SIMPLE_TABLE
    if _SIMPLE_TABLE is None:
        _SIMPLE_TABLE = _simple_table()
    return _SIMPLE_TABLE.get((tuple(sorted(elements.items())), charge))


def _display_name(plain: str) -> str:
    """'H2O' → 'H₂O', 'OH-' → 'OH⁻' (Ladung hoch, Ziffern tief)."""
    body = plain.rstrip("+-")
    return body.translate(_SUB) + plain[len(body):].translate(_SUP)


def _sum(species: list[Counts]) -> Counts:
    total: dict[str, int] = {}
    charge = 0
    for elements, q in species:
        for el, n in elements.items():
            total[el] = total.get(el, 0) + n
        charge += q
    return total, charge


# --- Schritt 2: rationaler Nullraum ----------------------------------------


def _nullspace(matrix: list[list[Fraction]], ncols: int) -> list[list[Fraction]]:
    """Basis des Nullraums per Gauß-Jordan über den rationalen Zahlen."""
    rows = [row[:] for row in matrix]
    pivots: list[int] = []
    r = 0
    for c in range(ncols):
        pivot = next((i for i in range(r, len(rows)) if rows[i][c] != 0), None)
        if pivot is None:
            continue
        rows[r], rows[pivot] = rows[pivot], rows[r]
        p = rows[r][c]
        rows[r] = [v / p for v in rows[r]]
        for i in range(len(rows)):
            if i != r and rows[i][c] != 0:
                f = rows[i][c]
                rows[i] = [a - f * b for a, b in zip(rows[i], rows[r])]
        pivots.append(c)
        r += 1
        if r == len(rows):
            break
    free = [c for c in range(ncols) if c not in pivots]
    basis = []
    for fc in free:
        vec = [Fraction(0)] * ncols
        vec[fc] = Fraction(1)
        for i, pc in enumerate(pivots):
            vec[pc] = -rows[i][fc]
        basis.append(vec)
    return basis


def suggest_coefficients(
    left: list[Counts], right: list[Counts]
) -> tuple[list[int] | None, str]:
    """Kleinste ganzzahlige Koeffizienten (links, dann rechts) oder Grund.

    Spalten = Stoffe (rechts mit negativem Vorzeichen), Zeilen = Elemente
    plus Ladung. Vorschlag nur bei genau eindimensionalem Nullraum mit
    durchweg positiven Einträgen.
    """
    species = left + right
    signs = [1] * len(left) + [-1] * len(right)
    elements = sorted({el for counts, _ in species for el in counts})
    matrix = [
        [Fraction(s * counts.get(el, 0)) for (counts, _), s in zip(species, signs)]
        for el in elements
    ]
    matrix.append([Fraction(s * q) for (_, q), s in zip(species, signs)])
    basis = _nullspace(matrix, len(species))
    if not basis:
        return None, "no coefficients balance these species"
    if len(basis) > 1:
        return None, "more than one independent set of coefficients fits, so none is suggested"
    vec = basis[0]
    if any(v == 0 for v in vec):
        return None, "a species does not take part in any balanced form"
    if vec[0] < 0:
        vec = [-v for v in vec]
    if any(v < 0 for v in vec):
        return None, "balancing would need a species on the other side"
    scale = lcm(*(v.denominator for v in vec))
    ints = [int(v * scale) for v in vec]
    g = 0
    for n in ints:
        g = gcd(g, n)
    return [n // g for n in ints], ""


# --- Schritt 1 + Zusammenbau -----------------------------------------------


def _side_text(surplus: dict[str, int], charge: int) -> str:
    parts = [f"+{surplus[el]} {el}" for el in _hill_order(surplus)]
    if charge:
        parts.append(f"+{charge} charge")
    return ", ".join(parts)


def _equation(coeffs: list[int], displays: list[str], n_left: int, arrow: str) -> str:
    terms = [f"{c} {d}" if c != 1 else d for c, d in zip(coeffs, displays)]
    return f"{' + '.join(terms[:n_left])} {_ARROWS.get(arrow, '→')} {' + '.join(terms[n_left:])}"


def _scaled(species: Counts, factor: int) -> Counts:
    elements, q = species
    return {el: n * factor for el, n in elements.items()}, q * factor


_NEEDS_BALANCE = (
    "Atom economy needs a balanced equation: add the missing species or "
    "coefficients first."
)


def _subscript(text: str) -> str:
    return text.translate(str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉"))


def _reaction_mass(mol: Chem.Mol) -> float:
    # Die Bilanzformel fasst Isotope zusammen, die Molmasse nicht.
    molecular_formula = rdMolDescriptors.CalcMolFormula(
        mol, separateIsotopes=True, abbreviateHIsotopes=False
    )
    try:
        return molar_mass(molecular_formula)["mass"]
    except ValueError:
        # Für in molmass unbekannte Isotope bleibt die bisherige Rechnung.
        return Descriptors.MolWt(mol)


def atom_economy(
    left_mols: list[Chem.Mol],
    right_mols: list[Chem.Mol],
    factors: list[int],
    labels: list[str] | None = None,
    arrow: str = "forward",
    suggested: bool = False,
) -> tuple[float, str]:
    """Atomökonomie in Prozent und der Rechenweg als Satz.

    `factors` gehören zu einer ausgeglichenen Gleichung (Edukte, dann
    Produkte). Beim Retropfeil steht das Ziel links und die Vorstufen
    rechts — gerechnet wird in Syntheserichtung.
    """
    n_left = len(left_mols)
    mols = list(left_mols) + list(right_mols)
    masses = [_reaction_mass(m) for m in mols]
    formulas = [formula(element_counts(m)) for m in mols]
    # Ein Stoff ohne Beschriftung (Wasser: die Zeichnung zeigt die Formel schon) heißt im Satz
    # nach seiner Formel — sonst stand dort "Atom economy for  as the desired product".
    names = [label or _subscript(f) for label, f in zip(labels, formulas)] if labels else formulas
    left = list(zip(masses[:n_left], factors[:n_left], names[:n_left]))
    right = list(zip(masses[n_left:], factors[n_left:], names[n_left:]))
    inputs, outputs = (right, left) if arrow == "retro" else (left, right)
    t_mass, t_factor, t_name = outputs[0]
    target = t_mass * t_factor
    total = sum(m * f for m, f, _ in inputs)
    percent = round(100.0 * target / total, 1)

    def term(mass: float, factor: int) -> str:
        return f"{factor} × {mass:.2f}" if factor != 1 else f"{mass:.2f}"

    work = f"{term(t_mass, t_factor)} / "
    work += (
        f"({' + '.join(term(m, f) for m, f, _ in inputs)})" if len(inputs) > 1
        else term(inputs[0][0], inputs[0][1])
    )
    basis = " with the suggested coefficients" if suggested else ""
    note = (
        f"Atom economy for {t_name} as the desired product{basis}: "
        f"{work} = {target:.2f} / {total:.2f} g/mol = {percent:.1f} %. "
        "Counts the species of the equation only; reagents written over the "
        "arrow are not counted."
    )
    return percent, note


# Acetylreste in Estern und Amiden zählen. Die Brücke im Anhydrid
# zählt nicht als Ester, eine freie Säure ebenfalls nicht.
_ACETYL = Chem.MolFromSmarts("[CH3]C(=O)[$([OX2][#6;!$(C=O)]),$([NX3])]")
_ANHYDRIDE = Chem.MolFromSmarts("[CH3]C(=O)OC(=O)")


def _acetyl_count(mols: list[Chem.Mol], factors: list[int]) -> int:
    return sum(len(m.GetSubstructMatches(_ACETYL)) * n for m, n in zip(mols, factors))


def check_balance(
    left_mols: list[Chem.Mol],
    right_mols: list[Chem.Mol],
    arrow: str = "forward",
    coefficients: list[int] | None = None,
    labels: list[str] | None = None,
) -> ReactionBalance | None:
    """Bilanz links gegen rechts; None, wenn sie sich nicht prüfen lässt
    (eine Seite leer, Platzhalteratome wie R/*).

    `coefficients` (Edukte, dann Produkte) sind die gezeichneten Koeffizienten;
    ohne sie zählt jeder Stoff einfach. Der Vorschlag rechnet immer ab den
    reinen Stoffen, ist also ein absoluter Koeffizientensatz."""
    if not left_mols or not right_mols:
        return None
    mols = list(left_mols) + list(right_mols)
    if any(a.GetAtomicNum() == 0 for m in mols for a in m.GetAtoms()):
        return None

    left = [element_counts(m) for m in left_mols]
    right = [element_counts(m) for m in right_mols]
    formulas = [formula(c) for c in left + right]
    displays = [_display(c) for c in left + right]

    factors = coefficients or [1] * (len(left) + len(right))
    l_el, l_q = _sum([_scaled(c, f) for c, f in zip(left, factors)])
    r_el, r_q = _sum([_scaled(c, f) for c, f in zip(right, factors[len(left) :])])
    difference = {
        el: r_el.get(el, 0) - l_el.get(el, 0)
        for el in _hill_order(set(l_el) | set(r_el))
        if r_el.get(el, 0) != l_el.get(el, 0)
    }
    charge_diff = r_q - l_q

    if not difference and charge_diff == 0:
        economy, economy_note = atom_economy(
            left_mols, right_mols, factors, labels, arrow
        )
        return ReactionBalance(
            balanced=True,
            difference={},
            chargeDifference=0,
            formulas=formulas,
            note="Balanced as drawn: atoms and charge agree on both sides.",
            atomEconomy=economy,
            atomEconomyNote=economy_note,
        )

    # Überschuss je Seite: was links mehr steht, fehlt rechts (und umgekehrt).
    left_more = {el: -d for el, d in difference.items() if d < 0}
    right_more = {el: d for el, d in difference.items() if d > 0}
    simple = None
    if left_more and not right_more:
        simple = ("right", _match_simple(left_more, -charge_diff))
    elif right_more and not left_more:
        simple = ("left", _match_simple(right_more, charge_diff))

    if simple and simple[1]:
        side, name = simple
        summary = f"{side} side lacks {_display_name(name)}"
        plain_diff = f"{side} side lacks {name}"
    else:
        pieces = []
        lt = _side_text(left_more, max(-charge_diff, 0))
        rt = _side_text(right_more, max(charge_diff, 0))
        if lt:
            pieces.append(f"left: {lt}")
        if rt:
            pieces.append(f"right: {rt}")
        summary = plain_diff = "; ".join(pieces)

    coeffs, reason = suggest_coefficients(left, right)
    # Beim Acetylieren kann ein fehlendes Nebenprodukt formal wegbilanziert
    # werden. Nur die Differenz benennen, keine Struktur aus der Formel raten.
    if (coeffs and not right_more and not charge_diff and left_more == {"C": 2, "H": 4, "O": 2}
            and "C2H4O2" not in formulas[len(left):]
            and any(m.HasSubstructMatch(_ANHYDRIDE) for m in left_mols)
            and _acetyl_count(right_mols, factors[len(left):]) > _acetyl_count(left_mols, factors)):
        coeffs, reason = None, "check for a missing coproduct with formula C2H4O2"
    if coeffs:
        suggested = _equation(coeffs, displays, len(left), arrow)
        plain_eq = _equation(coeffs, formulas, len(left), arrow)
        note = (
            f"Not balanced as drawn ({plain_diff}). Suggested coefficients, "
            f"not drawn: {plain_eq}."
        )
        economy, economy_note = atom_economy(
            left_mols, right_mols, coeffs, labels, arrow, suggested=True
        )
    else:
        suggested = ""
        note = f"Not balanced as drawn ({plain_diff}); {reason}."
        economy, economy_note = None, _NEEDS_BALANCE

    return ReactionBalance(
        balanced=False,
        difference=difference,
        chargeDifference=charge_diff,
        suggestedCoefficients=coeffs,
        formulas=formulas,
        summary=summary,
        suggestedEquation=suggested,
        note=note,
        atomEconomy=economy,
        atomEconomyNote=economy_note,
    )
