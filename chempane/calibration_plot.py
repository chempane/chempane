"""Kalibriergerade als Diagramm — Standards, Regressionsgerade, Unbekannte.

Nutzt bewusst `_fig_png`/`_fig_svg` aus `ph_plots`: Bildgröße, DPI, weisser
Hintergrund und die `svg.fonttype`-Regel (Text bleibt Text) sind damit
dieselben wie bei allen anderen matplotlib-Grafiken des Servers.
"""

from __future__ import annotations

from collections.abc import Sequence

from matplotlib.figure import Figure

from chempane import plot_points  # noqa: E402
from chempane import plot_style as style  # noqa: E402
from chempane.calibration import format_number, has_residual_scatter, standard_unit
from chempane.ph_plots import DPI, FIGSIZE, _fig_png, _fig_svg, safe_text  # noqa: F401
from chempane.plot_lock import serial  # noqa: E402

POINT_COLOR = style.BLUE
LINE_COLOR = style.INK
UNKNOWN_COLOR = style.VERMILLION


@serial
def build_figure(
    regression: dict,
    unknowns: Sequence[dict] = (),
    title: str = "",
    x_label: str = "Concentration",
    y_label: str = "Signal",
    diagnostics: bool = False,
    ratio: bool = False,
) -> Figure:
    raw_x_label, raw_y_label = x_label, y_label
    title, x_label, y_label = safe_text(title), safe_text(x_label), safe_text(y_label)
    if diagnostics:
        fig = Figure(figsize=(FIGSIZE[0], FIGSIZE[1] + 2), dpi=100)
        ax, residual = fig.subplots(2, 1, sharex=True, height_ratios=[3, 1])
        residual.axhline(0, color=LINE_COLOR, linewidth=1, linestyle="--")
        errors = regression["residuals"] if has_residual_scatter(regression) else [0.] * regression["n"]
        residual.scatter(regression["x"], errors, color=POINT_COLOR, s=28, zorder=3)
        residual.set_ylabel("Residuals")
        residual.set_xlabel(x_label)
        residual.spines[["top", "right"]].set_visible(False)
        residual.grid(True, linewidth=0.4, alpha=0.3)
    else:
        fig = Figure(figsize=FIGSIZE, dpi=100)
        ax = fig.add_subplot()

    x = regression["x"]
    y = regression["y"]

    # Die Gerade über den kalibrierten Bereich, plus etwas Luft — aber nur so
    # viel, dass nicht der Eindruck entsteht, dort sei noch gemessen worden.
    span = regression["x_max"] - regression["x_min"]
    pad = span * 0.05 if span else 1.0
    line_x = [regression["x_min"] - pad, regression["x_max"] + pad]
    line_y = [regression["slope"] * xi + regression["intercept"] for xi in line_x]
    # Stabile SVG-Kennung für die Kennwerte im Panel, auch bei Standardaddition.
    ax.plot(line_x, line_y, color=LINE_COLOR, linewidth=1.4, zorder=1, gid="chempane-calibration")

    addition = regression.get("addition_intercept")
    if addition is not None:
        ax.axhline(0, color=LINE_COLOR, linewidth=.7)
        ax.plot([addition, 0], [0, regression["intercept"]], color=UNKNOWN_COLOR, linestyle="--")
        ax.scatter([addition], [0], color=UNKNOWN_COLOR, marker="D", zorder=4,
                   label=f"x-intercept {format_number(addition)}")
    ax.scatter(x, y, s=42, color=POINT_COLOR, zorder=3, label="Standards" if addition is None else "Additions")

    labels: list = []
    # Bei vielen Proben würden Hilfslinien und Zahlen die Gerade verdecken.
    # Die Einzelwerte stehen weiterhin im Rechenweg.
    grouped = len(unknowns) > 6 and (diagnostics or any(u.get("has_recovery") for u in unknowns))
    if grouped:
        ax.scatter(
            [u["concentration"] for u in unknowns], [u["signal"] for u in unknowns],
            s=52, color=UNKNOWN_COLOR, marker="D", zorder=4, label="Samples",
        )
    for u in (() if grouped else unknowns):
        conc = u["concentration"]
        sig = u["signal"]
        # Ableselinien: waagerecht vom Signal, senkrecht zur Konzentration —
        # genau der Handgriff, den man sonst mit dem Lineal macht.
        ax.plot(
            [line_x[0], conc],
            [sig, sig],
            color=UNKNOWN_COLOR,
            linewidth=0.9,
            linestyle=":",
            zorder=2,
        )
        ax.plot(
            [conc, conc],
            [min(min(y), min(line_y)), sig],
            color=UNKNOWN_COLOR,
            linewidth=0.9,
            linestyle=":",
            zorder=2,
        )
        ax.scatter(
            [conc], [sig], s=52, color=UNKNOWN_COLOR, marker="D", zorder=4
        )
        labels.append((u, conc, sig))

    subtitle = f"{regression['equation']}    R² = {regression['r_squared']:.5f}"
    ax.set_title(f"{title}\n{subtitle}" if title else subtitle)
    if not diagnostics:
        ax.set_xlabel(x_label)
    ax.set_ylabel(y_label)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(True, linewidth=0.4, alpha=0.3)
    if unknowns and not grouped:
        ax.scatter([], [], s=52, color=UNKNOWN_COLOR, marker="D", label="Samples")
    ax.legend(frameon=False, loc="best")
    fig.tight_layout()
    _place_sample_labels(fig, ax, regression, x, y, line_x, labels)
    _name_points(fig, regression, unknowns, raw_x_label, raw_y_label, ratio)
    return fig


