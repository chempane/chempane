"""Benannte Punkte im SVG (W23): was das Panel braucht, um „EP 1“ oder „TS1“ anklickbar zu machen.

Neben den Kurvenwerten (`plot_readout`) trägt das SVG seine benannten Punkte in einem eigenen
`<desc id="chempane-points">`. Eigen deshalb, weil Massenspektrum, Kalibriergerade und
Energieprofil keine Kurvenwerte haben, aber sehr wohl Punkte:

    {"v": 1,
     "plot": "titration",                     Diagrammart, bestimmt die Frage an Claude
     "x": {"name": "Titrant volume", "unit": "mL"}, "y": {"name": "pH", "unit": ""},
     "delta": [{"of": "x", "symbol": "ΔV"}, {"of": "y", "symbol": "ΔpH", "digits": 2}],
     "schematic": true,                       nur bei Vorlagen ohne Zahlen
     "points": [{"id": "ep1", "kind": "equivalence", "label": "EP 1", "text": "25 mL · pH 8.72",
                 "at": [312.4, 140.2], "x": 25, "y": 8.72, "group": "…"}]}

- `at`: SVG-Einheiten, Ursprung oben links, auf dieselbe Weise gerechnet wie `box` im Readout.
- `x`, `y`: die Zahlen, wie sie in `text` stehen (gerundet), damit die Differenz im Panel zu den
  beiden angezeigten Werten passt. Sie fehlen, wo es keine Werte gibt.
- `delta`: was sich aus zwei Punkten ableiten lässt. `digits` = feste Nachkommastellen, `sig` =
  gültige Stellen wie im Bild (Energieprofil), `text` = fertige Aussage (Dosisverhältnis). Fehlt
  der Eintrag, gibt es keine Differenz.
- `label`: Klartext des Nutzers, nicht die für Mathtext maskierte Fassung.

Der Block ist eine Zusage nach außen: Datei, Modell und alte Chats lesen ihn. `v`, `id`, `label`,
`text` und `at` bleiben. Er steht als maskierter Text im SVG, weil das Panel das SVG als HTML einsetzt.
"""
from __future__ import annotations

import json
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from xml.sax.saxutils import escape

from chempane.plot_svg import compact_plot_svg

DESC_ID = "chempane-points"
VERSION = 1
# Der gehostete Server lehnt ein Ergebnis über 110.000 Zeichen ab, statt zu kürzen (remote.py). Ein
# Diagramm, das bisher darunter lag, darf der Block nicht darüber heben: Dann entfällt er, und das
# Panel verhält sich wie ohne ihn. Der Abstand trägt Titel, Notizen und Werkzeugliste.
MAX_WIRE = 104_000
_KEY = "_chempane_points"


@dataclass(frozen=True)
class Point:
    id: str
    kind: str
    label: str
    text: str
    pos: tuple[float, float]  # Datenkoordinaten der ersten Achse
    x: float | None = None
    y: float | None = None
    group: str = ""


def axis(label: str) -> dict:
    """„Titrant volume [mL]“ → Name und Einheit, wie `splitLabel` im Panel."""
    match = re.fullmatch(r"(.*?)\s*\[([^\]]+)\]\s*", label)
    return {"name": match[1].strip(), "unit": match[2].strip()} if match else {"name": label.strip(), "unit": ""}


def attach(
    fig, plot: str, points: Sequence[Point], *, x: dict, y: dict,
    delta: Sequence[dict] = (), schematic: bool = False,
) -> None:
    """Merkt die Punkte an der Figur; gerechnet wird erst in `embed`, nach dem letzten Layout."""
    setattr(fig, _KEY, (plot, tuple(points), x, y, tuple(delta), schematic))


def _number(value: float) -> float | int:
    value = float(value)
    return int(value) if value.is_integer() and abs(value) < 1e15 else value


def block(fig) -> dict | None:
    """Der Datenblock — None, wenn das Diagramm keine sichtbaren benannten Punkte hat."""
    stored = getattr(fig, _KEY, None)
    if stored is None:
        return None
    plot, points, x, y, delta, schematic = stored
    ax = fig.axes[0]
    width, height = fig.get_size_inches() * 72.0
    area = ax.get_position()
    to_axes = ax.transData + ax.transAxes.inverted()
    out = []
    for p in points:
        fx, fy = map(float, to_axes.transform(p.pos))
        # Was außerhalb der Achsenfläche läge, ist nicht gezeichnet, also auch kein Punkt.
        if not (-0.001 <= fx <= 1.001 and -0.001 <= fy <= 1.001):
            continue
        at = [round((area.x0 + fx * area.width) * width, 2),
              round((1 - area.y0 - fy * area.height) * height, 2)]
        entry = {"id": p.id, "kind": p.kind, "label": p.label, "text": p.text, "at": at}
        for key, value in (("x", p.x), ("y", p.y)):
            if value is not None and math.isfinite(value):
                entry[key] = _number(value)
        if p.group:
            entry["group"] = p.group
        out.append(entry)
    if not out:
        return None
    return {
        "v": VERSION, "plot": plot, "x": x, "y": y,
        **({"delta": list(delta)} if delta else {}),
        **({"schematic": True} if schematic else {}),
        "points": out,
    }


def embed(svg: str, fig) -> str:
    """Hängt den Block hinter das `<svg>`-Tag und einen vorhandenen Readout; ohne Punkte unverändert."""
    data = block(fig)
    start = svg.find("<svg")
    end = svg.find(">", start)
    if data is None or start < 0 or end < 0:
        return svg
    end += 1
    if svg.startswith("<desc", end):
        end = svg.index("</desc>", end) + len("</desc>")
    text = escape(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")))
    named = f'{svg[:end]}<desc id="{DESC_ID}">{text}</desc>{svg[end:]}'
    return named if _wire(named) <= MAX_WIRE else svg


def _wire(svg: str) -> int:
    """Länge des gekürzten SVG im Ergebnis: einmal strukturiert, einmal als JSON im Textblock, ASCII-maskiert."""
    short = compact_plot_svg(svg)
    return len(json.dumps(short)) + len(json.dumps(json.dumps(short, ensure_ascii=False)))
