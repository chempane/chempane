"""Serverseitiges Struktur-Rendering als PNG/SVG-Dateien — der Primärpfad.

Seit der ChemDraw-Entkopplung (2026-06-09) sind PNG und SVG die primären
Artefakte der generate_*-Tools; CDXML ist ein optionales Zusatzformat.
PNG kommt aus RDKits Cairo-Backend (im PyPI-Wheel enthalten), SVG aus
MolDraw2DSVG — beides offline, ohne ChemDraw, ohne neue Dependencies.

Abgrenzung zu svg_renderer.py: dort entstehen UI-Vorschau-SVGs (ViewBox-
Cropping, fill_container, Atom-Highlights). Hier entstehen eigenständige
*Dateien* mit fester Größe und Legende (Name unter der Struktur) —
druckfertig fürs Protokoll.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from rdkit import Chem, RDConfig
from rdkit.Chem.Draw import rdMolDraw2D
from rdkit.Geometry import Point2D, Point3D

from chempane import comparison_points, plot_points
from chempane.generator import coordination_drawing
from chempane.render_style import apply_style, get_style
from chempane.svg_renderer import BOND_LINE_WIDTH

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

# 1000x800 px ≈ 8,5 cm Bildbreite bei 300 dpi — druckfertig für Protokolle.
MOL_PNG_SIZE = (1000, 800)
MOL_SVG_SIZE = (500, 400)
# Reaktionen sind breit (Edukte + Pfeil + Produkte).
RXN_PNG_SIZE = (1600, 480)
RXN_SVG_SIZE = (900, 270)

# Reaktions-Layout in Mol-Koordinaten (RDKit-Bondlänge ≈ 1.5 Einheiten).
# Atomlabels (OH, H2O) werden um die Atom-KOORDINATE herum gezeichnet und
# ragen darüber hinaus — LABEL_PAD reserviert diesen Überhang, damit '+'
# und Pfeil nie mit Labels kollidieren (RDKits DrawReaction tat genau das).
LABEL_PAD = 0.9
PLUS_GAP = 1.2
# Platz für einen Koeffizienten („2“) vor dem Molekül, Mol-Einheiten.
COEF_GAP = 0.8
ARROW_LENGTH = 4.0
ARROW_PAD = 0.9
# Texthöhe der Conditions-Zeile in Mol-Koordinaten (Atomlabels sind ~0.7).
CONDITIONS_FONT = 0.55

# Pfeiltypen (Etappe 3). "forward" ist der bisherige Pfeil und bleibt
# bytegleich; die beiden anderen sind Opt-in.
ARROW_TYPES = ("forward", "equilibrium", "retro")
# Vorwärtspfeil: RDKit DrawArrow mit frac=0.12, Winkel 30° — halbe Kopfbreite.
_HEAD_FRAC = 0.12
_TAN30 = 0.5773502691896257
# Abstand der Bedingungs-Grundlinie über der Pfeilachse beim Vorwärtspfeil
# (Mol-Koordinaten). Andere Pfeile ragen höher und schieben den Text mit.
_ABOVE_BASELINE = 0.35
_LINE_SPACING = 1.25


def _check_arrow(arrow: str) -> None:
    if arrow not in ARROW_TYPES:
        raise ValueError(
            f"Unknown arrow {arrow!r}; use one of {', '.join(ARROW_TYPES)}."
        )


def _arrow_extent(arrow: str, arrow_length: float) -> float:
    """Wie weit der Pfeil über/unter seine Achse ragt (Mol-Koordinaten)."""
    f = arrow_length / ARROW_LENGTH
    if arrow == "equilibrium":
        return 0.15 * f + _HEAD_FRAC * arrow_length * _TAN30
    if arrow == "retro":
        return 0.3 * f
    return _HEAD_FRAC * arrow_length * _TAN30


def _draw_arrow_glyph(drawer, tail, head, arrow: str, arrow_length: float) -> None:
    """Zeichnet den Pfeil in Mol-Koordinaten — PNG und SVG gehen durch
    dieselben Aufrufe, die Parität bleibt also ohne Backend-Sonderwege.

    equilibrium (⇌): oberer Schaft nach rechts mit Halbspitze oben, unterer
    nach links mit Halbspitze unten. retro (⇒): Doppelschaft mit offener
    Winkelspitze, die Schäfte enden auf den Spitzenschenkeln.
    """
    (tx, ty), (hx, hy) = tail, head
    if arrow == "forward":
        drawer.DrawArrow(Point2D(tx, ty), Point2D(hx, hy), True, 0.12)
        return
    f = arrow_length / ARROW_LENGTH
    if arrow == "equilibrium":
        d = 0.15 * f
        h = _HEAD_FRAC * arrow_length
        w = h * _TAN30
        drawer.SetFillPolys(True)
        drawer.DrawLine(Point2D(tx, ty + d), Point2D(hx, hy + d))
        drawer.DrawPolygon(
            [Point2D(hx, hy + d), Point2D(hx - h, hy + d), Point2D(hx - h, hy + d + w)]
        )
        drawer.DrawLine(Point2D(hx, hy - d), Point2D(tx, ty - d))
        drawer.DrawPolygon(
            [Point2D(tx, ty - d), Point2D(tx + h, ty - d), Point2D(tx + h, ty - d - w)]
        )
        return
    # retro
    d = 0.12 * f
    h = 0.45 * f
    w = 0.3 * f
    shaft_end = hx - h * d / w
    drawer.DrawLine(Point2D(tx, ty + d), Point2D(shaft_end, hy + d))
    drawer.DrawLine(Point2D(tx, ty - d), Point2D(shaft_end, hy - d))
    drawer.DrawLine(Point2D(hx - h, hy + w), Point2D(hx, hy))
    drawer.DrawLine(Point2D(hx, hy), Point2D(hx - h, hy - w))


def _text_baselines(
    above: str, below: str, arrow: str, style: str
) -> tuple[list[tuple[str, float]], list[tuple[str, float]]]:
    """Zeilen mit Grundlinien-Abstand zur Pfeilachse (Mol-Koordinaten,
    positiv = nach oben). Oben stapeln die Zeilen nach oben, unten nach unten;
    die erste Zeile steht jeweils oben."""
    arrow_length, font = _reaction_metrics(style)
    line = font * _LINE_SPACING
    if arrow == "forward":
        first_above = _ABOVE_BASELINE
    else:
        first_above = _ABOVE_BASELINE + (
            _arrow_extent(arrow, arrow_length) - _arrow_extent("forward", arrow_length)
        )
    above_lines = above.split("\n") if above else []
    n = len(above_lines)
    out_above = [
        (text, first_above + (n - 1 - i) * line) for i, text in enumerate(above_lines)
    ]
    first_below = _arrow_extent(arrow, arrow_length) + 0.1 + 0.75 * font
    out_below = [
        (text, -(first_below + i * line))
        for i, text in enumerate(below.split("\n") if below else [])
    ]
    return out_above, out_below


def _reaction_metrics(style: str) -> tuple[float, float]:
    """(Pfeillänge, Conditions-Schriftgröße) in Mol-Koordinaten für einen Stil.

    Beide skalieren mit demselben Faktor: der Text sitzt mittig über dem Pfeil,
    der Zwischenraum zwischen Edukten und Produkten ist aber fest. Würde nur
    die Schrift wachsen, schöbe sich der Text in die Strukturen (bei
    'presentation' reproduziert). Gemeinsam skaliert bleibt das
    Kollisionsverhalten exakt das des Standardstils.
    """
    preset = get_style(style)
    factor = preset.conditions_font_scale if preset else 1.0
    return ARROW_LENGTH * factor, CONDITIONS_FONT * factor


def _draw_molecule(
    drawer,
    mol,
    legend: str,
    annotate_stereo: bool = False,
    style: str = "",
    transparent: bool = False,
    highlight: tuple[list[int], str] | None = None,
) -> None:
    # Gleiche Strichstärke wie die UI-Vorschau (gemeinsame Konstante) — die Datei
    # darf nicht anders aussehen als das, was der Nutzer im Chat gesehen hat.
    # Bewusst NICHT übernommen: fixedBondLength (Datei soll die Canvas füllen)
    # und clearBackground=False (Datei braucht weißen Hintergrund). Ausnahme
    # per Opt-in: die Anki-Karte legt das Bild auf ihren eigenen Hintergrund.
    drawer.drawOptions().bondLineWidth = BOND_LINE_WIDTH
    if transparent:
        drawer.drawOptions().clearBackground = False
    if annotate_stereo:
        drawer.drawOptions().addStereoAnnotation = True
    # Nach der Basis, damit ein Preset die Strichstärke überschreiben kann,
    # ohne BOND_LINE_WIDTH umzudefinieren — svg_renderer.render_svg wendet das
    # Preset an derselben Stelle an, deshalb bleibt die Parität je Stil erhalten.
    apply_style(drawer.drawOptions(), style)
    # Gleiches Zeichen-Mol wie svg_renderer.render_svg (Metall-Tetrapyrrole).
    mol = coordination_drawing(mol)
    if highlight is None:
        # Eigener Zweig ohne Markierungsargumente: die Standardausgabe bleibt bytegleich.
        rdMolDraw2D.PrepareAndDrawMolecule(drawer, mol, legend=legend)
    else:
        # Elementfarben bleiben (rotes O unter der Markierung) — wie im Panel, wo der Glow darunter liegt.
        drawer.drawOptions().standardColoursForHighlightedAtoms = True
        rdMolDraw2D.PrepareAndDrawMolecule(drawer, mol, legend=legend, **_highlight_kwargs(mol, *highlight))
    drawer.FinishDrawing()


def _highlight_kwargs(mol, atom_indices: list[int], hex_color: str) -> dict:
    """RDKit-Argumente für eine bestellte Markierung: Atome plus die Bindungen zwischen ihnen.

    Die Bindungen kommen aus dem Zeichen-Mol (nach coordination_drawing), damit ihre
    Indizes zu dem passen, was RDKit zeichnet.
    """
    rgb = tuple(int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5))
    atoms = sorted(set(atom_indices))
    wanted = set(atoms)
    bonds = [
        b.GetIdx()
        for b in mol.GetBonds()
        if b.GetBeginAtomIdx() in wanted and b.GetEndAtomIdx() in wanted
    ]
    return {
        "highlightAtoms": atoms,
        "highlightBonds": bonds,
        "highlightAtomColors": {i: rgb for i in atoms},
        "highlightBondColors": {i: rgb for i in bonds},
    }


# --- Legenden mit Nicht-ASCII-Zeichen ---------------------------------------
# RDKit 2026.09 zerlegt Legendentext in Bytes und sucht je Byte eine Glyphe:
# „Sirohäm“ kam als „Siroh  m“ an (PNG und SVG), obwohl der eingebaute Font
# Telex ä/ö/ü/ß/é enthält. Für reine ASCII-Legenden bleibt alles bytegleich;
# sonst reserviert RDKit die Zeile mit Leerzeichen (Struktur bleibt pixelgleich)
# und der Text kommt hier dazu — PNG mit Telex über Pillow, SVG als <text>.
# Ort und Größe misst eine Probe mit „H“ in derselben Zeichenfläche.


def _rdkit_legend(legend: str) -> str:
    return legend if legend.isascii() else " " * len(legend)


def _rdkit_labels(labels):
    return None if labels is None else [_rdkit_legend(label) for label in labels]


@dataclass(frozen=True)
class _LegendSlot:
    center_x: float
    baseline: float
    cap_height: float


def _legend_slots(draw, size, panel, count) -> list[_LegendSlot]:
    """Legendenzeilen je Panel, gemessen am SVG-Pfad eines „H“."""
    probe = rdMolDraw2D.MolDraw2DSVG(size[0], size[1], panel[0], panel[1])
    draw(probe, ["H"] * count)
    svg = probe.GetDrawingText()
    points: list[list[tuple[float, float]]] = [[] for _ in range(count)]
    for path in re.findall(r"<path class='legend' d='([^']*)'", svg):
        numbers = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", path)]
        for x, y in zip(numbers[::2], numbers[1::2]):
            points[min(count - 1, int(x // panel[0]))].append((x, y))
    slots = []
    for index, pts in enumerate(points):
        if not pts:
            raise ValueError("legend probe drew nothing")
        ys = [y for _, y in pts]
        slots.append(
            _LegendSlot(
                center_x=index * panel[0] + panel[0] / 2,
                baseline=max(ys),
                cap_height=max(ys) - min(ys),
            )
        )
    return slots


def _legend_font_size(cap_height: float) -> float:
    """Schriftgröße, bei der Telex' „H“ so hoch ist wie in RDKits Legende."""
    from PIL import ImageFont

    reference = ImageFont.truetype(_LEGEND_FONT, 100)
    _, top, _, bottom = reference.getbbox("H", anchor="ls")
    return 100 * cap_height / (bottom - top)


