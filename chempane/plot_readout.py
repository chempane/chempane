"""Kurvenwerte im SVG: was das Panel braucht, um beim Überfahren Werte anzuzeigen.

Das Diagramm ist ein statisches Bild. Damit das Panel unter dem Zeiger den Wert der Kurve
nennen kann, trägt das SVG seine Kurven als Zahlen mit — in einem `<desc id="chempane-readout">`
direkt hinter dem `<svg>`-Tag, als JSON:

    {"box": [x0, y0, x1, y1],                 Achsenfläche in SVG-Einheiten, Ursprung oben links
     "x": {"lim": [links, rechts], "log": false, "label": "Titrant volume [mL]"},
     "y": {"lim": [unten, oben],  "log": false, "label": "pH"},
     "series": [{"name": "", "color": "#1a1a1a", "x": [...], "y": [...]}]}

Kein neues Feld im Ergebnis, kein neues Schema: das Bild erklärt sich selbst, auch als Datei.
Browser zeigen `<desc>` nicht an. Das Modell liest die Stützpunkte mit und kann daraus Werte
nennen, die in den Notizen nicht stehen.

Die Kurven werden ausgedünnt (Ramer–Douglas–Peucker in Achsenkoordinaten, Toleranz 0,05 % der
Achse). Bei der Titration zählt der vertikale Fehler im pH, damit auch im steilen
Sprung am Äquivalenzpunkt der abgelesene Wert zum Volumen passt.
"""
from __future__ import annotations

import json
import math
from xml.sax.saxutils import escape

from matplotlib.colors import to_hex

from chempane import plot_points

DESC_ID = "chempane-readout"
MIN_POINTS = 20          # darunter ist es eine Hilfslinie oder ein Marker, keine Kurve
TOLERANCE = 0.0005       # Anteil der Achsenlänge: 0,007 pH auf einer Achse von 0 bis 14


def small_volume_grid(span: float) -> list[float]:
    """Größter 1/2/5-Schritt mit mindestens 100 Intervallen, wie in sampleX."""
    if span <= 0:
        return []
    scale = 1000
    while 100 / scale > span:
        scale *= 10
    step = next(n for n in (5, 2, 1) if 100 * n / scale <= span)
    # Erst nach der Multiplikation teilen, damit jeder Punkt exakt wie im Panel rundet.
    grid = []
    while (x := (len(grid) + 1) * step / scale) <= span:
        grid.append(x)
    return grid



def _simplify(points: list[tuple[float, float]], eps: float, fixed: set[int]) -> list[int]:
    """Indizes der Punkte, die Ramer–Douglas–Peucker behält (ohne Rekursion)."""
    keep = {0, len(points) - 1} | fixed
    grenzen = sorted(keep)
    stack = list(zip(grenzen, grenzen[1:]))
    while stack:
        first, last = stack.pop()
        if last - first < 2:
            continue
        (x0, y0), (x1, y1) = points[first], points[last]
        dx, dy = x1 - x0, y1 - y0
        # Bei festem x zählt der vertikale Fehler, auch an schmalen Peaks.
        # Der senkrechte Abstand zur steilen Geraden kann trotz großem pH-Fehler klein sein.
        norm = abs(dx) or 1.0
        worst, index = 0.0, -1
        for i in range(first + 1, last):
            px, py = points[i]
            dist = abs(dy * (px - x0) - dx * (py - y0)) / norm
            if dist > worst:
                worst, index = dist, i
        if worst > eps:
            keep.add(index)
            stack += [(first, index), (index, last)]
    return sorted(keep)


def _round(value: float) -> float:
    return float(f"{value:.4g}")


def _axis(lim: tuple[float, float], log: bool, label: str) -> dict:
    return {"lim": [_round(lim[0]), _round(lim[1])], "log": log, "label": label}


