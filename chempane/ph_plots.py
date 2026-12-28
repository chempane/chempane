"""Titrationskurven + Speziesverteilung — pH-Mathematik und matplotlib-Plots.

Gemeinsamer Kern beider Diagramme sind die α-Fraktionen einer (auch
mehrprotonigen) Säure als Funktion des pH. Die Titrationskurve löst pro
Titrantvolumen die exakte Ladungsbilanz per Bisektion, statt mit den
Lehrbuch-Näherungsformeln zu rechnen — die Näherungen dienen nur als
Test-Referenzen.

Wie bei den Spektren gilt: Das Modell liefert die Stoffdaten (pKa-Werte,
Konzentrationen, Indikator-Umschlagbereich), das Tool rechnet und zeichnet.
MVP-Scope: schwache/mehrprotonige SÄURE titriert mit STARKER BASE — der
Klausur- und Arzneibuch-Standardfall.
"""

from __future__ import annotations

import io
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import matplotlib

matplotlib.use("Agg")

from matplotlib import rc_context  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from chempane import plot_points, plot_readout  # noqa: E402
from chempane import plot_style as style  # noqa: E402
from chempane.ph_core import alpha_fractions, exact_ph  # noqa: E402,F401
from chempane.plot_lock import serial  # noqa: E402

FIGSIZE = (10.0, 6.5)
DPI = 150
CURVE_POINTS = 400
INDICATOR_COLOR = style.PURPLE
# Ab dieser Abweichung ist „pH = pKa" am Pufferpunkt keine Lehrbuchwahrheit mehr.
BUFFER_LABEL_TOLERANCE = 0.05
SPECIES_COLORS = style.SERIES


@dataclass(frozen=True)
class TitrationCurve:
    volumes_ml: list[float]
    ph: list[float]
    eq_volumes_ml: list[float]


@serial
def safe_text(text: str) -> str:
    """Nutzertext für matplotlib: unparsbarer Mathtext wird wörtlich gesetzt.

    matplotlib liest alles zwischen zwei `$` als Mathtext; `A $#$ B` wirft
    dann mitten im Rendern ValueError. Gültiger Mathtext (`CH$_3$`) und Text
    ohne `$`-Paar bleiben unverändert — die Ausgabe ändert sich nur dort, wo
    vorher ein Absturz stand.
    """
    if text.count("$") < 2:
        return text
    from matplotlib.mathtext import MathTextParser

    try:
        MathTextParser("path").parse(text)
    except ValueError:
        return text.replace("$", r"\$")
    return text


def visible_jump(pka_values, c_acid, v_acid_ml, c_titrant, stage):
    """Grafische Schwelle, keine Aussage über die analytische Bestimmbarkeit.

    Mittlere Steigung über ±1 % einer Äquivalentzugabe, unabhängig von mL.
    Unter 5 pH/Äquivalent steigt die Kurve dort um weniger als 0,1 pH
    (1/20 des Teilstrichabstands, rund vier Pixel bei 100 dpi).
    """
    def ph(equivalents):
        v = equivalents * c_acid * v_acid_ml / c_titrant
        total = v_acid_ml + v
        return exact_ph(pka_values, c_acid=c_acid * v_acid_ml / total, c_na=c_titrant * v / total)

    return ph(stage + 0.01) - ph(stage - 0.01) >= 0.1


def titration_curve(
    pka_values: Sequence[float],
    c_acid: float,
    v_acid_ml: float,
    c_titrant: float,
) -> TitrationCurve:
    n = len(pka_values)
    v_eq1 = c_acid * v_acid_ml / c_titrant
    eq_volumes = [v_eq1 * (k + 1) for k in range(n)]
    v_max = eq_volumes[-1] * 1.5

    volumes = [v_max * i / (CURVE_POINTS - 1) for i in range(CURVE_POINTS)]
    if v_max < 1:
        # Auch den letzten erreichbaren Dezimalschritt vor dem Achsenende berechnen.
        volumes.extend(plot_readout.small_volume_grid(v_max))
    # Der Sprung kann viel schmaler sein als ein Rasterschritt. Auf beiden Seiten
    # jedes Äquivalenzpunkts bis dicht an den exakten Punkt herantasten.
    step = v_max / (CURVE_POINTS - 1)
    # Auch in den Schultern des Sprungs ist das lineare Raster noch zu grob.
    # Bis auf etwa ein Millionstel des Schritts, mit höchstens 14 % Abstandszuwachs.
    offsets = [10 * step / 1.14**i for i in range(124)]
    volumes = sorted(set(volumes + eq_volumes + [
        eq + sign * delta for eq in eq_volumes for sign in (-1, 1)
        for delta in offsets if 0 < eq + sign * delta < v_max
    ]))
    phs = []
    for v_b in volumes:
        total = v_acid_ml + v_b
        phs.append(
            exact_ph(
                pka_values,
                c_acid=c_acid * v_acid_ml / total,
                c_na=c_titrant * v_b / total,
            )
        )
    return TitrationCurve(volumes, phs, eq_volumes)