_LEGEND_FONT = str(Path(RDConfig.RDDataDir) / "Fonts" / "Telex-Regular.ttf")


def _overlay_png_legends(png: bytes, legends, slots, transparent: bool = False) -> bytes:
    import io

    from PIL import Image, ImageDraw, ImageFont

    image = Image.open(io.BytesIO(png)).convert("RGBA" if transparent else "RGB")
    draw = ImageDraw.Draw(image)
    for legend, slot in zip(legends, slots):
        if legend.isascii():
            continue
        font = ImageFont.truetype(_LEGEND_FONT, max(1, round(_legend_font_size(slot.cap_height))))
        draw.text((slot.center_x, slot.baseline), legend, fill=(0, 0, 0), font=font, anchor="ms")
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def _overlay_svg_legends(svg: str, legends, slots) -> str:
    from xml.sax.saxutils import escape

    text_els = "".join(
        f"<text class='legend' x='{slot.center_x:.1f}' y='{slot.baseline:.1f}' "
        f"text-anchor='middle' font-family='sans-serif' "
        f"font-size='{_legend_font_size(slot.cap_height):.1f}px' fill='#000000'>"
        # Zeichenreferenzen: RDKit erklärt das SVG als iso-8859-1.
        f"{escape(legend).encode('ascii', 'xmlcharrefreplace').decode()}</text>\n"
        for legend, slot in zip(legends, slots)
        if not legend.isascii()
    )
    return svg.replace("</svg>", text_els + "</svg>")


