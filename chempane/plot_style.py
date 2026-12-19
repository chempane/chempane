"""Ein Stil für alle Diagramme: Schriftleiter, Farben, Linien, Beschriftung.

Vorher setzte jedes Diagrammmodul Größen und Farben selbst; die Sichtprüfung vom 19.12.2026
(acht Diagrammtypen nebeneinander) fand fünf Schriftgrößen zwischen 8 und 14 pt, Rot und Grün
als Gegensatzpaar (MEC/MTC, Speziesverteilung) und Legenden rechts neben der Achse, die der
Dosis-Wirkungs-Kurve 40 % der Breite nahmen. Die Regeln dahinter:

- **Drei Schriftgrößen nach Rolle**, nie nach Platz: Titel, Achsentitel und Kurvennamen `BASE`,
  Anmerkungen und Legende `NOTE`, Achsenzahlen `TICK`. Im Panel steht die 720 pt breite
  Zeichnung auf dem Handy bei halber Breite — darunter wird `TICK` unleserlich.
- **Farbe unterscheidet nie allein**: Kurven tragen ihren Namen an der Kurve oder in einer
  Legendenzeile; die Palette (Okabe und Ito, auf 3:1 gegen Weiß abgedunkelt) bleibt bei
  Rot-Grün-Schwäche unterscheidbar. Rot ist kein Datenton mehr.
- **Die Daten bekommen die Breite**: Legenden stehen als Zeile unter dem Titel
  (`legend_row`), Grenzlinien tragen ihre Beschriftung selbst (`label_hline`).

**Dunkles Panel:** `ui/src/styles/b-graphics.css` färbt die Zeichnung über die Farbwerte im
SVG um — Schwarz (Achsen, Standardtext), `#1a1a1a` (Kurve), `#555555` (Hilfstext) und Weiß
(Fläche, Textgrund). Darum bleiben Achsen und Text hier beim Matplotlib-Schwarz, `META` bei
`#555555`, und das Gitter ist halbtransparent statt hellgrau. Wer hier einen Neutralton
ändert, ändert ihn auch dort. Die DC-Platte hat ihre eigene Schriftleiter (tlc.py), weil die
Umfärberegel ihre Flecknamen an der Schriftgröße erkennt.

Wirksam wird der Stil über `plot_lock.serial`: jede Zeichenfunktion läuft dort schon, also
gilt er für jedes Diagramm, auch ein neues.
"""
from __future__ import annotations

from cycler import cycler

BASE, NOTE, TICK = 12.0, 11.0, 10.0

INK = "#1a1a1a"        # Hauptkurve, Text
META = "#555555"       # Hilfstext; 7,5:1 gegen Weiß
GUIDE = "#9aa0a6"      # Hilfslinien
BLUE = "#0072B2"
VERMILLION = "#D55E00"
GREEN = "#008F68"
PURPLE = "#9B4F96"
OCHRE = "#8C6D1F"
SERIES = (INK, BLUE, VERMILLION, GREEN, PURPLE, OCHRE)

_LABEL_BOX = {"facecolor": "white", "edgecolor": "none", "pad": 1.6, "alpha": 0.85}

RC = {
    "font.size": NOTE,
    "axes.titlesize": BASE,
    "axes.titleweight": "normal",
    "axes.titlelocation": "left",
    "axes.titlepad": 10.0,
    "axes.labelsize": BASE,
    "axes.labelpad": 6.0,
    "xtick.labelsize": TICK,
    "ytick.labelsize": TICK,
    "legend.fontsize": NOTE,
    "legend.frameon": False,
    "axes.linewidth": 0.9,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.axisbelow": True,
    "axes.prop_cycle": cycler(color=SERIES[1:]),
    "xtick.direction": "out",
    "ytick.direction": "out",
    "lines.linewidth": 2.0,
    "lines.solid_capstyle": "round",
    "grid.color": "#b0b0b0",
    "grid.alpha": 0.35,
    "grid.linewidth": 0.7,
    "svg.fonttype": "none",  # Text bleibt Text (durchsuchbar) statt Pfade
}


def label_box() -> dict:
    """Weißer Grund hinter einer Beschriftung, die auf einer Linie liegen kann."""
    return dict(_LABEL_BOX)


def legend_row(ax, title_pad: float = 30.0):
    """Legende als eine Zeile unter dem Titel, links an der Achse — die Achse behält die Breite.

    Ohne Einträge geschieht nichts. Passt die Zeile nicht in die Achsenbreite, bricht sie in
    zwei Spalten um.
    """
    handles, labels = ax.get_legend_handles_labels()
    if not labels:
        return None
    ncol = len(labels) if sum(len(text) for text in labels) <= 62 else 2
    legend = ax.legend(
        handles, labels, loc="lower left", bbox_to_anchor=(0.0, 1.0), ncol=ncol, borderaxespad=0.2,
        handlelength=1.8, handletextpad=0.5, columnspacing=1.6,
    )
    rows = -(-len(labels) // ncol)
    ax.set_title(ax.get_title(loc="left"), loc="left", pad=title_pad + (rows - 1) * 16.0)
    return legend


def label_hline(ax, y: float, text: str, color: str, *, below: bool = False, left: bool = False):
    """Beschriftet eine waagrechte Linie an einem Ende (rechts, mit `left` links), knapp
    darüber (mit `below` darunter)."""
    return ax.annotate(
        text, xy=(0.0 if left else 1.0, y), xycoords=("axes fraction", "data"),
        xytext=(5 if left else -4, -3 if below else 3),
        textcoords="offset points", ha="left" if left else "right", va="top" if below else "bottom",
        fontsize=NOTE, color=color, bbox=label_box(),
    )
