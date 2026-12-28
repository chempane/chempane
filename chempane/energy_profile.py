"""Energieprofil einer Reaktion: Energie gegen Reaktionskoordinate (matplotlib).

Konventionen, an der Quelle belegt (IUPAC Gold Book, Version 5.0.0, 2025):

- „reaction coordinate“ (R05168, doi:10.1351/goldbook.R05168): geometrischer
  Parameter, der den Fortschritt misst — im Diagramm nur die Abfolge, deshalb
  trägt die x-Achse keine Zahlen.
- „potential-energy profile“ (P04779): Kurve der potentiellen Energie entlang
  der Reaktionskoordinate; bei mehrstufigen Reaktionen die Folge der
  Koordinaten der Einzelschritte.
- „Gibbs energy diagram“ (G02630; Synonyme energy profile, free energy
  profile): Edukte, Übergangszustände, Zwischenstufen und Produkte in ihrer
  Reihenfolge, „often connected by a smooth curve“, obwohl nur Maxima und
  Minima messbar sind; die Abszisse ist „usually undefined“. Daraus: glatte
  Kurve mit waagrechter Tangente an jedem stationären Punkt, kein Überschwingen.
  Derselbe Eintrag warnt: der höchste Punkt ist nicht unbedingt der ÜZ des
  geschwindigkeitsbestimmenden Schritts.
- „transition state“ (T06468): Zustand höherer Gibbs-Energie zwischen Edukten
  und Produkten — die Maxima, markiert mit ‡.
- „activation energy“ (A00102): Eₐ ist empirisch (Arrhenius); für Schwellen auf
  Energieflächen „requires careful definition“. Hier heißt Eₐ die Höhe eines
  Übergangszustands über dem vorhergehenden Minimum desselben Schritts.
- „Gibbs energy of activation“ (G02631) und „transition state theory“
  (T06470): IUPAC schreibt Δ‡G bzw. Δ‡H; Diagramm und Text nutzen die
  Lehrbuchform ΔG‡/ΔH‡ (Auftrag), gemeint ist dieselbe Größe.
- „rate-controlling step“ (R05139) mit „rate-determining step“ (R05140) als
  Synonym: Zweistufenfall A + B ⇌ C, C + D → P. Ist von C aus der Rückweg
  leichter als der Weg nach vorn (Vorgleichgewicht), bestimmt Schritt 2 —
  auch wenn Schritt 1 die größere Einzelbarriere hat.

Geschwindigkeitsbestimmend ist deshalb der Schritt, dessen Übergangszustand am
höchsten über dem tiefsten Zustand VOR ihm liegt. Für den Zweistufenfall ist
das genau R05139; für eine Zwischenstufe unter den Edukten folgt es dem
„energetic span model“ (Acc. Chem. Res. 2011, 44, 101–110,
doi:10.1021/ar1000956: ÜZ nach der Zwischenstufe → Spanne = ÜZ − Zwischenstufe).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import matplotlib

matplotlib.use("Agg")

from matplotlib.figure import Figure  # noqa: E402

from chempane import plot_points  # noqa: E402
from chempane import plot_style as style  # noqa: E402
from chempane.ph_plots import FIGSIZE, _fig_png, _fig_svg, safe_text  # noqa: E402
from chempane.plot_lock import serial  # noqa: E402

CURVE = "#1a1a1a"
CATALYZED = style.GREEN
BARRIER = style.VERMILLION
DELTA = style.BLUE
REFERENCE = "#9a9a9a"
# Stützstellen je Abschnitt zwischen zwei stationären Punkten
SEGMENT_POINTS = 60
# Waagrechte Schultern vor den Edukten und nach den Produkten (in Punktabständen)
SHOULDER = 0.35
MAX_POINTS = 15
TOL = 1e-9

# Größe → (Achsentitel, Symbol, Barriere Mathtext, Barriere Text, Δ Mathtext, Δ Text)
QUANTITIES = {
    "E": ("Potential energy", "E", r"$E_\mathrm{a}$", "Eₐ", r"$\Delta E$", "ΔE"),
    "H": ("Enthalpy", "H", r"$\Delta H^{\ddagger}$", "ΔH‡", r"$\Delta H$", "ΔH"),
    "G": ("Gibbs energy", "G", r"$\Delta G^{\ddagger}$", "ΔG‡", r"$\Delta G$", "ΔG"),
}

# Lehrbuch-Vorlagen ohne Zahlen. Die Werte sind nur die Form der Kurve; sie
# erscheinen weder auf der Achse noch an einem Pfeil noch in den Notizen.
TEMPLATES: dict[str, dict] = {
    "exothermic": {
        "energies": [0, 70, -40],
        "labels": ["Reactants", "Transition state", "Products"],
        "description": "Exothermic one-step reaction",
        "note": "One transition state, no intermediate.",
    },
    "endothermic": {
        "energies": [0, 80, 35],
        "labels": ["Reactants", "Transition state", "Products"],
        "description": "Endothermic one-step reaction",
        "note": "One transition state, no intermediate.",
    },
    "sn1_e1": {
        "energies": [0, 80, 45, 58, -15],
        "labels": ["R–X", "TS1", "Carbocation R⁺ + X⁻", "TS2", "Products"],
        "description": "Two steps via a carbocation (SN1/E1)",
        "note": (
            "Step 1 (ionization to the carbocation) has the higher barrier and is "
            "rate-determining; step 2 (attack of the nucleophile in SN1, loss of H⁺ "
            "in E1) is fast."
        ),
    },
    "sn2_e2": {
        "energies": [0, 75, -30],
        "labels": ["Reactants", "Concerted TS", "Products"],
        "description": "One concerted step (SN2/E2)",
        "note": (
            "One concerted step: bonds break and form together through a single "
            "transition state, no intermediate."
        ),
    },
    "catalysis": {
        "energies": [0, 90, -30],
        "labels": ["Reactants", "TS (uncatalyzed)", "Products"],
        "catalyzed": [0, 55, 15, 45, -30],
        "description": "Uncatalyzed vs. catalyzed path",
        "note": (
            "The catalyst opens another path with a lower highest barrier; reactants, "
            "products and the overall energy change stay the same."
        ),
    },
}


@dataclass(frozen=True)
class Analysis:
    barriers: list[float]  # je Schritt: ÜZ über dem vorhergehenden Minimum
    delta: float  # Produkte − Edukte
    rate_determining: list[int]  # 1-basierte Schrittnummern (mehrere bei Gleichstand)
    span: float  # Höhe des bestimmenden ÜZ über dem tiefsten Zustand vor ihm


def fmt(value: float) -> str:
    """Zahl für Text und Bild: höchstens vier Stellen, echtes Minuszeichen."""
    text = f"{value:.4g}"
    return "0" if text == "-0" else text.replace("-", "−")


def check_profile(energies: list[float], name: str = "energies") -> None:
    """Minimum, Maximum, Minimum … — sonst ein Fehler, der die Stelle nennt."""
    if any(not isinstance(e, (int, float)) or not math.isfinite(e) for e in energies):
        raise ValueError(f"{name} must be finite numbers; got {list(energies)}.")
    n = len(energies)
    if n < 3 or n % 2 == 0:
        raise ValueError(
            f"{name} needs an odd number of points — reactants, then a transition state "
            f"and a minimum for every step, ending with the products (3, 5, 7 …); got {n}."
        )
    if n > MAX_POINTS:
        raise ValueError(f"{name}: at most {MAX_POINTS} points (7 steps) stay legible; got {n}.")
    for i in range(1, n - 1):
        left, here, right = energies[i - 1], energies[i], energies[i + 1]
        if i % 2 == 1 and not (here > left and here > right):
            raise ValueError(
                f"{name}: point {i + 1} ({fmt(here)}) should be a transition state, a maximum "
                f"above both neighbours ({fmt(left)} and {fmt(right)}). The points must "
                "alternate: minimum, maximum, minimum …"
            )
        if i % 2 == 0 and not (here < left and here < right):
            raise ValueError(
                f"{name}: point {i + 1} ({fmt(here)}) should be an intermediate, a minimum "
                f"below both neighbours ({fmt(left)} and {fmt(right)}). The points must "
                "alternate: minimum, maximum, minimum …"
            )


def analyze(energies: list[float]) -> Analysis:
    check_profile(energies)
    barriers = [energies[i] - energies[i - 1] for i in range(1, len(energies), 2)]
    spans = []
    for i in range(1, len(energies), 2):
        lowest_before = min(energies[j] for j in range(0, i, 2))
        spans.append(energies[i] - lowest_before)
    top = max(spans)
    rds = [k + 1 for k, s in enumerate(spans) if abs(s - top) <= TOL]
    return Analysis(barriers=barriers, delta=energies[-1] - energies[0], rate_determining=rds, span=top)


def default_labels(n: int) -> list[str]:
    if n == 3:
        return ["Reactants", "TS", "Products"]
    labels = ["Reactants"]
    for i in range(1, n - 1):
        labels.append(f"TS{(i + 1) // 2}" if i % 2 == 1 else f"I{i // 2}")
    return [*labels, "Products"]


def _smoothstep(t: float) -> float:
    # Kubisch, Steigung 0 an beiden Enden, monoton dazwischen: kein Überschwingen.
    return t * t * (3 - 2 * t)


def curve(energies: list[float], span_x: float | None = None) -> tuple[list[float], list[float]]:
    """Glatte Kurve durch die Punkte, gleichmäßig über [0, span_x] verteilt, mit Schultern."""
    n = len(energies)
    width = (n - 1) if span_x is None else span_x
    step = width / (n - 1)
    xs = [-SHOULDER, 0.0]
    ys = [energies[0], energies[0]]
    for i in range(n - 1):
        x0, y0, y1 = i * step, energies[i], energies[i + 1]
        for k in range(1, SEGMENT_POINTS + 1):
            t = k / SEGMENT_POINTS
            # Endpunkt exakt setzen, nicht über Gleitkomma-Summen annähern
            xs.append((i + 1) * step if k == SEGMENT_POINTS else x0 + t * step)
            ys.append(y1 if k == SEGMENT_POINTS else y0 + (y1 - y0) * _smoothstep(t))
    xs.append(width + SHOULDER)
    ys.append(energies[-1])
    return xs, ys


def _is_ts(i: int) -> bool:
    return i % 2 == 1


@serial
def build_figure(
    energies: list[float],
    labels: list[str],
    catalyzed: list[float] | None = None,
    quantity: str = "E",
    unit: str = "kJ/mol",
    title: str = "",
    schematic: bool = False,
) -> Figure:
    axis_name, symbol, barrier_tex, _, delta_tex, _ = QUANTITIES[quantity]
    raw_labels, raw_unit = labels, unit
    unit = safe_text(unit)
    labels = [safe_text(label) for label in labels]
    n = len(energies)
    last = n - 1
    lo, hi = min(energies + (catalyzed or [])), max(energies + (catalyzed or []))
    height = hi - lo or 1.0

    def value(v: float) -> str:
        return "" if schematic else f"\n{fmt(v)} {unit}".rstrip()

    fig = Figure(figsize=FIGSIZE, dpi=100)
    ax = fig.add_subplot()

    xs, ys = curve(energies)
    main_label = None
    if catalyzed:
        main_label = "uncatalyzed"
    ax.plot(xs, ys, color=CURVE, linewidth=2.2, gid="profile", label=main_label, zorder=3)

    a = analyze(energies)
    # Barriere-Beschriftungen werden erst nach dem Layout gesetzt (_place_labels):
    # (x des Pfeils, unteres Niveau, oberes Niveau, Text, Farbe, gid)
    pending: list[tuple] = []

    # Eₐ je Schritt: gestrichelte Bezugslinie vom vorhergehenden Minimum bis unter den ÜZ,
    # Doppelpfeil von dort bis zum ÜZ, Beschriftung links im Inneren des Buckels.
    for k, i in enumerate(range(1, n, 2), start=1):
        y_min, y_ts = energies[i - 1], energies[i]
        ax.hlines(y_min, i - 1, i, colors=REFERENCE, linestyles="--", linewidth=0.9, zorder=1)
        ax.annotate(
            "", xy=(i, y_ts), xytext=(i, y_min), gid=f"barrier-{k}",
            arrowprops={"arrowstyle": "<|-|>", "color": BARRIER, "lw": 1.3,
                        "shrinkA": 0, "shrinkB": 0, "mutation_scale": 12},
            zorder=4,
        )
        pending.append((i, y_min, y_ts, f"{barrier_tex}{value(y_ts - y_min)}", BARRIER, f"barrier-{k}-label"))

    # Δ: Eduktniveau gestrichelt bis rechts neben die Produkte, Pfeil zwischen beiden Niveaus.
    x_delta = last + 0.5
    if abs(a.delta) > TOL:
        ax.hlines(energies[0], 0, x_delta, colors=REFERENCE, linestyles="--", linewidth=0.9, zorder=1)
        ax.hlines(energies[-1], last, x_delta, colors=REFERENCE, linestyles="--", linewidth=0.9, zorder=1)
        ax.annotate(
            "", xy=(x_delta, energies[-1]), xytext=(x_delta, energies[0]), gid="delta",
            arrowprops={"arrowstyle": "<|-|>", "color": DELTA, "lw": 1.3,
                        "shrinkA": 0, "shrinkB": 0, "mutation_scale": 12},
            zorder=4,
        )
        ax.text(
            x_delta + 0.07, (energies[0] + energies[-1]) / 2, f"{delta_tex}{value(a.delta)}",
            ha="left", va="center", color=DELTA, fontsize=style.TICK, gid="delta-label",
        )

    # Stationäre Punkte: Namen über den Maxima (mit ‡), unter den Minima.
    for i, (e, label) in enumerate(zip(energies, labels)):
        if _is_ts(i):
            text = label if "‡" in label else f"{label} ‡"
            ax.annotate(text, (i, e), textcoords="offset points", xytext=(0, 7),
                        ha="center", va="bottom", fontsize=style.TICK, zorder=6)
        else:
            ax.plot([i], [e], marker="o", markersize=3.5, color=CURVE, zorder=4)
            ax.annotate(label, (i, e), textcoords="offset points", xytext=(0, -8),
                        ha="center", va="top", fontsize=style.TICK, zorder=6,
                        bbox={"boxstyle": "round,pad=0.1", "fc": "white", "ec": "none", "alpha": 0.85})

    if catalyzed:
        cxs, cys = curve(catalyzed, span_x=last)
        ca = analyze(catalyzed)
        ax.plot(cxs, cys, color=CATALYZED, linewidth=2.0, linestyle="--", gid="profile-catalyzed",
                label="catalyzed", zorder=3)
        # Ein Pfeil: der bestimmende Übergangszustand des katalysierten Wegs über dem
        # tiefsten Zustand davor. Die Einzelbarrieren stehen in den Notizen.
        step_x = last / (len(catalyzed) - 1)
        k = ca.rate_determining[0]
        i = 2 * k - 1
        j = min(range(0, i, 2), key=lambda m: catalyzed[m])
        x_arrow = i * step_x
        if any(abs(x_arrow - t) < 0.2 for t in range(1, n, 2)):
            x_arrow += 0.18
        ax.hlines(catalyzed[j], j * step_x, x_arrow, colors=CATALYZED, linestyles=":", linewidth=0.9, zorder=1)
        ax.annotate(
            "", xy=(x_arrow, catalyzed[i]), xytext=(x_arrow, catalyzed[j]), gid="barrier-catalyzed",
            arrowprops={"arrowstyle": "<|-|>", "color": CATALYZED, "lw": 1.3,
                        "shrinkA": 0, "shrinkB": 0, "mutation_scale": 12},
            zorder=4,
        )
        # Liegt der tiefste Zustand nicht direkt vor dem ÜZ, ist es keine Schrittbarriere
        # mehr, sondern die effektive Barriere (energetic span) — so beschriftet.
        kind = ", cat." if j == i - 1 else " eff., cat."
        pending.append((x_arrow, catalyzed[j], catalyzed[i], f"{barrier_tex}{kind}{value(ca.span)}",
                        CATALYZED, "barrier-catalyzed-label"))
        ax.legend(frameon=False, loc="upper right")

    ax.set_xlim(-SHOULDER - 0.25, last + 1.45)
    ax.set_ylim(lo - 0.2 * height, hi + 0.18 * height)
    ax.set_xticks([])
    ax.set_xlabel("Reaction coordinate")
    if schematic:
        ax.set_yticks([])
        ax.set_ylabel(f"{axis_name} {symbol}")
    else:
        ax.set_ylabel(f"{axis_name} {symbol} [{unit}]" if unit else f"{axis_name} {symbol}")
        ax.grid(True, axis="y", linewidth=0.4, alpha=0.3)
    head = safe_text(title) or "Energy profile"
    ax.set_title(f"{head}\nschematic, not to scale" if schematic else head)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    _place_labels(fig, ax, pending)
    _name_points(fig, energies, raw_labels, catalyzed, quantity, raw_unit, schematic)
    return fig


def _name_points(fig, energies, labels, catalyzed, quantity, unit, schematic) -> None:
    """Stationäre Punkte als benannte Punkte, der katalysierte Weg als eigene Gruppe.

    Eine Vorlage hat keine Energiewerte: Ihre Zahlen formen nur die Kurve und stehen deshalb auch
    hier nirgends. Die Werte des Nutzers bleiben ungerundet, damit die Differenz im Panel dieselbe
    Zahl ergibt wie die Barriere im Bild (beide aus den vollen Werten, dann vier Stellen).
    """
    axis_name, symbol, *_, delta = QUANTITIES[quantity]
    last = len(energies) - 1

    def kind(i: int, n: int) -> str:
        return "reactants" if i == 0 else "products" if i == n - 1 else "ts" if _is_ts(i) else "intermediate"

    def text(value: float) -> str:
        return "schematic" if schematic else f"{value:.12g} {unit}".rstrip().replace("-", "−", value < 0)

    def point(prefix, i, n, x, value, label, group):
        return plot_points.Point(f"{prefix}{i + 1}", kind(i, n), label, text(value), (x, value),
                                 y=None if schematic else float(value), group=group)

    own = "uncatalyzed" if catalyzed else ""
    # Eine leere Beschriftung bleibt im Bild leer; der Knopf braucht trotzdem einen Namen.
    spare = default_labels(len(energies))
    named = [point("p", i, len(energies), i, e, labels[i] if labels[i].strip() else spare[i], own)
             for i, e in enumerate(energies)]
    if catalyzed:
        n = len(catalyzed)
        names = default_labels(n)
        # Edukte und Produkte sind dieselben Punkte wie auf dem unkatalysierten Weg
        named += [point("cat", i, n, i * last / (n - 1), e, f"Cat. {names[i]}", "catalyzed")
                  for i, e in enumerate(catalyzed) if 0 < i < n - 1]
    plot_points.attach(
        fig, "energy", named, x={"name": "Reaction coordinate", "unit": ""},
        y={"name": f"{axis_name} {symbol}", "unit": "" if schematic else unit},
        delta=() if schematic else [{"of": "y", "symbol": delta, "sig": 4}], schematic=schematic,
    )


# Kandidaten für eine Barriere-Beschriftung: Seite des Pfeils und Höhe als Anteil
# der Pfeillänge. Gewählt wird der erste, dessen Kasten keine Kurve, keinen Pfeil
# und keine andere Beschriftung berührt — sonst verdeckt der weiße Kasten Linien.
_LABEL_CANDIDATES = [(side, f) for f in (0.35, 0.5, 0.22, 0.65, 0.8, 0.12) for side in ("left", "right")]


def _place_labels(fig: Figure, ax, pending: list[tuple]) -> None:
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    FigureCanvasAgg(fig)
    renderer = fig.canvas.get_renderer()
    to_px = ax.transData.transform
    obstacles = []
    for line in ax.lines:
        obstacles.extend(to_px(list(zip(line.get_xdata(), line.get_ydata()))))
    for x, y0, y1, *_ in pending:
        obstacles.extend(to_px([(x, y0 + (y1 - y0) * t / 30) for t in range(31)]))
    boxes = [t.get_window_extent(renderer) for t in ax.texts if t.get_text()]

    def free(bbox) -> bool:
        padded = bbox.padded(3)
        if any(padded.contains(px, py) for px, py in obstacles):
            return False
        return not any(padded.overlaps(b) for b in boxes)

    for x, y0, y1, text, color, gid in pending:
        first = None
        for side, f in _LABEL_CANDIDATES:
            dx = -0.04 if side == "left" else 0.04
            label = ax.text(
                x + dx, y0 + f * (y1 - y0), text, ha="right" if side == "left" else "left",
                va="center", color=color, fontsize=style.TICK, gid=gid, zorder=5,
                bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none", "alpha": 0.85},
            )
            bbox = label.get_window_extent(renderer)
            if free(bbox):
                break
            if first is None:
                first = (side, f)
            label.remove()
        else:
            # Kein freier Platz: der bevorzugte Kandidat, lesbar dank Hintergrund
            side, f = first
            dx = -0.04 if side == "left" else 0.04
            label = ax.text(
                x + dx, y0 + f * (y1 - y0), text, ha="right" if side == "left" else "left",
                va="center", color=color, fontsize=style.TICK, gid=gid, zorder=5,
                bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none", "alpha": 0.85},
            )
            bbox = label.get_window_extent(renderer)
        boxes.append(bbox)


def template_kwargs(template: str) -> dict:
    t = TEMPLATES[template]
    return {
        "energies": list(t["energies"]),
        "labels": list(t["labels"]),
        "catalyzed": list(t["catalyzed"]) if "catalyzed" in t else None,
        "schematic": True,
    }


@serial
def render_png(**kwargs) -> bytes:
    return _fig_png(build_figure(**kwargs))


@serial
def render_svg(**kwargs) -> str:
    return _fig_svg(build_figure(**kwargs))