def render_molecule_png(
    mol,
    legend: str = "",
    size: tuple[int, int] = MOL_PNG_SIZE,
    annotate_stereo: bool = False,
    style: str = "",
    transparent: bool = False,
    highlight: tuple[list[int], str] | None = None,
) -> bytes:
    """highlight: (Atomindizes, Farbe "#rrggbb") einer bestellten Markierung; None = wie immer."""
    drawer = rdMolDraw2D.MolDraw2DCairo(*size)
    _draw_molecule(drawer, mol, _rdkit_legend(legend), annotate_stereo, style, transparent, highlight)
    png = drawer.GetDrawingText()
    if legend.isascii():
        return png
    slots = _legend_slots(
        lambda probe, legends: _draw_molecule(
            probe, mol, legends[0], annotate_stereo, style, highlight=highlight
        ),
        size,
        size,
        1,
    )
    return _overlay_png_legends(png, [legend], slots, transparent)


def render_molecule_svg(
    mol,
    legend: str = "",
    size: tuple[int, int] = MOL_SVG_SIZE,
    annotate_stereo: bool = False,
    style: str = "",
    highlight: tuple[list[int], str] | None = None,
) -> str:
    """highlight: (Atomindizes, Farbe "#rrggbb") einer bestellten Markierung; None = wie immer."""
    drawer = rdMolDraw2D.MolDraw2DSVG(*size)
    _draw_molecule(drawer, mol, _rdkit_legend(legend), annotate_stereo, style, highlight=highlight)
    svg = drawer.GetDrawingText()
    if legend.isascii():
        return svg
    slots = _legend_slots(
        lambda probe, legends: _draw_molecule(
            probe, mol, legends[0], annotate_stereo, style, highlight=highlight
        ),
        size,
        size,
        1,
    )
    return _overlay_svg_legends(svg, [legend], slots)


@dataclass(frozen=True)
class ReactionLayout:
    """Alle Komponenten als EIN Mol mit nebeneinander verschobenen Conformern
    plus die Positionen der Schema-Glyphen (Mol-Koordinaten)."""

    mol: Chem.Mol
    plus_positions: list[tuple[float, float]]
    arrow: tuple[tuple[float, float], tuple[float, float]]
    # Stöchiometrische Koeffizienten > 1: (x, y, Text) vor dem Molekül.
    coefficient_positions: tuple[tuple[float, float, str], ...] = ()


def _shifted_copy(mol: Chem.Mol, dx: float, dy: float) -> Chem.Mol:
    copy = Chem.Mol(mol)
    conf = copy.GetConformer()
    for i in range(copy.GetNumAtoms()):
        p = conf.GetAtomPosition(i)
        conf.SetAtomPosition(i, Point3D(p.x + dx, p.y + dy, 0.0))
    return copy


def _with_invisible_anchors(
    mol: Chem.Mol, points: list[tuple[float, float, str]]
) -> Chem.Mol:
    """Leere Dummy-Atome an den Koeffizienten: RDKit schneidet das Bild auf
    die Atome zu, ein Koeffizient ganz links fiele sonst heraus."""
    rw = Chem.RWMol(mol)
    conf = rw.GetConformer()
    for x, y, _ in points:
        idx = rw.AddAtom(Chem.Atom(0))
        rw.GetAtomWithIdx(idx).SetProp("atomLabel", " ")
        conf.SetAtomPosition(idx, Point3D(x, y, 0.0))
    return rw.GetMol()


