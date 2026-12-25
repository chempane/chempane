"""Bestellte Markierung einer Teilstruktur für generate_molecule(highlight=…).

Reihenfolge der Deutung: (a) Name einer erkannten funktionellen Gruppe (die
englischen Chip-Namen des Panels, Groß-/Kleinschreibung egal), (b) feste
Schlüsselwörter, die aus der Struktur folgen, (c) ein SMARTS-Muster. Ein
bekannter Name oder ein Schlüsselwort ohne Treffer ist ein Fehler, kein
SMARTS-Versuch — nie eine stille Zeichnung ohne Markierung.

Die Gruppen kommen unverändert aus `extract_functional_groups`, samt ihrer
Verdeckung (der Ether im Ester ist keiner): Chip und Markierung stimmen überein.
"""

from __future__ import annotations

from rdkit import Chem, rdBase

from chempane.svg_renderer import GROUP_NAMES_EN, extract_functional_groups

# Farbe für Schlüsselwörter ohne eigene Farbe und für SMARTS: der Akzent des Panels (helles Thema).
HIGHLIGHT_COLOR = "#23796d"
# Der Glow im Panel liegt mit 55 % Deckkraft auf dem Hintergrund (styles.css .group-glow);
# die Datei mischt dieselbe Farbe mit Weiß, damit Bild und Panel gleich aussehen.
_GLOW_OPACITY = 0.55

KEYWORDS = ("stereocenters", "sp3", "sp2", "sp", "heteroatoms", "rings")
_KEYWORD_ALIASES = {
    "stereocenter": "stereocenters",
    "stereocentre": "stereocenters",
    "stereocentres": "stereocenters",
    "sp³": "sp3",
    "sp²": "sp2",
    "heteroatom": "heteroatoms",
    "ring": "rings",
}
_HYB_NAMES = {"sp3": "sp³", "sp2": "sp²", "sp": "sp"}
_KEYWORD_LABELS = {
    "stereocenters": "Stereocenters",
    "heteroatoms": "Heteroatoms",
    "rings": "Rings",
    "sp3": "sp³ atoms",
    "sp2": "sp² atoms",
    "sp": "sp atoms",
}


def file_color(hex_color: str) -> str:
    """Panelfarbe → Dateifarbe: wie der Glow mit 55 % Deckkraft auf Weiß."""
    rgb = [int(hex_color[i : i + 2], 16) for i in (1, 3, 5)]
    mixed = [round(_GLOW_OPACITY * c + (1 - _GLOW_OPACITY) * 255) for c in rgb]
    return "#" + "".join(f"{c:02x}" for c in mixed)


def _norm(text: str) -> str:
    return " ".join(text.strip().lower().split())


def _group_key(word: str) -> str | None:
    """Servername der Gruppe zu einem englischen (oder deutschen) Namen, sonst None."""
    candidates = {word, word.removesuffix(" group"), word.removesuffix("s"), word.removesuffix(" groups")}
    for server_name, english in GROUP_NAMES_EN.items():
        if _norm(english) in candidates or _norm(server_name) in candidates:
            return server_name
    return None


def _keyword(word: str) -> str | None:
    word = _KEYWORD_ALIASES.get(word, word)
    return word if word in KEYWORDS else None


def _keyword_atoms(mol: Chem.Mol, keyword: str) -> tuple[list[int], int]:
    """(Atomindizes, Zahl der Treffer) eines Schlüsselworts."""
    if keyword == "stereocenters":
        # Dieselbe Definition wie descriptors["stereocenters"]: festgelegt oder offen.
        centers = Chem.FindMolChiralCenters(mol, includeUnassigned=True, useLegacyImplementation=False)
        atoms = sorted(idx for idx, _ in centers)
        return atoms, len(atoms)
    if keyword == "heteroatoms":
        atoms = [a.GetIdx() for a in mol.GetAtoms() if a.GetAtomicNum() not in (1, 6)]
        return atoms, len(atoms)
    if keyword == "rings":
        rings = mol.GetRingInfo().AtomRings()
        return sorted({i for ring in rings for i in ring}), len(rings)
    from chempane.hybridization import hybridization_groups

    name = _HYB_NAMES[keyword]
    group = next((g for g in hybridization_groups(mol) if g["name"] == name), None)
    atoms = group["atomIndices"] if group else []
    return atoms, len(atoms)


def _keyword_color(keyword: str) -> str:
    if keyword in _HYB_NAMES:
        from chempane.hybridization import _COLORS

        return _COLORS[_HYB_NAMES[keyword]].lower()
    return HIGHLIGHT_COLOR


def _choices(groups: list[dict]) -> str:
    names = ", ".join(GROUP_NAMES_EN.get(g["name"], g["name"]) for g in groups) or "none"
    return (
        f"Functional groups in this molecule: {names}. "
        f"Keywords: {', '.join(KEYWORDS)}. Or pass a SMARTS pattern."
    )


def find_highlight(mol: Chem.Mol, text: str) -> dict:
    """{kind, label, group, atomIndices, count, color} für `text`, sonst ValueError mit Auswahl."""
    word = _norm(text)
    groups = extract_functional_groups(mol)

    group_key = _group_key(word)
    if group_key is not None:
        found = next((g for g in groups if g["name"] == group_key), None)
        if group_key == "Alkene":
            # Der Oberbegriff umfasst auch die konjugierten Doppelbindungen.
            alkenes = [g for g in groups if g["name"].startswith("Alkene")]
            if len(alkenes) == 1:
                found = alkenes[0]
                group_key = found["name"]
            elif alkenes:
                return {
                    "kind": "group", "label": "Alkene", "group": "",
                    "atomIndices": sorted({a for g in alkenes for a in g["atomIndices"]}),
                    "count": sum(g["count"] for g in alkenes), "color": alkenes[0]["color"],
                }
        label = GROUP_NAMES_EN[group_key]
        if found is None:
            raise ValueError(f"highlight: this molecule has no {label.lower()} group. {_choices(groups)}")
        return {
            "kind": "group",
            "label": label,
            "group": group_key,
            "atomIndices": list(found["atomIndices"]),
            "count": found["count"],
            "color": found["color"],
        }

    keyword = _keyword(word)
    if keyword is not None:
        atoms, count = _keyword_atoms(mol, keyword)
        if not atoms:
            raise ValueError(f"highlight: this molecule has no {keyword}. {_choices(groups)}")
        return {
            "kind": "keyword",
            "label": _KEYWORD_LABELS[keyword],
            "group": "",
            "atomIndices": atoms,
            "count": count,
            "color": _keyword_color(keyword),
        }

    pattern_text = text.strip()
    with rdBase.BlockLogs():  # ein Wort, das kein SMARTS ist, gehört nicht ins Log
        pattern = Chem.MolFromSmarts(pattern_text) if pattern_text else None
    if pattern is None:
        raise ValueError(f"highlight: {text.strip()!r} is not a known group, keyword or SMARTS. {_choices(groups)}")
    matches = mol.GetSubstructMatches(pattern)
    if not matches:
        raise ValueError(f"highlight: the SMARTS {pattern_text!r} matches nothing in this molecule. {_choices(groups)}")
    return {
        "kind": "smarts",
        "label": f"SMARTS {pattern_text}",
        "group": "",
        "atomIndices": sorted({i for match in matches for i in match}),
        "count": len(matches),
        "color": HIGHLIGHT_COLOR,
    }
