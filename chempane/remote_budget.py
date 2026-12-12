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
import struct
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
# Klassen, die das Panel liest; alle anderen (RDKit: bond-N, atom-N, CIP_Code, note) entfallen.
_KEPT_CLASSES = frozenset({"arrow"})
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


def _f32(value: float) -> float:
    """Auf einfache Genauigkeit gerundet. Summe und Produkt zweier f32-Werte, in double gerechnet
    und dann gerundet, sind genau das f32-Ergebnis (double hat mehr als 2·24+2 Bit)."""
    return struct.unpack("f", struct.pack("f", value))[0]


def _browser_number(text: str) -> float:
    """Die Zahl, die Chromium aus dem Text einer Pfadangabe liest — Ziffer für Ziffer in float
    (Blink, svg_parser_utilities.cc, GenericParseNumber<float>): ganzzahliger Teil von rechts,
    Nachkommastellen mit frac *= 0.1f. Exponenten schreibt RDKit nicht; dann gilt kein Ergebnis."""
    sign = -1.0 if text.startswith("-") else 1.0
    whole, _, frac_digits = text.lstrip("+-").partition(".")
    integer, multiplier = 0.0, 1.0
    for digit in reversed(whole):
        integer = _f32(integer + _f32(multiplier * int(digit)))
        multiplier = _f32(multiplier * 10)
    decimal, frac, tenth = 0.0, 1.0, _f32(0.1)
    for digit in frac_digits:
        frac = _f32(frac * tenth)
        decimal = _f32(decimal + _f32(int(digit) * frac))
    return _f32(_f32(integer + decimal) * sign)


def _minify_d(d: str) -> str:
    """Pfaddaten ohne Füllzeichen und ohne wiederholten Befehl, wo es geht in relativen Koordinaten.

    Relativ nur, wenn der Browser denselben Punkt erhält (11.12.2026): Chromium liest die Zahlen
    in float und addiert einen relativen Schritt in float zum aktuellen Punkt. Ein Schritt, dessen
    Summe auch nur um eine Stelle vom absoluten Wert abweicht, verschiebt eine Kante um einen
    Bruchteil eines Pixels, und die Kantenglättung weicht ab (gemessen mit nur relativen Schritten:
    51 Pixel bei einer Zeichnung mit Kürzeln, 9 bei Atorvastatin All H). Solche Segmente bleiben
    absolut; ui/src/utils/darkMode.e2e.mjs vergleicht roh und kompakt pixelweise.
    Die Zahlen selbst werden dezimal gerechnet, ohne führende Null und ohne „.0“.
    Implizite Wiederholung nach SVG: nach M folgt L, nach m folgt l. Enthält der Pfad etwas
    anderes als M, L, Q, C, Z (absolut) oder passt die Zerlegung nicht, bleibt er unverändert.
    """
    tokens = _D_TOKEN.findall(d)
    if "".join(tokens) != re.sub(r"[\s,]+", "", d) or any("e" in t.lower() for t in tokens if not t.isalpha()):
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
    x = y = start_x = start_y = Decimal(0)  # aktueller Punkt, dezimal
    fx = fy = start_fx = start_fy = 0.0  # derselbe Punkt, wie der Browser ihn hält
    first = True
    for cmd, numbers in segments:
        arity = _ARITY[cmd]
        if arity == 0:
            out.append("z" if implicit.islower() else "Z")
            x, y, fx, fy = start_x, start_y, start_fx, start_fy
            implicit = ""
            continue
        if not numbers or len(numbers) % arity:
            return d
        for i in range(0, len(numbers), arity):
            seg = numbers[i:i + arity]
            this = cmd if i == 0 else ("L" if cmd == "M" else cmd)
            absolute = [_number(v) for v in seg]
            target = [_browser_number(t) for t in absolute]
            texts, written = absolute, this
            if not first:
                relative = [_number(v - (x if k % 2 == 0 else y)) for k, v in enumerate(seg)]
                reached = [_f32((fx if k % 2 == 0 else fy) + _browser_number(t)) for k, t in enumerate(relative)]
                if reached == target and len("".join(relative)) <= len("".join(absolute)):
                    texts, written = relative, this.lower()
            gap = written == implicit
            if not gap:
                out.append(written)
            for text in texts:
                # Ohne Trenner geht es nur vor einem Minus oder vor ".5" nach einer Zahl mit Punkt.
                if gap and not (text.startswith("-") or (text.startswith(".") and "." in out[-1])):
                    out.append(" ")
                out.append(text)
                gap = True
            x, y, fx, fy = seg[-2], seg[-1], target[-2], target[-1]
            if this == "M":
                start_x, start_y, start_fx, start_fy = x, y, fx, fy
                implicit = "l" if written == "m" else "L"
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