def _compose_reaction(
    reactants: list[Chem.Mol],
    products: list[Chem.Mol],
    arrow_length: float = ARROW_LENGTH,
    coefficients: list[int] | None = None,
) -> ReactionLayout:
    """Layoutet Edukte + Produkte auf einer Mittellinie (y=0).

    Eigenes Compositing statt RDKit DrawReaction: das verlor Ein-Atom-
    Moleküle (H₂O) und setzte '+' kollidierend in Atomlabels. Ein
    kombiniertes Mol garantiert zudem eine einheitliche Bindungslänge
    über alle Komponenten.
    """
    placed: list[Chem.Mol] = []
    plus_positions: list[tuple[float, float]] = []
    coefficient_positions: list[tuple[float, float, str]] = []
    factors = iter(coefficients or [])
    cursor = 0.0

    def place(mol: Chem.Mol) -> None:
        nonlocal cursor
        # Koeffizient 1 schreibt niemand hin — dann bleibt das Layout bytegleich.
        factor = next(factors, 1)
        if factor != 1:
            coefficient_positions.append((cursor + COEF_GAP / 2, 0.0, str(factor)))
            cursor += COEF_GAP
        conf = mol.GetConformer()
        xs = [conf.GetAtomPosition(i).x for i in range(mol.GetNumAtoms())]
        ys = [conf.GetAtomPosition(i).y for i in range(mol.GetNumAtoms())]
        dx = cursor + LABEL_PAD - min(xs)
        dy = -(min(ys) + max(ys)) / 2
        placed.append(_shifted_copy(mol, dx, dy))
        cursor += LABEL_PAD + (max(xs) - min(xs)) + LABEL_PAD

    for i, mol in enumerate(reactants):
        if i > 0:
            plus_positions.append((cursor + PLUS_GAP / 2, 0.0))
            cursor += PLUS_GAP
        place(mol)

    arrow_tail = cursor + ARROW_PAD
    arrow_head = arrow_tail + arrow_length
    cursor = arrow_head + ARROW_PAD

    for i, mol in enumerate(products):
        if i > 0:
            plus_positions.append((cursor + PLUS_GAP / 2, 0.0))
            cursor += PLUS_GAP
        place(mol)

    combined = placed[0]
    for m in placed[1:]:
        combined = Chem.CombineMols(combined, m)
    if coefficient_positions:
        combined = _with_invisible_anchors(combined, coefficient_positions)
    return ReactionLayout(
        combined,
        plus_positions,
        ((arrow_tail, 0.0), (arrow_head, 0.0)),
        tuple(coefficient_positions),
    )


def _draw_reaction(
    drawer,
    reactants,
    products,
    style: str = "",
    transparent: bool = False,
    arrow: str = "forward",
    coefficients: list[int] | None = None,
) -> tuple[tuple[float, float], float]:
    """Zeichnet das Schema (ohne Conditions) und liefert die Pixel-Position
    der Pfeilmitte plus die Skala (Pixel pro Mol-Koordinaten-Einheit).

    Conditions-Text geht NICHT über drawer.DrawString: das rendert Strings
    mit der Atomlabel-Engine, die 'H2SO4 (cat.)' als chemische Formel parst
    und mehrzeilig um ein Anker-Atom stapelt. Die Backends overlayen den
    Text selbst (SVG: <text>, PNG: Pillow).
    """
    arrow_length, _ = _reaction_metrics(style)
    # Metall-Tetrapyrrole: Bindungen je Molekül, bevor sie ins kombinierte Mol
    # gehen (dort gäbe es mehr als ein Metall, die Regel griffe nicht mehr).
    reactants = [coordination_drawing(m) for m in reactants]
    products = [coordination_drawing(m) for m in products]
    layout = _compose_reaction(reactants, products, arrow_length, coefficients)
    drawer.drawOptions().bondLineWidth = BOND_LINE_WIDTH
    if transparent:
        drawer.drawOptions().clearBackground = False
    apply_style(drawer.drawOptions(), style)
    rdMolDraw2D.PrepareAndDrawMolecule(drawer, layout.mol)
    drawer.SetColour((0.0, 0.0, 0.0))
    for px, py in layout.plus_positions:
        drawer.DrawString("+", Point2D(px, py))
    for cx, cy, text in layout.coefficient_positions:
        drawer.DrawString(text, Point2D(cx, cy))
    (tx, ty), (hx, hy) = layout.arrow
    _draw_arrow_glyph(drawer, (tx, ty), (hx, hy), arrow, arrow_length)

    mid = drawer.GetDrawCoords(Point2D((tx + hx) / 2, 0.0))
    origin = drawer.GetDrawCoords(Point2D(0.0, 0.0))
    unit = drawer.GetDrawCoords(Point2D(1.0, 0.0))
    scale = abs(unit.x - origin.x)
    return (mid.x, mid.y), scale


def render_reaction_png(
    reactants: list[Chem.Mol],
    products: list[Chem.Mol],
    conditions: str = "",
    size: tuple[int, int] = RXN_PNG_SIZE,
    style: str = "",
    transparent: bool = False,
    *,
    arrow: str = "forward",
    conditions_below: str = "",
    coefficients: list[int] | None = None,
) -> bytes:
    _check_arrow(arrow)
    drawer = rdMolDraw2D.MolDraw2DCairo(*size)
    (mid_x, mid_y), scale = _draw_reaction(
        drawer, reactants, products, style, transparent, arrow, coefficients
    )
    drawer.FinishDrawing()
    png = drawer.GetDrawingText()
    if not conditions and not conditions_below:
        return png

    import io

    from matplotlib import font_manager
    from PIL import Image, ImageDraw, ImageFont

    # RGBA nur beim transparenten Opt-in — die Datei bleibt bytegleich RGB.
    image = Image.open(io.BytesIO(png)).convert("RGBA" if transparent else "RGB")
    draw = ImageDraw.Draw(image)
    # Pillows Default-Font fehlen ₂/₄/Δ (Tofu-Boxen). matplotlib (ohnehin
    # Dependency) bündelt DejaVu Sans mit vollem Glyphen-Satz auf allen OS.
    font = ImageFont.truetype(
        font_manager.findfont("DejaVu Sans"),
        size=max(10, round(_reaction_metrics(style)[1] * scale)),
    )
    above, below = _text_baselines(conditions, conditions_below, arrow, style)
    for text, offset in above + below:
        draw.text(
            (mid_x, mid_y - offset * scale),
            text,
            fill=(0, 0, 0),
            font=font,
            anchor="ms",  # horizontal zentriert am Pfeil, y = Grundlinie
        )
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def render_reaction_svg(
    reactants: list[Chem.Mol],
    products: list[Chem.Mol],
    conditions: str = "",
    size: tuple[int, int] = RXN_SVG_SIZE,
    style: str = "",
    *,
    arrow: str = "forward",
    conditions_below: str = "",
    coefficients: list[int] | None = None,
) -> str:
    _check_arrow(arrow)
    drawer = rdMolDraw2D.MolDraw2DSVG(*size)
    (mid_x, mid_y), scale = _draw_reaction(
        drawer, reactants, products, style, arrow=arrow, coefficients=coefficients
    )
    drawer.FinishDrawing()
    svg = drawer.GetDrawingText()
    if not conditions and not conditions_below:
        return svg

    from xml.sax.saxutils import escape

    # Ein <text> je Zeile: SVG faltet "\n" sonst zu einem Leerzeichen.
    above, below = _text_baselines(conditions, conditions_below, arrow, style)
    text_els = "".join(
        f"<text x='{mid_x:.1f}' y='{mid_y - offset * scale:.1f}' "
        f"text-anchor='middle' font-family='sans-serif' "
        f"font-size='{_reaction_metrics(style)[1] * scale:.1f}px' fill='#000000'>"
        f"{escape(text)}</text>\n"
        for text, offset in above + below
    )
    return svg.replace("</svg>", text_els + "</svg>")