def _reading(u: dict) -> str:
    """Abgelesene Konzentration einer Probe, wie sie im Bild steht."""
    return u.get("display", format_number(u["concentration"], ".4g"))


def _shown(text: str) -> float:
    """„6.96 mg/L“ → 6.96: die Zahl so, wie sie angezeigt wird."""
    return float(text.split()[0].replace("−", "-"))


def _name_points(fig, regression: dict, unknowns: Sequence[dict], x_label: str, y_label: str,
                 ratio: bool) -> None:
    """Standards, Proben und der Achsenabschnitt der Standardaddition als benannte Punkte."""
    unit = standard_unit(x_label)
    # ratio: Mit innerem Standard tragen beide Achsen Verhältnisse zu ihm, keine Konzentration und kein Rohsignal.
    # Der Aufrufer sagt es; am Achsentext wäre es geraten, den darf der Nutzer frei wählen.
    signal_name = "signal ratio" if ratio else "signal"

    def amount(text: str) -> str:
        return f"ratio {text}" if ratio else f"{text} {unit}".rstrip()

    def signal(value: float) -> tuple[str, float]:
        # Ohne den Achsennamen des Nutzers: Er steht einmal im Block, nicht an bis zu 40 Punkten.
        text = format_number(value)
        return f"{signal_name} {text}", _shown(text)

    scatter = has_residual_scatter(regression)
    addition = regression.get("addition_intercept")
    name = "Standard" if addition is None else "Addition"
    # Proben zuerst: Um sie geht es beim Ablesen, und bis zu 20 Standards stünden sonst davor.
    named = []
    for i, u in enumerate(unknowns, start=1):
        level, sy = signal(u["signal"])
        text = _reading(u)
        named.append(plot_points.Point(
            f"sample{i}", "sample", f"Sample {u.get('sample_index', i)}",
            f"{text if 'display' in u else amount(text)} · {level}" + (" · extrapolated" if u.get("extrapolated") else ""),
            (u["concentration"], u["signal"]), _shown(text), sy, "Samples",
        ))
    if addition is not None:
        shown = format_number(addition)
        named.append(plot_points.Point(
            "x-intercept", "intercept", "x-intercept", amount(shown), (addition, 0.0), _shown(shown), 0.0,
        ))
    for i, (cx, cy, rest) in enumerate(zip(regression["x"], regression["y"], regression["residuals"]), start=1):
        shown, (level, sy) = format_number(cx), signal(cy)
        named.append(plot_points.Point(
            f"std{i}", "standard", f"{name} {i}",
            f"{amount(shown)} · {level} · residual {format_number(rest if scatter else 0.0, '.3g')}",
            (cx, cy), _shown(shown), sy, "Standards" if addition is None else "Additions",
        ))
    # Einheit in eckigen oder runden Klammern am Ende gehört nicht in den Namen
    x_name = plot_points.axis(x_label)["name"]
    if unit:
        x_name = x_name.removesuffix(f"({unit})").strip()
    plot_points.attach(
        fig, "calibration", named, x={"name": x_name, "unit": unit}, y=plot_points.axis(y_label),
        delta=[{"of": "x", "symbol": "Δ concentration ratio" if ratio else "Δ concentration"},
               {"of": "y", "symbol": f"Δ {signal_name}"}],
    )


