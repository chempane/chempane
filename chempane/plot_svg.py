"""Matplotlib-SVG fürs Panel: dieselbe Zeichnung in weniger Zeichen.

Das SVG eines Diagramms reist im Werkzeugergebnis zum Modell (Textblock) und zum Panel
(structuredContent). Matplotlib schreibt es für Menschen lesbar: ein Metadatenblock mit
Datum, sechs Nachkommastellen bei 720 pt Breite, an jedem Text dieselbe Liste von elf
Schriftnamen. Gemessen am 19.12.2026 über sieben Diagrammtypen: 130.449 → 86.058 Zeichen
durch das Kürzen allein; mit dem gemeinsamen Stil (plot_style.py) und den Kurvenwerten
(plot_readout.py) sind es 92.338. Die Dateien im Ausgabeordner bleiben, wie Matplotlib sie
schreibt — gekürzt wird nur, was ins Ergebnis geht (payloads.py).

Was sich nicht ändert: Reihenfolge und Zahl der Elemente, Farben, Texte. Koordinaten werden
auf zwei Nachkommastellen gerundet (höchstens 0,005 pt Abweichung). Ohne den Datumsblock
ist dasselbe Diagramm auch dasselbe SVG, bis auf Matplotlibs zufällige Element-IDs.
"""
from __future__ import annotations

import re

_MARKER = "Matplotlib v"
_METADATA = re.compile(r"\s*<metadata>.*?</metadata>", re.S)
_COMMENT = re.compile(r"\s*<!--.*?-->", re.S)
# Nur Geometrie-Attribute — eine Zahl im Text ("y = 0.100195 · x") bleibt, wie sie ist.
_GEOMETRY = re.compile(r'(\s(?:d|x|y|width|height|transform|points)=")([^"]*)(")')
_LONG_NUMBER = re.compile(r"-?\d+\.\d{3,}")
_FONTS = re.compile(r"font-family: 'DejaVu Sans'(?:, '[^']+')+, sans-serif")
_SHORT_FONTS = "font-family: 'DejaVu Sans', Arial, Helvetica, sans-serif"


def _short(match: re.Match) -> str:
    text = f"{float(match.group()):.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def compact_plot_svg(svg: str) -> str:
    """Kürzt ein Matplotlib-SVG; jedes andere SVG (RDKit, schon gekürzt) kommt unverändert zurück."""
    if not svg or _MARKER not in svg:
        return svg
    svg = _METADATA.sub("", svg)
    svg = _COMMENT.sub("", svg)
    svg = _GEOMETRY.sub(lambda m: m.group(1) + _LONG_NUMBER.sub(_short, m.group(2)) + m.group(3), svg)
    svg = _FONTS.sub(_SHORT_FONTS, svg)
    svg = re.sub(r"\s*\n\s*", " ", svg)
    return re.sub(r">\s+<", "><", svg).strip()
