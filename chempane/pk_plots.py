"""Pharmakokinetik-Kurve und Dosis-Wirkungs-Kurve als matplotlib-Diagramme.

Die Zahlen kommen aus `chempane.pk` — dieselben Funktionen wie im Rechner
`calculate_pharmacokinetics`, damit Bild und Zahl übereinstimmen (wie bei
`ph_plots.exact_ph` und `ph_calc`). Das Speichern übernehmen die Helfer aus `ph_plots`.
"""

from __future__ import annotations

import math

import matplotlib

matplotlib.use("Agg")

from matplotlib.figure import Figure  # noqa: E402

from chempane import pk, plot_points  # noqa: E402
from chempane import plot_style as style  # noqa: E402
from chempane.ph_plots import (  # noqa: E402
    CURVE_POINTS,
    FIGSIZE,
    _fig_png,
    _fig_svg,
    safe_text,
)
from chempane.plot_lock import serial  # noqa: E402


def _g3(x: float) -> str:
    """Drei signifikante Stellen, große Werte ohne Exponent (wie server._g3)."""
    text = f"{x:.3g}"
    return f"{float(text):.0f}" if "e+" in text else text

ORAL = style.BLUE
IV = style.PURPLE          # i.v.-Kurve: eigener Ton, Rot bleibt der toxischen Grenze vorbehalten
SINGLE = style.GUIDE
WINDOW = style.GREEN
TOXIC = style.VERMILLION
MAX_DOSES = 40


def _legend(ax) -> None:
    # Als Zeile unter dem Titel: rechts neben der Achse nahm die Legende der Kurve bis zu
    # 40 % der Breite (Sichtprüfung 19.12.2026).
    style.legend_row(ax)


def pk_plan(ke: float, tau: float | None, ka: float | None) -> tuple[int, float]:
    """Anzahl Gaben und Zeitachsenlänge: bis etwa 97 % des Steady State (5 t½), sonst 6 t½."""
    t_half = pk.half_life(ke)
    if tau:
        n = min(max(math.ceil(5 * t_half / tau) + 1, 3), MAX_DOSES)
        return n, n * tau
    dauer = 6 * t_half
    if ka:
        dauer = max(dauer, 3 * pk.tmax(ka, ke))
    return 1, dauer


@serial
def build_pk_figure(
    dose: float,
    vd: float,
    ke: float,
    f: float = 1.0,
    ka: float | None = None,
    tau: float | None = None,
    mec: float | None = None,
    mtc: float | None = None,
    drug: str = "",
) -> Figure:
    drug = safe_text(drug)
    n, dauer = pk_plan(ke, tau, ka)
    zeiten = [dauer * i / (CURVE_POINTS - 1) for i in range(CURVE_POINTS)]
    farbe = ORAL if ka else IV
    weg = "oral" if ka else "i.v. bolus"

    fig = Figure(figsize=FIGSIZE, dpi=100)
    ax = fig.add_subplot()

    if n > 1:
        einzel = pk.concentration_profile(dose, f, vd, ke, ka, zeiten)
        ax.plot(zeiten, einzel, color=SINGLE, linewidth=1.3, linestyle="--", label="single dose")
    # Auch oral beginnt an jeder Gabe ein neuer Anstieg. Die Einzelkurve behält ihr Raster.
    gaben = {k * tau for k in range(1, n)} if tau else set()
    zeiten = sorted(set(zeiten) | gaben)
    gesamt = pk.concentration_profile(dose, f, vd, ke, ka, zeiten, tau=tau, n_doses=n)
    if gaben and ka is None:
        # Am Bolus zuerst die bisherigen Gaben, dann dieselbe Zeit inklusive neuer Gabe.
        punkte = []
        for t, wert in zip(zeiten, gesamt):
            if t in gaben:
                punkte.append((t, wert - dose / vd))
            punkte.append((t, wert))
        zeiten, gesamt = zip(*punkte)
    ax.plot(zeiten, gesamt, color=farbe, linewidth=2.2, label=f"{weg}, every {tau:g} h" if n > 1 else weg)

    named: list[plot_points.Point] = []
    if tau:
        cl = ke * vd
        avg = pk.css_avg(dose, f if ka else 1.0, cl, tau)
        ax.axhline(avg, color=farbe, linewidth=1.0, linestyle=":")
        # Links: dort liegen die ersten Gaben noch unter dem Mittelwert, rechts kreuzt die Kurve.
        style.label_hline(ax, avg, f"Css,av = {_g3(avg)} mg/L", farbe, left=True)
    elif ka:
        tm, cm = pk.tmax(ka, ke), pk.cmax(dose, f, vd, ke, ka)
        ax.plot([tm], [cm], marker="o", color=farbe)
        ax.annotate(f"Cmax {_g3(cm)} mg/L\nat {_g3(tm)} h", (tm, cm), textcoords="offset points", xytext=(10, 4), fontsize=style.NOTE)
        named.append(plot_points.Point(
            "cmax", "cmax", "Cmax", f"{_g3(cm)} mg/L at {_g3(tm)} h", (tm, cm), float(_g3(tm)), float(_g3(cm)),
        ))

    # Die Grenzen tragen ihren Namen an der Linie; Grün gegen Zinnober bleibt auch bei
    # Rot-Grün-Schwäche ein Paar, und die Wörter MEC und MTC entscheiden ohnehin.
    if mec:
        ax.axhline(mec, color=WINDOW, linewidth=1.3)
        style.label_hline(ax, mec, f"MEC {mec:g} mg/L", WINDOW, below=True)
    if mtc:
        ax.axhline(mtc, color=TOXIC, linewidth=1.3)
        style.label_hline(ax, mtc, f"MTC {mtc:g} mg/L", TOXIC)
    if mec and mtc:
        ax.axhspan(mec, mtc, color=WINDOW, alpha=0.07, linewidth=0)

    ax.set_xlim(0, dauer)
    ax.set_ylim(0, None)
    if mtc:  # Platz für die Beschriftung über der oberen Grenze
        ax.set_ylim(0, max(ax.get_ylim()[1], mtc * 1.1))
    ax.set_xlabel("Time t [h]")
    ax.set_ylabel("Plasma concentration C [mg/L]")
    ax.set_title(f"Pharmacokinetics: {drug}" if drug else "Pharmacokinetics (one-compartment model)")
    _legend(ax)
    ax.grid(True, axis="y")
    fig.tight_layout()
    plot_points.attach(fig, "pk", named, x=plot_points.axis("Time t [h]"),
                       y=plot_points.axis("Plasma concentration C [mg/L]"))
    return fig


