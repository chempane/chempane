"""Größendeckel für das gehostete generate_molecule (11.12.2026).

Claude Desktop zeigt kein Panel mehr, sobald ein Werkzeugergebnis rund 150.000 Zeichen
überschreitet, und das Ergebnis reist zweimal: als structuredContent und als JSON im
Textblock. Der Textblock muss die volle Nutzlast tragen — eine Desktop-Fassung reichte
structuredContent nicht ans Panel weiter (ui/src/utils/toolData.js). Gehostet gibt es kein
load_panel_part (kein Sitzungszustand), also muss ein Stück reichen.

Gemessen (11.12.2026, beide Kopien zusammen): Aspirin 23.500, Atorvastatin mit All H 157.000,
Vancomycin 206.000, 200 Schweratome bis 454.000, mit All H bis 1.077.000. Davon sind 70–90 %
SVG, und darin wiederum über die Hälfte der immer gleiche `style`-Text jedes Pfads.

Deshalb zuerst verlustfrei (`compact_svg`, gerundete Atomkoordinaten, kompakter Textblock),
dann stufenweise und sichtbar (`molecule_rungs`): die Skelettformel hinter einer angeforderten
Ansicht holt das Panel beim Klick auf 2D nach, dann fehlen die Atomlisten (Bild vollständig,
ohne Hover und Gruppenmarkierung), dann zeigt das Panel statt einer zu großen Ansicht die
Skelettformel, zuletzt lehnt das Werkzeug mit einer Meldung ab. Nie still gekürzt.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal

from mcp.types import CallToolResult, TextContent

# Hinweise für Panel und Modell (Feld `message`, Englisch: Nutzertext).
ATOMS_LEFT_OUT = (
    "This structure is too large for the interactive drawing here: the picture is complete, "
    "but hovering atoms and marking functional groups in it are off."
)
VIEW_TOO_LARGE = (
    "The {view} drawing of this structure is too large to show here ({size:,} characters); "
    "the skeletal formula is shown instead."
)
PREVIEWS_LEFT_OUT = (
    "Previews are left out because {count} pictures would be too large for one answer; "
    "the panel lists the isomers by descriptor and SMILES."
)
REFUSED = (
    "This structure is too large to draw here ({size:,} characters; the limit is {limit:,}). "
    "Try a smaller molecule or another view, or install chempane locally, which has no such limit."
)
_VIEW_LABELS = {"all_h": "All H", "fischer": "Fischer", "haworth": "Haworth", "chair": "chair"}

# --- Verlustfrei: SVG -------------------------------------------------------------------------

# Vererbte Darstellungseigenschaften (SVG 1.1, Property-Index „Inherited: yes“): nur sie dürfen
# vom Pfad auf eine umschließende Gruppe wandern. Alles andere (opacity, transform …) bleibt am Pfad.
_INHERITED = frozenset({
    "fill", "fill-rule", "fill-opacity", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin",
    "stroke-miterlimit", "stroke-opacity", "stroke-dasharray", "stroke-dashoffset",
})
# Anfangswerte, die RDKit ausdrücklich schreibt. Auf der Gruppe dürfen sie fehlen: kein Vorfahr im
# Panel setzt diese Eigenschaften (ui/src/styles), der Pfad erbt also den Anfangswert.
_INITIAL = {"stroke-linecap": "butt", "stroke-linejoin": "miter", "stroke-opacity": "1", "fill-opacity": "1"}
_PATH = re.compile(r"<path\b([^>]*?)\s*/>")
_ATTR = re.compile(r"""([\w:-]+)\s*=\s*(?:'([^']*)'|"([^"]*)")""")
_D_TOKEN = re.compile(r"[A-Za-z]|-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _number(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    if text.startswith("0."):
        text = text[1:]
    elif text.startswith("-0."):
        text = "-" + text[2:]
    return "0" if text in ("", "-0") else text


# Zahlen je Segment der absoluten Befehle, die RDKit schreibt.
_ARITY = {"M": 2, "L": 2, "Q": 4, "C": 6, "Z": 0}


def _minify_d(d: str) -> str:
    """Pfaddaten in relativen Koordinaten, ohne Füllzeichen und ohne wiederholten Befehl.

    Die Differenzen werden dezimal gerechnet: aus Zahlen mit einer Nachkommastelle werden
    wieder Zahlen mit einer, die Punkte bleiben exakt dieselben. Nur das erste M bleibt absolut.
    Implizite Wiederholung nach SVG: nach M folgt L, nach m folgt l. Enthält der Pfad etwas
    anderes als M, L, Q, C, Z (absolut) oder passt die Zerlegung nicht, bleibt er unverändert.
    """
    tokens = _D_TOKEN.findall(d)
    if "".join(tokens) != re.sub(r"[\s,]+", "", d):
        return d
    segments: list[tuple[str, list[Decimal]]] = []
    for tok in tokens:
        if tok.isalpha():
            if tok not in _ARITY:
                return d
            segments.append((tok, []))
        elif not segments:
            return d
        else:
            segments[-1][1].append(Decimal(tok))
    out: list[str] = []
    implicit = ""  # Befehl, den SVG für ein weiteres Zahlenpaar annimmt
    x = y = start_x = start_y = Decimal(0)
    first = True
    for cmd, numbers in segments:
        arity = _ARITY[cmd]
        if arity == 0:
            out.append("z")
            x, y = start_x, start_y
            implicit = ""
            continue
        if not numbers or len(numbers) % arity:
            return d
        for i in range(0, len(numbers), arity):
            seg = numbers[i:i + arity]
            this = cmd if i == 0 else ("L" if cmd == "M" else cmd)
            if first:
                values, written = seg, this
            else:
                values = [v - (x if k % 2 == 0 else y) for k, v in enumerate(seg)]
                written = this.lower()
            if written != implicit:
                out.append(written)
                gap = False
            else:
                gap = True
            for value in values:
                text = _number(value)
                if gap and not text.startswith("-"):
                    out.append(" ")
                out.append(text)
                gap = True
            x, y = seg[-2], seg[-1]
            if this == "M":
                start_x, start_y = x, y
                implicit = "L" if written == "M" else "l"
            else:
                implicit = written
            first = False
    return "".join(out)


def _style_parts(style: str) -> dict[str, str] | None:
    parts: dict[str, str] = {}
    for decl in style.split(";"):
        if not decl.strip():
            continue
        if ":" not in decl:
            return None
        key, value = (x.strip() for x in decl.split(":", 1))
        if key not in _INHERITED:
            return None
        parts[key] = value
    return parts


def _shared_key(attrs: dict[str, str]) -> str | None:
    """Der Teil eines Pfads, der auf eine Gruppe wandern darf (Stil + Füllattribute), als Text.

    None: der Pfad trägt etwas, das nicht vererbt wird — er bleibt wie er ist.
    """
    shared: dict[str, str] = {}
    for key, value in attrs.items():
        if key in ("d", "class"):
            continue
        if key == "style":
            parts = _style_parts(value)
            if parts is None:
                return None
            shared |= parts
        elif key in _INHERITED:
            shared[key] = value
        else:
            return None
    if shared.get("fill") == "none":
        shared.pop("fill-rule", None)  # ohne Füllung wirkungslos
    shared = {k: v for k, v in shared.items() if _INITIAL.get(k) != v}
    return ";".join(f"{k}:{v}" for k, v in shared.items())


def compact_svg(svg: str) -> str:
    """Dieselbe Zeichnung in weniger Zeichen.

    - Zeilenumbrüche und Einrückung zwischen und in Tags fallen weg, Pfaddaten werden knapp.
    - Aufeinanderfolgende Pfade mit gleichem Stil teilen eine Gruppe `<g style=…>`; der Stil
      verliert die ausdrücklich geschriebenen Anfangswerte. Die Malreihenfolge bleibt.
    - Die Klassen `bond-N atom-N` entfallen: das Panel liest sie nicht (Hover und Markierung
      gehen über die Atomliste, ui/src/components/StructureCanvas.jsx).
    Der Kopfkommentar bleibt — dort setzt der Export eine Markierung ein (markedSvg.js).
    """
    if not svg:
        return svg
    svg = re.sub(r">\s+<", "><", svg.strip())
    svg = re.sub(r"\s*\n\s*", " ", svg)
    out: list[str] = []
    pos = 0
    group: str | None = None  # Schlüssel der offenen Gruppe
    pending: list[str] = []  # Pfade der offenen Gruppe

    def close() -> None:
        nonlocal group
        if group is None:
            return
        if len(pending) == 1 and group:
            out.append(f"<path {pending[0][6:-2]} style='{group}'/>")
        elif group:
            out.append(f"<g style='{group}'>{''.join(pending)}</g>")
        else:
            out.extend(pending)
        pending.clear()
        group = None

    for match in _PATH.finditer(svg):
        between = svg[pos:match.start()]
        pos = match.end()
        attrs = {m.group(1): m.group(2) if m.group(2) is not None else m.group(3)
                 for m in _ATTR.finditer(match.group(1))}
        key = _shared_key(attrs) if "d" in attrs else None
        if between or key is None or key != group:
            close()
            out.append(between)
        if key is None:
            out.append(match.group(0))
            continue
        group = key
        pending.append(f"<path d='{_minify_d(attrs['d'])}'/>")
    close()
    out.append(svg[pos:])
    return "".join(out)


def _round_atoms(atoms: list[dict]) -> list[dict]:
    """Atomkoordinaten auf ein Zehntel: so genau wie die Zeichnung selbst (RDKit schreibt eine Stelle)."""
    return [{**a, "x": round(a["x"], 1), "y": round(a["y"], 1)} for a in atoms]


def _lossless(data: dict) -> dict:
    full = dict(data)
    for key in ("svg", "viewSvg"):
        full[key] = compact_svg(data.get(key) or "")
    for key in ("atoms", "viewAtoms"):
        full[key] = _round_atoms(data.get(key) or [])
    if data.get("candidates"):
        full["candidates"] = [{**c, "svg": compact_svg(c.get("svg") or "")} for c in data["candidates"]]
    return full


# --- Leitung ----------------------------------------------------------------------------------


def _compact_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def to_result(data: dict) -> CallToolResult:
    """Beide Kopien gleich: structuredContent und dieselbe Nutzlast als kompaktes JSON im Text."""
    return CallToolResult(content=[TextContent(type="text", text=_compact_json(data))], structured_content=data)


def wire_size(data: dict) -> int:
    """Länge des ganzen Ergebnisses als ASCII-maskiertes JSON — die längste Form, die ein Host
    wählen kann (wie tests/test_result_size.py)."""
    result = to_result(data)
    return len(json.dumps(result.model_dump(mode="json", by_alias=True, exclude_none=True)))


# --- Stufen -----------------------------------------------------------------------------------


def _with_note(data: dict, note: str) -> dict:
    message = data.get("message") or ""
    return {**data, "message": f"{message} {note}".strip()}


def molecule_rungs(data: dict):
    """Die Fassungen eines Ergebnisses, von voll bis knapp; die erste, die passt, geht hinaus."""
    full = _lossless(data)
    yield full
    candidates = full.get("candidates") or []
    if any(c.get("svg") for c in candidates):
        # Stereo- und Isomerenauswahl: Bilder alle oder keins — die Isomere selbst immer.
        yield _with_note(
            {**full, "candidates": [{**c, "svg": ""} for c in candidates]},
            PREVIEWS_LEFT_OUT.format(count=len(candidates)),
        )
        return
    view = full.get("initialView") or ""
    if view and full.get("viewSvg"):
        # Die Skelettformel holt das Panel beim Klick auf 2D über viewRequest nach: nichts fehlt.
        if full.get("svg"):
            yield {**full, "svg": "", "atoms": []}
        if full.get("viewAtoms"):
            yield _with_note({**full, "svg": "", "atoms": [], "viewAtoms": []}, ATOMS_LEFT_OUT)
        skeletal = _with_note(
            {**full, "initialView": "", "viewSvg": "", "viewAtoms": []},
            VIEW_TOO_LARGE.format(view=_VIEW_LABELS.get(view, view), size=wire_size(full)),
        )
        yield skeletal
        if skeletal.get("atoms"):
            yield _with_note({**skeletal, "atoms": []}, ATOMS_LEFT_OUT)
        return
    if full.get("atoms"):
        yield _with_note({**full, "atoms": []}, ATOMS_LEFT_OUT)


def fit_molecule(data: dict, limit: int) -> dict:
    """Die vollständigste Fassung unter `limit` Zeichen; passt keine, eine Ablehnung (ValueError)."""
    size = 0
    for rung in molecule_rungs(data):
        size = wire_size(rung)
        if size <= limit:
            return rung
    raise ValueError(REFUSED.format(size=wire_size(_lossless(data)), limit=limit))