def write_files(base: Path, artifacts: dict[str, bytes | str]) -> dict[str, str]:
    """Schreibt {format: inhalt} als base.<format> neben­einander.

    Überschreibt vorhandene Dateien bewusst (Regenerieren = Update, kein
    -2-Suffix — anders als der User-Export in png_writer.save_png_bytes).
    Returns {format: absoluter Pfad als str}.
    """
    base.parent.mkdir(parents=True, exist_ok=True)
    written: dict[str, str] = {}
    for fmt, content in artifacts.items():
        path = base.with_suffix(f".{fmt}")
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        written[fmt] = str(path)
    return written


# ---------------------------------------------------------------------------
# Molekül-Vergleich: Panel-Grid mit MCS-Differenz-Highlights
# ---------------------------------------------------------------------------

CMP_PANEL = (500, 450)
_MCS_LAST: list = []  # [Schlüssel, Ergebnis] des letzten Vergleichs


def _topology(mol: Chem.Mol) -> Chem.Mol:
    """Nur für die Suche: gleiche Atomindizes, ohne Bindungsordnungen."""
    graph = Chem.Mol(mol)
    for atom in graph.GetAtoms():
        atom.SetIsAromatic(False)
    for bond in graph.GetBonds():
        bond.SetIsAromatic(False)
        bond.SetBondType(Chem.BondType.SINGLE)
    return graph


def _edges(mol, match):
    """Bindung im gemeinsamen Nummernsystem → Index im Original."""
    positions = {atom: i for i, atom in enumerate(match)}
    edges = {}
    for bond in mol.GetBonds():
        a = positions.get(bond.GetBeginAtomIdx())
        b = positions.get(bond.GetEndAtomIdx())
        if a is not None and b is not None:
            edges[min(a, b), max(a, b), bond.GetBondType()] = bond.GetIdx()
    return edges


def _prefer_same_atoms(mols, query, matches):
    """Bei gleichwertigen Treffern möglichst Ladung und Isotop erhalten."""
    if len(mols) != 2 or not all(matches):
        return matches
    props = [[(a.GetFormalCharge(), a.GetIsotope()) for a in m.GetAtoms()] for m in mols]

    def signature(side, hit):
        return tuple(props[side][i] for i in hit)

    if signature(0, matches[0]) == signature(1, matches[1]):
        return matches
    # Nur die unterschiedlichen Muster vergleichen. Umnummerierungen der
    # übrigen Atome sollen die Darstellung nicht unnötig verändern.
    variants = []
    for side, mol in enumerate(mols):
        choices = {signature(side, matches[side]): matches[side]}
        for hit in mol.GetSubstructMatches(query, uniquify=False, maxMatches=64):
            choices.setdefault(signature(side, hit), hit)
        variants.append(choices)
    left, right = variants
    for key in left:
        if key in right:
            return [left[key], right[key]]
    a, b = min(((a, b) for a in left for b in right),
               key=lambda pair: sum(x != y for x, y in zip(*pair)))
    return [left[a], right[b]]


def _complete_scaffold(mols):
    """Nahe Analoga: vollständige Einbettung auch bei anderer Bindungsordnung."""
    if len(mols) != 2:
        return None
    small, large = sorted(mols, key=lambda m: m.GetNumAtoms())
    # Nur bis zwei zusätzliche Substituenten. Gleiche Ringgrößen und
    # gleicher Zyklusrang schließen zusätzliche Ringschlüsse aus.
    extra = large.GetNumAtoms() - small.GetNumAtoms()
    if extra > 2 or large.GetNumBonds() - small.GetNumBonds() != extra:
        return None
    if any(len(Chem.GetMolFrags(m)) != 1 for m in mols):
        return None
    if sorted(map(len, small.GetRingInfo().AtomRings())) != sorted(map(len, large.GetRingInfo().AtomRings())):
        return None
    # Bei gleicher Verteilung der Mehrfachbindungen reicht die reguläre
    # MCS-Suche, besonders für homologe Reihen mit längerer Seitenkette.
    def multiple(mol):
        return sorted(b.GetBondTypeAsDouble() for b in mol.GetBonds() if b.GetBondType() != Chem.BondType.SINGLE)

    if extra and multiple(small) == multiple(large):
        return None
    # Bei gleich großen Graphen muss eine Bijektion alle Knotengrade erhalten.
    if not extra and sorted(a.GetDegree() for a in small.GetAtoms()) != sorted(a.GetDegree() for a in large.GetAtoms()):
        return None
    # Bei symmetrischen Säuregruppen liegen alle passenden Doppelbindungen
    # oft erst weit hinter den ersten topologischen Treffern.
    exact = large.GetSubstructMatch(small)
    if exact:
        identity = tuple(range(small.GetNumAtoms()))
        hits = [identity, exact] if mols[0] is small else [exact, identity]
        return _prefer_same_atoms(mols, small, hits)
    hits = _topology(large).GetSubstructMatches(_topology(small), uniquify=False, maxMatches=16)
    if not hits:
        return None
    indices = tuple(range(small.GetNumAtoms()))
    edges = set(_edges(small, indices))
    # Gleichartige Endatome am selben Zentrum lassen sich unabhängig
    # permutieren (z. B. O an Phosphat). Jede Gruppe getrennt zuordnen,
    # statt das Produkt aller Permutationen durchsuchen zu müssen.
    groups = {}
    for atom in small.GetAtoms():
        if atom.GetDegree() == 1:
            center = atom.GetNeighbors()[0].GetIdx()
            groups.setdefault((center, atom.GetAtomicNum()), []).append(atom.GetIdx())
    twins = [(c, ids) for (c, _), ids in groups.items() if len(ids) > 1]

    def ordered(hit):
        result = list(hit)
        for center, ids in twins:
            for i in ids:
                order = small.GetBondBetweenAtoms(center, i).GetBondType()
                if large.GetBondBetweenAtoms(hit[center], result[i]).GetBondType() == order:
                    continue
                for j in ids:
                    if large.GetBondBetweenAtoms(hit[center], result[j]).GetBondType() == order:
                        if small.GetBondBetweenAtoms(center, j).GetBondType() != order:
                            result[i], result[j] = result[j], result[i]
                            break
        return tuple(result)

    def score(hit):
        same = sum((a.GetFormalCharge(), a.GetIsotope()) == (b.GetFormalCharge(), b.GetIsotope())
                   for i, j in enumerate(hit) for a, b in [(small.GetAtomWithIdx(i), large.GetAtomWithIdx(j))])
        return len(edges.intersection(_edges(large, hit))), same

    best = max(map(ordered, hits), key=score)
    return [indices, best] if mols[0] is small else [best, indices]