@serial
def build_dose_response_figure(
    ec50: float,
    unit: str = "nM",
    emax: float = 100.0,
    hill: float = 1.0,
    antagonist: float | None = None,
    kb: float | None = None,
    drug: str = "",
) -> Figure:
    raw_unit = unit
    drug, unit = safe_text(drug), safe_text(unit)
    r = pk.dose_ratio(antagonist, kb) if antagonist is not None and kb is not None else 1.0
    lo = math.log10(ec50) - 3
    hi = math.log10(ec50 * max(r, 1.0)) + 3
    log_c = [lo + (hi - lo) * i / (CURVE_POINTS - 1) for i in range(CURVE_POINTS)]
    conc = [10**x for x in log_c]

    fig = Figure(figsize=FIGSIZE, dpi=100)
    ax = fig.add_subplot()
    ax.plot(conc, [pk.response(c, ec50, emax, hill) for c in conc], color=ORAL, linewidth=2.0, label=f"agonist, EC50 = {ec50:g} {unit}")
    ax.axvline(ec50, color=ORAL, linewidth=0.8, linestyle=":")
    named = [plot_points.Point(
        "ec50", "ec50", "EC50", f"{ec50:g} {raw_unit}".rstrip(), (ec50, emax / 2), float(f"{ec50:g}"), emax / 2,
    )]
    if r > 1.0:
        ec_shift = ec50 * r
        ax.plot(
            conc,
            [pk.response(c, ec_shift, emax, hill) for c in conc],
            color=style.VERMILLION,
            linewidth=2.0,
            label=f"+ competitive antagonist {antagonist:g} {unit} (r = {_g3(r)})",
        )
        ax.axvline(ec_shift, color=style.VERMILLION, linewidth=0.9, linestyle=":")
        named.append(plot_points.Point(
            "ec50-shifted", "ec50", "EC50 with antagonist", f"{_g3(ec_shift)} {raw_unit}".rstrip(),
            (ec_shift, emax / 2), float(_g3(ec_shift)), emax / 2,
        ))
    ax.axhline(emax / 2, color=style.GUIDE, linewidth=0.9, linestyle="--")
    style.label_hline(ax, emax / 2, "50 %" if emax == 100 else "Emax / 2", style.META)

    ax.set_xscale("log")
    ax.set_xlim(10**lo, 10**hi)
    ax.set_ylim(0, emax * 1.03)
    ax.set_xlabel(f"Agonist concentration [{unit}] (log scale)")
    ax.set_ylabel("Response [% of Emax]" if emax == 100 else "Response")
    ax.set_title(f"Dose-response: {drug}" if drug else "Dose-response")
    _legend(ax)
    # Nur das grobe Gitter: 56 feine Linien der Log-Achse machten das Bild unruhig und das
    # SVG um ein Drittel größer, ohne dass man an ihnen etwas abliest.
    ax.grid(True, which="major")
    fig.tight_layout()
    plot_points.attach(
        fig, "dose_response", named, x={"name": "Agonist concentration", "unit": raw_unit},
        y=plot_points.axis("Response [% of Emax]" if emax == 100 else "Response"),
        # r aus derselben Zahl wie die Legende, nicht aus den gerundeten EC50-Werten
        delta=[{"symbol": "Dose ratio r", "text": _g3(r)}] if r > 1.0 else (),
    )
    return fig


@serial
def render_pk_png(**kwargs) -> bytes:
    return _fig_png(build_pk_figure(**kwargs))


@serial
def render_pk_svg(**kwargs) -> str:
    return _fig_svg(build_pk_figure(**kwargs))


@serial
def render_dose_response_png(**kwargs) -> bytes:
    return _fig_png(build_dose_response_figure(**kwargs))


@serial
def render_dose_response_svg(**kwargs) -> str:
    return _fig_svg(build_dose_response_figure(**kwargs))