@serial
def build_titration_figure(
    pka_values: Sequence[float],
    c_acid: float,
    v_acid_ml: float,
    c_titrant: float,
    title: str = "",
    indicator: Mapping | None = None,
) -> Figure:
    title = safe_text(title)
    curve = titration_curve(pka_values, c_acid, v_acid_ml, c_titrant)

    fig = Figure(figsize=FIGSIZE, dpi=100)
    ax = fig.add_subplot()
    ax.plot(curve.volumes_ml, curve.ph, color=style.INK)
    named: list[plot_points.Point] = []
    ph_at = dict(zip(curve.volumes_ml, curve.ph))

    # Äquivalenzpunkte je Protolysestufe
    for i, v_eq in enumerate(curve.eq_volumes_ml, start=1):
        visible = visible_jump(pka_values, c_acid, v_acid_ml, c_titrant, i)
        ax.axvline(v_eq, color=style.GUIDE, linewidth=0.9, linestyle="--" if visible else ":")
        suffix = f" {i}" if len(curve.eq_volumes_ml) > 1 else ""
        # Rechts neben der Linie: vorher lief die gestrichelte Linie mitten durch "EP 1".
        ax.annotate(
            f"EP{suffix}" + ("" if visible else "\nno visible jump\nin water"),
            xy=(v_eq, 0.5),
            xytext=(5, 0),
            textcoords="offset points",
            ha="left",
            va="center" if visible else "bottom",
            fontsize=style.NOTE,
            color=style.META,
            bbox=style.label_box(),
        )
        volume, ph = f"{v_eq:.4g}", f"{ph_at[v_eq]:.2f}"
        named.append(plot_points.Point(
            f"ep{i}", "equivalence", f"EP{suffix}",
            f"{volume} mL · pH {ph}" + ("" if visible else " · no visible jump in water"),
            (v_eq, ph_at[v_eq]), float(volume), float(ph),
        ))

    # Halbäquivalenz (Pufferpunkte): der Marker trägt den exakten pH, nicht pKa.
    # Bei sehr starker/schwacher Stufe weicht er ab (Phosphorsäure pKa3 12.35 →
    # pH 11.86, weil Wasser mitpuffert) — dann sagt die Beschriftung das.
    for k, pka in enumerate(pka_values):
        v_half = curve.eq_volumes_ml[0] * (k + 0.5)
        if 0 < pka < 14:
            total = v_acid_ml + v_half
            ph = exact_ph(
                pka_values,
                c_acid=c_acid * v_acid_ml / total,
                c_na=c_titrant * v_half / total,
            )
            index = k + 1 if len(pka_values) > 1 else ""
            textbook = abs(ph - pka) < BUFFER_LABEL_TOLERANCE
            label = f"pH = pKa{index} = {pka:g}" if textbook else f"pH {ph:.2f} (pKa{index} = {pka:g})"
            # Blau statt Rot: ein Pufferpunkt ist ein Messpunkt der Kurve, kein Alarm.
            ax.plot([v_half], [ph], marker="o", markersize=6, color=style.BLUE, zorder=3)
            ax.annotate(
                label,
                xy=(v_half, ph),
                xytext=(9, -5),
                textcoords="offset points",
                va="top",
                fontsize=style.NOTE,
                color=style.BLUE,
                bbox=style.label_box(),
            )
            volume = f"{v_half:.4g}"
            named.append(plot_points.Point(
                f"buffer{k + 1}", "buffer", f"Buffer point {index}".rstrip(), f"{volume} mL · {label}",
                # y wie angezeigt: Steht „pH = pKa“ im Bild, rechnet auch die Differenz damit.
                (v_half, ph), float(volume), float(f"{pka:g}" if textbook else f"{ph:.2f}"),
            ))

    if indicator:
        lo, hi = indicator["ph_range"]
        ax.axhspan(lo, hi, color=INDICATOR_COLOR, alpha=0.12)
        ax.annotate(
            safe_text(str(indicator.get("name", "Indicator"))),
            xy=(0.99, (lo + hi) / 2),
            xycoords=("axes fraction", "data"),
            ha="right",
            va="center",
            fontsize=style.NOTE,
            color=INDICATOR_COLOR,
        )

    ax.set_xlim(0, curve.volumes_ml[-1])
    ax.set_ylim(0, 14)
    ax.set_xlabel("Titrant volume [mL]")
    ax.set_ylabel("pH")
    ax.set_title(f"Titration curve: {title}" if title else "Titration curve")
    ax.set_yticks(range(0, 15, 2))
    fig.tight_layout()
    plot_points.attach(
        fig, "titration", sorted(named, key=lambda p: p.pos[0]),
        x=plot_points.axis("Titrant volume [mL]"), y=plot_points.axis("pH"),
        delta=[{"of": "x", "symbol": "ΔV"}, {"of": "y", "symbol": "ΔpH", "digits": 2}],
    )
    return fig