_TIMEOUT = "The common scaffold search timed out. Try two simpler structures."
_SEARCH_LOCK = threading.Lock()
_SEARCH_PROCESS: subprocess.Popen | None = None
SEARCH_CPU = ContextVar("search_cpu", default=0.0)


class _Incomplete(list):
    """The local renderer may show a partial match with a warning."""



def _search(mols, mcs_timeout):
    from rdkit.Chem import rdFMCS

    matches = _complete_scaffold(mols)
    if matches is None:
        # Für Teilgerüste wie vor der Ausrichtung mit Bindungsordnungen
        # suchen. Ohne sie sprengt die Suche öfter das gehostete Zeitlimit.
        options = {}
        if len(mols) == 2 and all(m.GetRingInfo().NumRings() for m in mols):
            options["ringMatchesRingOnly"] = True
        mcs = rdFMCS.FindMCS(mols, timeout=mcs_timeout or 9, **options)
        if mcs.canceled and mcs_timeout is not None:
            raise ValueError(_TIMEOUT)
        query = Chem.MolFromSmarts(mcs.smartsString) if mcs.smartsString else None
        matches = [m.GetSubstructMatch(query) if query is not None else () for m in mols]
        matches = _prefer_same_atoms(mols, query, matches)
        if mcs.canceled:
            return _Incomplete(matches)
    return matches


def _search_loop():
    """Private pipe, one request per line. EOF ends the worker with its parent."""
    previous = time.process_time()
    print(previous, flush=True)
    for line in sys.stdin.buffer:
        timeout, data = json.loads(line)
        try:
            result = _search([Chem.Mol(bytes.fromhex(item)) for item in data], timeout)
        except ValueError:
            result = None
        cpu = time.process_time()
        print(json.dumps([result, isinstance(result, _Incomplete), cpu - previous]), flush=True)
        previous = cpu


def _start_search():
    proc = subprocess.Popen(
        [sys.executable, "-I", "-c",
         "import sys; sys.path.insert(0,sys.argv[1]); from chempane.image_export import _search_loop; _search_loop()",
         str(Path(__file__).resolve().parents[1])],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    )
    # Der Import hat eine eigene Frist. Die Lebensdauer des aufrufenden
    # Worker-Threads darf die private Pipe nicht unterbrechen.
    timer = threading.Timer(20, proc.kill)
    timer.start()
    try:
        ready = proc.stdout.readline()
        if not ready:
            proc.wait()
            if timer.finished.is_set():
                raise ValueError(_TIMEOUT)
            return None
        SEARCH_CPU.set(SEARCH_CPU.get() + float(ready))
        return proc
    finally:
        timer.cancel()
        timer.join()


def _bounded_search(mols, timeout):
    # RDKit begrenzt nur FindMCS. Sowohl die Vorsuche als auch das Auslesen
    # des Treffers können im nativen Code hängen. Ein Thread wäre nicht stoppbar.
    global _SEARCH_PROCESS
    budget = timeout or 10
    deadline = time.monotonic() + budget
    if not _SEARCH_LOCK.acquire(timeout=budget):
        raise ValueError(_TIMEOUT)
    try:
        SEARCH_CPU.set(0.0)
        request = json.dumps([timeout, [m.ToBinary().hex() for m in mols]]).encode() + b"\n"
        for _ in range(2):
            if _SEARCH_PROCESS is None or _SEARCH_PROCESS.poll() is not None:
                start = time.monotonic()
                _SEARCH_PROCESS = _start_search()
                deadline += time.monotonic() - start
                if _SEARCH_PROCESS is None:
                    continue
            proc = _SEARCH_PROCESS
            timer = threading.Timer(deadline - time.monotonic(), proc.kill)
            timer.start()
            try:
                proc.stdin.write(request)
                proc.stdin.flush()
                line = proc.stdout.readline()
            except BrokenPipeError:
                line = b""
            finally:
                timer.cancel()
                timer.join()
            if not line or time.monotonic() >= deadline:
                expired = time.monotonic() >= deadline
                proc.kill()
                proc.wait()
                _SEARCH_PROCESS = None
                if not expired:
                    continue
                SEARCH_CPU.set(SEARCH_CPU.get() + budget)
                raise ValueError(_TIMEOUT)
            result, incomplete, cpu = json.loads(line)
            SEARCH_CPU.set(SEARCH_CPU.get() + cpu)
            if result is None:
                raise ValueError(_TIMEOUT)
            matches = [tuple(match) for match in result]
            return _Incomplete(matches) if incomplete else matches
        raise ValueError("The common scaffold search stopped unexpectedly. Please retry.")
    finally:
        _SEARCH_LOCK.release()