def _corners(conc: float, line_x: list, rising: bool) -> list[tuple[int, int]]:
    """Ecken (dx, dy in Punkten), bevorzugte zuerst.

    Die Zahl gehört dorthin, wohin die Gerade nicht weiterläuft: steigt sie,
    rechts unten bzw. links oben; fällt sie, rechts oben bzw. links unten. In
    der rechten Hälfte nach links, damit nichts über den Achsenrand ragt.
    """
    right_half = conc > (line_x[0] + line_x[1]) / 2
    dx = -8 if right_half else 8
    dy = 8 if right_half == rising else -8
    return [(dx, dy), (-dx, -dy), (dx, -dy), (-dx, dy)]


def _place_sample_labels(fig, ax, regression, x, y, line_x, labels) -> None:
    """Probenzahlen setzen und im gerenderten Bild prüfen: frei von Gerade, Standards, Rand.

    Erst nach tight_layout, weil der Test in Pixeln rechnet. Passt keine Ecke,
    bleibt die bevorzugte (vorher: immer rechts oben, oft auf der Geraden).
    """
    if not labels:
        return
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    renderer = FigureCanvasAgg(fig).get_renderer()
    (line,) = [ln for ln in ax.lines if ln.get_zorder() == 1]
    line_path = line.get_path().transformed(line.get_transform())
    standards = ax.transData.transform(list(zip(x, y)))
    axes_box = ax.get_window_extent(renderer)
    marker_pad = 5 * fig.dpi / 72  # halber Markerdurchmesser plus Luft

    def free(box) -> bool:
        if line_path.intersects_bbox(box, filled=False):
            return False
        if box.x0 < axes_box.x0 or box.x1 > axes_box.x1 or box.y0 < axes_box.y0 or box.y1 > axes_box.y1:
            return False
        grown = box.padded(marker_pad)
        return not any(grown.contains(px, py) for px, py in standards)

    def put(text, conc, sig, dx, dy):
        return ax.annotate(
            text,
            xy=(conc, sig),
            xytext=(dx, dy),
            textcoords="offset points",
            ha="left" if dx > 0 else "right",
            va="bottom" if dy > 0 else "top",
            fontsize=style.NOTE,
            color=UNKNOWN_COLOR,
        )

    for u, conc, sig in labels:
        text = _reading(u) + (
            " (extrapolated)" if u.get("extrapolated") else ""
        )
        if "sample_index" in u:
            text = f"#{u['sample_index']}  {text}"
        candidates = _corners(conc, line_x, regression["slope"] >= 0)
        for dx, dy in candidates:
            ann = put(text, conc, sig, dx, dy)
            if free(ann.get_window_extent(renderer)):
                break
            ann.remove()
        else:
            put(text, conc, sig, *candidates[0])


@serial
def render_png(**kwargs) -> bytes:
    return _fig_png(build_figure(**kwargs))


@serial
def render_svg(**kwargs) -> str:
    return _fig_svg(build_figure(**kwargs))