def _default_species_labels(n: int) -> list[str]:
    subscripts = "₀₁₂₃₄₅₆₇₈₉"

    def sub(k: int) -> str:
        return "".join(subscripts[int(d)] for d in str(k)) if k > 1 else ""

    superscripts = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
    labels = []
    for k in range(n + 1):
        protons = n - k
        hydrogen = f"H{sub(protons)}" if protons else ""
        magnitude = str(k).translate(superscripts) if k > 1 else ""
        charge = f"{magnitude}⁻" if k else ""
        labels.append(f"{hydrogen}A{charge}")
    return labels


@serial
def build_species_figure(
    pka_values: Sequence[float],
    labels: Sequence[str] | None = None,
    title: str = "",
) -> Figure:
    n = len(pka_values)
    labels = [safe_text(str(x)) for x in labels] if labels else _default_species_labels(n)
    title = safe_text(title)
    if len(labels) != n + 1:
        raise ValueError(
            f"{n} pKa value(s) give {n + 1} species — {len(labels)} label(s) were passed."
        )

    phs = [14.0 * i / (CURVE_POINTS - 1) for i in range(CURVE_POINTS)]
    fractions = [alpha_fractions(pka_values, ph) for ph in phs]

    fig = Figure(figsize=FIGSIZE, dpi=100)
    ax = fig.add_subplot()
    for pka in pka_values:
        ax.axvline(pka, color=style.GUIDE, linewidth=0.8, linestyle="--")
    for k, label in enumerate(labels):
        color = SPECIES_COLORS[k % len(SPECIES_COLORS)]
        curve = [f[k] for f in fractions]
        ax.plot(phs, curve, label=label, color=color)
        # Der Name steht über dem Scheitel der Kurve statt in einer Legende daneben: die
        # Farbe unterscheidet nicht allein, und die Achse behält die volle Breite.
        top = max(range(len(curve)), key=curve.__getitem__)
        x = min(max(phs[top], 0.25), 13.75)
        ax.annotate(
            label,
            xy=(x, curve[top]),
            xytext=(0, 5),
            textcoords="offset points",
            ha="left" if x <= 0.25 else "right" if x >= 13.75 else "center",
            va="bottom",
            fontsize=style.BASE,
            color=color,
        )

    ax.set_xlim(0, 14)
    ax.set_ylim(0, 1.12)
    ax.set_xticks(range(0, 15, 2))
    ax.set_yticks([0, 0.2, 0.4, 0.6, 0.8, 1.0])
    ax.set_xlabel("pH")
    ax.set_ylabel("Species fraction α")
    ax.set_title(f"Species distribution: {title}" if title else "Species distribution")
    fig.tight_layout()
    named = []
    for k, pka in enumerate(pka_values):
        # Bei pH = pKa sind die beiden Nachbarn gleich häufig. Liegt ein weiterer pKa nahe, teilen sie
        # sich weniger als 1: Der Schnittpunkt liegt dann unter α = 0,5.
        alpha = alpha_fractions(pka_values, pka)[k]
        named.append(plot_points.Point(
            f"pka{k + 1}", "pka", f"pKa{k + 1}" if n > 1 else "pKa",
            f"pH {pka:g} · α {alpha:.2f} each", (pka, alpha), float(f"{pka:g}"), float(f"{alpha:.2f}"),
        ))
    plot_points.attach(
        fig, "species", named, x=plot_points.axis("pH"), y=plot_points.axis("Species fraction α"),
        delta=[{"of": "x", "symbol": "ΔpKa"}],
    )
    return fig


def _fig_png(fig: Figure) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=DPI, facecolor="white")
    return buf.getvalue()


def _fig_svg(fig: Figure) -> str:
    buf = io.BytesIO()
    # fonttype "none": Text bleibt Text (durchsuchbar) statt Pfade.
    with rc_context({"svg.fonttype": "none"}):
        fig.savefig(buf, format="svg", facecolor="white")
    # Die Kurven als Zahlen dazu: daraus zeigt das Panel den Wert unter dem Zeiger.
    return plot_readout.embed(buf.getvalue().decode("utf-8"), fig)


@serial
def render_titration_png(**kwargs) -> bytes:
    return _fig_png(build_titration_figure(**kwargs))


@serial
def render_titration_svg(**kwargs) -> str:
    return _fig_svg(build_titration_figure(**kwargs))


@serial
def render_species_png(pka_values, labels=None, title="") -> bytes:
    return _fig_png(build_species_figure(pka_values, labels, title))


@serial
def render_species_svg(pka_values, labels=None, title="") -> str:
    return _fig_svg(build_species_figure(pka_values, labels, title))