def _simple_graph(mol):
    # Kleine Bäume und unverzweigte Ketten mit höchstens einem endständigen
    # Ring haben nur wenige Pfade. Hier lohnt der Prozesswechsel nicht.
    if mol.GetNumAtoms() > 60 or len(Chem.GetMolFrags(mol)) != 1:
        return False
    rings = mol.GetRingInfo().AtomRings()
    if len(rings) > 1 or (rings and len(rings[0]) > 6):
        return False
    if not rings and mol.GetNumAtoms() <= 8:
        return True
    branches = [a for a in mol.GetAtoms() if a.GetDegree() > 2]
    return not branches or (
        len(branches) == 1 and branches[0].IsInRing() and branches[0].GetDegree() == 3
    )


def _comparison_matches(mols, mcs_timeout):
    """Eine Zuordnung für Ausrichtung und Markierung, auch bei Symmetrie."""
    # SVG und PNG eines Vergleichs fragen direkt nacheinander dasselbe: die
    # Suche (Timeout 10 s) nur einmal bezahlen. Ein Eintrag reicht dafür.
    key = tuple(m.ToBinary() for m in mols) if mcs_timeout is None else None
    last = tuple(_MCS_LAST)  # einmal lesen: Tools laufen in Worker-Threads
    if key is not None and len(last) == 2 and last[0] == key:
        return last[1]

    try:
        if len(mols) == 2 and all(_simple_graph(m) for m in mols):
            matches = _search(mols, mcs_timeout)
        else:
            matches = _bounded_search(mols, mcs_timeout)
    except ValueError as exc:
        if mcs_timeout is not None or str(exc) != _TIMEOUT:
            raise
        matches = _Incomplete([() for _ in mols])
    if key is not None:
        _MCS_LAST[:] = [key, matches]
    return matches


def _mcs_diff_highlights(mols, *, mcs_timeout=None, matches=None):
    """Neue Atome sowie fehlende, zusätzliche und geänderte Bindungen."""
    if matches is None:
        matches = _comparison_matches(mols, mcs_timeout)
    edges = [_edges(m, hit) for m, hit in zip(mols, matches)]
    shared = set.intersection(*(set(e) for e in edges))
    atoms = [sorted(set(range(m.GetNumAtoms())) - set(hit)) for m, hit in zip(mols, matches)]
    for indices in zip(*matches):
        group = [m.GetAtomWithIdx(i) for m, i in zip(mols, indices)]
        if len({(a.GetFormalCharge(), a.GetIsotope()) for a in group}) > 1:
            for marked, i in zip(atoms, indices):
                marked.append(i)
    for marked in atoms:
        marked.sort()
    bonds = [
        sorted(set(range(m.GetNumBonds())) - {e[k] for k in shared})
        for m, e in zip(mols, edges)
    ]
    return atoms, bonds


def _bond_lengths(mol):
    conf = mol.GetConformer()
    return [conf.GetAtomPosition(b.GetBeginAtomIdx()).Distance(conf.GetAtomPosition(b.GetEndAtomIdx()))
            for b in mol.GetBonds()]


def _faithful_drawing(candidate, original=None):
    """Keine gestauchten Bindungen, Kollisionen oder unlesbaren Stereokeile."""
    from statistics import median

    after = _bond_lengths(candidate)
    scale = median(after)
    if original is not None and any(abs(a - b) > 0.1 * b for a, b in zip(after, _bond_lengths(original))):
        return False
    if not scale or min(after) < 0.75 * scale or max(after) > 1.25 * scale:
        return False
    # Bei perspektivisch gezeichneten Käfigen können Atome bereits im
    # Ausgangsbild nahe liegen. Diesen Abstand nie weiter verkleinern.
    def gap(mol):
        conf = mol.GetConformer()
        pos = [conf.GetAtomPosition(i) for i in range(mol.GetNumAtoms())]
        return min(p.Distance(q) for i, p in enumerate(pos) for q in pos[:i])

    required = min(0.4 * scale, gap(original) - 1e-5) if original is not None else 0
    if gap(candidate) < max(0.2 * scale, required):
        return False
    prepared = rdMolDraw2D.PrepareMolForDrawing(candidate)
    for atom in prepared.GetAtoms():
        atom.SetChiralTag(Chem.ChiralType.CHI_UNSPECIFIED)
    Chem.AssignChiralTypesFromBondDirs(prepared, replaceExistingTags=True)
    return Chem.MolToSmiles(Chem.RemoveHs(prepared)) == Chem.MolToSmiles(candidate)


def _independent_layout(mol):
    # Bei Käfigen wie Morphin kann schon das Einzelbild je nach Atomfolge
    # extrem verkürzte Bindungen haben. Nur dann eine eigene Ringvorlage
    # versuchen, ohne Koordinaten vom Vergleichspartner zu übernehmen.
    from statistics import median

    from rdkit.Chem import rdDepictor

    from chempane.generator import _is_bridged

    if not mol.GetNumConformers() or len(Chem.GetMolFrags(mol)) != 1 or not _is_bridged(mol):
        return mol
    lengths = _bond_lengths(mol)
    scale = median(lengths)
    if min(lengths) >= 0.75 * scale and max(lengths) <= 1.25 * scale:
        return mol
    alternative = Chem.Mol(mol)
    rdDepictor.Compute2DCoords(alternative, useRingTemplates=True)
    return alternative if _faithful_drawing(alternative) else mol


def _aligned_pair(mols, matches):
    """Nur vollständige Gerüste übernehmen. Teiltreffer dienen nur der Markierung."""
    if len(mols) != 2 or min(map(len, matches)) < 2:
        return mols
    if any(not m.GetNumConformers() or len(Chem.GetMolFrags(m)) != 1 for m in mols):
        return mols
    ref = max(range(2), key=lambda i: mols[i].GetNumAtoms())
    other = 1 - ref
    source, target = mols[ref], mols[other]
    if len(matches[other]) != target.GetNumAtoms():
        return mols
    if any(b.GetStereo() > Chem.BondStereo.STEREOANY for b in target.GetBonds()):
        return mols
    # Kein Ring darf geöffnet, geschlossen oder teilweise übertragen werden.
    if source.GetNumBonds() - target.GetNumBonds() != source.GetNumAtoms() - target.GetNumAtoms():
        return mols
    mapping = dict(zip(matches[other], matches[ref]))
    if any(source.GetBondBetweenAtoms(mapping[b.GetBeginAtomIdx()], mapping[b.GetEndAtomIdx()]) is None
           for b in target.GetBonds()):
        return mols
    candidate = Chem.Mol(target)
    for i, j in mapping.items():
        a, b = target.GetAtomWithIdx(i), source.GetAtomWithIdx(j)
        if (a.GetHybridization() == Chem.HybridizationType.SP) != (b.GetHybridization() == Chem.HybridizationType.SP):
            return mols
        candidate.GetConformer().SetAtomPosition(i, source.GetConformer().GetAtomPosition(j))
    if not _faithful_drawing(candidate, target):
        return mols
    pair = list(mols)
    pair[other] = candidate
    return pair