def readout(fig) -> dict | None:
    """Die Kurven der ersten Achse als Stützpunkte — None, wenn es nichts abzulesen gibt."""
    if not fig.axes:
        return None
    ax = fig.axes[0]
    if len(ax.get_xticks()) == 0:  # Energieprofil: die Reaktionskoordinate hat keine Skala
        return None
    xlim, ylim = ax.get_xlim(), ax.get_ylim()
    xlog, ylog = ax.get_xscale() == "log", ax.get_yscale() == "log"

    def unit(value: float, lim, log: bool) -> float:
        if log:
            return (math.log10(value) - math.log10(lim[0])) / (math.log10(lim[1]) - math.log10(lim[0]))
        return (value - lim[0]) / (lim[1] - lim[0])

    # Auf linearen Achsen zählt die Auflösung über die Spanne, logarithmisch die relative.
    span = abs(float(xlim[1] - xlim[0]))
    digits = 7 - math.floor(math.log10(span))

    def rounded_x(value):
        return float(f"{value:.8g}") if xlog else round(value, digits)

    series = []
    for line in ax.get_lines():
        xs, ys = list(map(float, line.get_xdata())), list(map(float, line.get_ydata()))
        if len(xs) < MIN_POINTS or not line.get_visible():
            continue
        pairs = [
            (x, y) for x, y in zip(xs, ys)
            if math.isfinite(x) and math.isfinite(y) and (not xlog or x > 0) and (not ylog or y > 0)
        ]
        if len(pairs) < MIN_POINTS:
            continue
        scaled = [(unit(x, xlim, xlog), unit(y, ylim, ylog)) for x, y in pairs]
        titration = ax.get_ylabel() == "pH" and ax.get_xlabel() == "Titrant volume [mL]"
        # Für die Anzeige auf 0,01 pH bleiben nach dem Runden höchstens 0,005 pH
        # für Interpolation und Kürzung. Die halbe Toleranz entspricht 0,0035 pH.
        # Beide Seiten jedes Bolussprungs und die Enden behalten ihr exaktes x.
        fixed = {0, len(pairs) - 1}
        for i in range(1, len(pairs)):
            if pairs[i][0] == pairs[i - 1][0]:
                fixed.update((i - 1, i))
        if titration:
            # Die senkrechten Hilfslinien markieren die Äquivalenzvolumina.
            # Interpolation kann dort die letzte angezeigte pH-Stelle ändern.
            grid = {x[0] for guide in ax.get_lines()
                    if len(x := guide.get_xdata()) == 2 and x[0] == x[1]}
            if span < 1:
                grid.update(small_volume_grid(span))
            fixed.update(i for i, (x, _) in enumerate(pairs) if x in grid)
        kept = _simplify(scaled, TOLERANCE / 2 if titration else TOLERANCE, fixed)
        label = str(line.get_label())
        series.append({
            "name": "" if label.startswith("_") else label,
            "color": to_hex(line.get_color()),
            # Im pH-Sprung liegen verschiedene Volumina dichter als das Rundungsraster.
            "x": [pairs[i][0] if titration or i in fixed else rounded_x(pairs[i][0]) for i in kept],
            "y": [round(pairs[i][1], 6 if span < 1 else 4) if titration else _round(pairs[i][1]) for i in kept],
        })
    if not series:
        return None

    width, height = fig.get_size_inches() * 72.0
    pos = ax.get_position()
    box = [round(pos.x0 * width, 2), round((1 - pos.y1) * height, 2),
           round(pos.x1 * width, 2), round((1 - pos.y0) * height, 2)]
    return {
        "box": box,
        "x": {"lim": list(xlim), "log": xlog, "label": ax.get_xlabel()},
        "y": _axis(ylim, ylog, ax.get_ylabel()),
        "series": series,
    }


def embed(svg: str, fig) -> str:
    """Kurvenwerte und benannte Punkte (plot_points) als zwei `<desc>` hinter das öffnende `<svg>`-Tag."""
    return plot_points.embed(_embed_readout(svg, fig), fig)


def _embed_readout(svg: str, fig) -> str:
    """Hängt die Stützpunkte hinter das öffnende `<svg>`-Tag; ohne Kurven unverändert."""
    data = readout(fig)
    start = svg.find("<svg")
    end = svg.find(">", start)
    if data is None or start < 0 or end < 0:
        return svg
    text = escape(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    return f'{svg[:end + 1]}<desc id="{DESC_ID}">{text}</desc>{svg[end + 1:]}'


def with_doses(svg: str, rows: list[tuple[float, float, float]]) -> str:
    """Nur fürs Panel: [Gabezeit, Einzelkurve, Mehrfachkurve] vor die unveränderten Reihen setzen."""
    start = f'<desc id="{DESC_ID}">{{'
    values = json.dumps(rows, separators=(",", ":"), allow_nan=False)
    return svg.replace(start, f'{start}"doses":{values},', 1)