def _shared_parts(attrs: dict[str, str]) -> tuple[dict[str, str], dict[str, str]] | None:
    """Was von einem Pfad auf eine Gruppe wandern darf: (style-Teile, Darstellungsattribute).

    Die Form bleibt (11.12.2026): was im style stand, steht im style der Gruppe, ein
    Darstellungsattribut bleibt Attribut. Das Panel färbt im Dunkelmodus nach genau dieser Form
    um (ui/src/styles.css: `style*="stroke:#…"` für Bindungen, `fill="#…"` für Atomsymbole,
    `:is(path, g)` — die Gruppe gibt die neue Farbe an ihre Pfade weiter).
    None: der Pfad trägt etwas, das nicht vererbt wird — er bleibt wie er ist.
    """
    style: dict[str, str] = {}
    plain: dict[str, str] = {}
    for key, value in attrs.items():
        if key in ("d", "class"):
            continue
        if key == "style":
            parts = _style_parts(value)
            if parts is None:
                return None
            style |= parts
        elif key in _INHERITED:
            plain[key] = value
        else:
            return None
    if style.get("fill", plain.get("fill")) == "none":
        style.pop("fill-rule", None)  # ohne Füllung wirkungslos
        plain.pop("fill-rule", None)
    style = {k: v for k, v in style.items() if _INITIAL.get(k) != v}
    plain = {k: v for k, v in plain.items() if _INITIAL.get(k) != v}
    return style, plain


def _attr_text(style: dict[str, str], plain: dict[str, str]) -> str:
    text = f" style='{';'.join(f'{k}:{v}' for k, v in style.items())}'" if style else ""
    return text + "".join(f" {k}='{v}'" for k, v in plain.items())


def _split_colour(style: dict[str, str], plain: dict[str, str]) -> tuple[str, str]:
    """(Grundstil, Farbe) als Attributtext: Farbe = stroke/fill mit einem #-Wert, in ihrer Form."""
    def colour(k: str, v: str) -> bool:
        return k in ("stroke", "fill") and v.startswith("#")

    base = _attr_text({k: v for k, v in style.items() if not colour(k, v)},
                      {k: v for k, v in plain.items() if not colour(k, v)})
    tint = _attr_text({k: v for k, v in style.items() if colour(k, v)},
                      {k: v for k, v in plain.items() if colour(k, v)})
    return base, tint


def compact_svg(svg: str) -> str:
    """Dieselbe Zeichnung in weniger Zeichen.

    - Zeilenumbrüche und Einrückung zwischen und in Tags fallen weg, Pfaddaten werden knapp
      (absolute Koordinaten, siehe `_minify_d`).
    - Aufeinanderfolgende Pfade teilen ihren Stil über Gruppen, in derselben Form wie am Pfad
      (style bleibt style, Attribut bleibt Attribut — daran hängt die Umfärbung im Dunkelmodus):
      gleicher Grundstil (Breite, Füllregel …) auf einer äußeren Gruppe, gleiche Farbe darin auf
      einer inneren Gruppe oder am einzelnen Pfad. Der Stil verliert die ausdrücklich
      geschriebenen Anfangswerte. Die Malreihenfolge bleibt.
    - Die Klassen `bond-N atom-N` entfallen: das Panel liest sie nicht (Hover und Markierung
      gehen über die Atomliste, ui/src/components/StructureCanvas.jsx). Ein Pfad mit der
      Klasse `arrow` bleibt unverändert.
    Der Kopfkommentar bleibt — dort setzt der Export eine Markierung ein (markedSvg.js).
    """
    if not svg:
        return svg
    svg = re.sub(r">\s+<", "><", svg.strip())
    svg = re.sub(r"\s*\n\s*", " ", svg)
    out: list[str] = []
    pos = 0
    run_base: str | None = None  # Grundstil der offenen Folge
    run: list[tuple[str, str, str]] = []  # (Farbe, ganzer Stil, Pfad ohne Stil) der offenen Folge

    def close() -> None:
        nonlocal run_base
        if run_base is None:
            return
        tints: list[tuple[str, str, list[str]]] = []  # Teilfolgen gleicher Farbe
        for tint, full, path in run:
            if tints and tints[-1][0] == tint:
                tints[-1][2].append(path)
            else:
                tints.append((tint, full, [path]))

        def emit(attrs: str, paths: list[str]) -> str:
            if not attrs:
                return "".join(paths)
            if len(paths) == 1:
                return f"{paths[0][:-2]}{attrs}/>"
            return f"<g{attrs}>{''.join(paths)}</g>"

        if len(tints) == 1:
            out.append(emit(tints[0][1], tints[0][2]))
        else:
            out.append(emit(run_base, [emit(tint, paths) for tint, _, paths in tints]))
        run.clear()
        run_base = None

    for match in _PATH.finditer(svg):
        between = svg[pos:match.start()]
        pos = match.end()
        attrs = {m.group(1): m.group(2) if m.group(2) is not None else m.group(3)
                 for m in _ATTR.finditer(match.group(1))}
        # `arrow` liest das Panel (Übungsmodus des Mechanismus, ui/src/utils/mechanismPractice.js):
        # so ein Pfad bleibt, wie er ist.
        eigene_klasse = not _KEPT_CLASSES.isdisjoint(attrs.get("class", "").split())
        parts = _shared_parts(attrs) if "d" in attrs and not eigene_klasse else None
        base, tint = _split_colour(*parts) if parts is not None else ("", "")
        if between or parts is None or base != run_base:
            close()
            out.append(between)
        if parts is None:
            out.append(match.group(0))
            continue
        run_base = base
        run.append((tint, _attr_text(*parts), f"<path d='{_minify_d(attrs['d'])}'/>"))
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