def _comparison_highlights(mols, *, mcs_timeout=None, matches=None):
    """Differenz-Hervorhebung des Vergleichs, ohne gemeinsames Metall.

    Ein Metall als eigenes Fragment (PubChem-Häm) liegt nie im MCS und würde
    rot, obwohl alle verglichenen Stoffe es tragen (etwa vier Fe-Tetrapyrrole).
    Die MCS selbst läuft weiter auf den Quell-Mols — mit den gezeichneten
    Metallbindungen lief sie bei vier Fe-Tetrapyrrolen in den 10-s-Timeout und
    markierte danach fast alles (gemessen 10.11.2026).
    """
    from chempane.generator import _is_metal

    atom_hl, bond_hl = _mcs_diff_highlights(mols, mcs_timeout=mcs_timeout, matches=matches)
    shared = set.intersection(
        *({a.GetAtomicNum() for a in m.GetAtoms() if _is_metal(a)} for m in mols)
    ) if mols else set()
    if not shared:
        return atom_hl, bond_hl
    return [
        [i for i in hl if mol.GetAtomWithIdx(i).GetAtomicNum() not in shared]
        for mol, hl in zip(mols, atom_hl)
    ], bond_hl


def _comparison_plan(mols, mcs_timeout=None, notes=None):
    return _comparison_parts(mols, mcs_timeout, notes)[:2]


def _comparison_parts(mols, mcs_timeout=None, notes=None):
    """(Strukturen, Markierungen, Zuordnung); ohne vollständige Suche ist die Zuordnung None."""
    matches = _comparison_matches(mols, mcs_timeout)
    complete = matches
    if isinstance(matches, _Incomplete):
        complete = None
        if notes is not None:
            notes.append("Search incomplete (time limit). Check differences manually.")
        if not any(matches):
            return mols, ([[] for _ in mols], [[] for _ in mols]), None
    if len(mols) == 2:
        mols = [_independent_layout(m) for m in mols]
    return _aligned_pair(mols, matches), _comparison_highlights(mols, matches=matches), complete


def _draw_comparison(drawer, mols, labels, highlights=None) -> None:
    if highlights is None:
        mols, highlights = _comparison_plan(mols)
    atom_hl, bond_hl = highlights
    drawer.drawOptions().bondLineWidth = BOND_LINE_WIDTH
    # Metall-Tetrapyrrole: Atome bleiben gleich, die Metallbindungen hängen
    # hinten an — die Indizes der Hervorhebung bleiben gültig.
    prepared = [rdMolDraw2D.PrepareMolForDrawing(coordination_drawing(m)) for m in mols]
    drawer.DrawMolecules(
        prepared,
        highlightAtoms=atom_hl,
        highlightBonds=bond_hl,
        legends=list(labels or [""] * len(mols)),
    )
    drawer.FinishDrawing()


def render_comparison_png(
    mols: list[Chem.Mol],
    labels: list[str] | None = None,
    panel: tuple[int, int] = CMP_PANEL,
) -> bytes:
    drawer = rdMolDraw2D.MolDraw2DCairo(panel[0] * len(mols), panel[1], *panel)
    _draw_comparison(drawer, mols, _rdkit_labels(labels))
    png = drawer.GetDrawingText()
    if all(label.isascii() for label in labels or []):
        return png
    slots = _comparison_legend_slots(mols, panel)
    return _overlay_png_legends(png, labels, slots)


def render_comparison_svg(
    mols: list[Chem.Mol],
    labels: list[str] | None = None,
    panel: tuple[int, int] = CMP_PANEL,
    *, mcs_timeout: int | None = None, notes: list[str] | None = None,
) -> str:
    mols, highlights, matches = _comparison_parts(mols, mcs_timeout, notes)
    drawer = rdMolDraw2D.MolDraw2DSVG(panel[0] * len(mols), panel[1], *panel)
    _draw_comparison(drawer, mols, _rdkit_labels(labels), highlights)
    svg = drawer.GetDrawingText()
    if not all(label.isascii() for label in labels or []):
        svg = _overlay_svg_legends(svg, labels, _comparison_legend_slots(mols, panel, highlights))
    return _name_differences(svg, drawer, mols, labels, highlights, matches, panel)


def _name_differences(svg, drawer, mols, labels, highlights, matches, panel) -> str:
    """Hängt die Unterschiede als benannte Punkte ans SVG (comparison_points); die Zeichnung bleibt, wie sie ist."""
    if len(mols) != 2 or matches is None or not any(map(any, highlights)):
        return svg
    # Der Zeichner kennt nur die Orte der letzten Struktur. Die erste kommt aus einer Probe mit vertauschten
    # Plätzen: gleicher Maßstab, um eine Panelbreite verschoben.
    probe = rdMolDraw2D.MolDraw2DSVG(panel[0] * 2, panel[1], *panel)
    _draw_comparison(probe, mols[::-1], _rdkit_labels(labels)[::-1] if labels else None, [h[::-1] for h in highlights])

    def places(source, mol, shift):
        points = [source.GetDrawCoords(i) for i in range(mol.GetNumAtoms())]
        return [(p.x - shift, p.y) for p in points]

    points = comparison_points.differences(
        mols, matches, highlights, [places(probe, mols[0], panel[0]), places(drawer, mols[1], 0)])
    return plot_points.insert(svg, {
        "v": plot_points.VERSION, "plot": "comparison", **({"between": list(labels)} if labels else {}), "scale": 2, "points": points,
    }) if points else svg


def _comparison_legend_slots(mols, panel, highlights=None):
    return _legend_slots(
        lambda probe, legends: _draw_comparison(probe, mols, legends, highlights),
        (panel[0] * len(mols), panel[1]),
        panel,
        len(mols),
    )
