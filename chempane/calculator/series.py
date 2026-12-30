"""Endpoints and rate laws for measured laboratory series."""

from dataclasses import dataclass
from math import exp, fsum, isclose, log, ulp
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from chempane.calculator.schema import without_titles
from chempane.calculator.working import Caution, Step, Working

_Positive = Annotated[float, Field(ge=1e-20, le=1e30)]
_Axis = Annotated[float, Field(ge=0, le=1e12)]
_Signal = Annotated[float, Field(ge=-1e15, le=1e15)]
_Window = Annotated[list[_Axis], Field(min_length=2, max_length=2)]


class _Series(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False, json_schema_extra=without_titles)


class _Titration(_Series):
    volumes_ml: list[_Axis] = Field(min_length=3, max_length=200)


class TitrationDerivative(_Titration):
    """Largest absolute first difference per mL within an optional [min, max] volume window."""

    method: Literal["titration_derivative"]
    signals: list[_Signal] = Field(min_length=4, max_length=200)
    window_ml: _Window | None = None


class TitrationSecondDerivative(_Titration):
    """Second-derivative zero crossing next to the steepest step, linearly interpolated."""

    method: Literal["titration_second_derivative"]
    volumes_ml: list[_Axis] = Field(min_length=5, max_length=200)
    signals: list[_Signal] = Field(min_length=5, max_length=200)
    window_ml: _Window | None = None


class TitrationIntersection(_Titration):
    """Two linear limbs. Supply initial_ml only to correct raw signals for dilution."""

    method: Literal["titration_intersection"]
    signals: list[_Signal] = Field(min_length=6, max_length=200)
    first_ml: _Window
    second_ml: _Window
    initial_ml: _Positive | None = None


class GranTitration(_Titration):
    """Pre-equivalence Gran extrapolation in a selected linear range."""

    method: Literal["gran_titration"]
    branch: Literal["strong_acid", "strong_base", "weak_acid"]
    ph: list[Annotated[float, Field(ge=-5, le=25)]] = Field(
        min_length=3, max_length=200
    )
    initial_ml: _Positive
    window_ml: _Window


class KineticSeries(_Series):
    """Reactant disappearance. Select order 0, 1 or 2."""

    method: Literal["kinetics"]
    order: int = Field(ge=0, le=2)
    time_s: list[_Axis] = Field(min_length=3, max_length=200)
    concentration_mol_l: list[_Positive] = Field(min_length=3, max_length=200)


class ArrheniusSeries(_Series):
    """Rate constants for the same reaction in consistent units."""

    method: Literal["arrhenius"]
    temperature_k: list[Annotated[float, Field(ge=1e-3, le=1e6)]] = Field(
        min_length=2, max_length=200
    )
    rate_constants: list[_Positive] = Field(min_length=2, max_length=200)


SeriesRequest = (
    TitrationDerivative
    | TitrationSecondDerivative
    | TitrationIntersection
    | GranTitration
    | KineticSeries
    | ArrheniusSeries
)


@dataclass(frozen=True)
class _Fit:
    slope: float
    intercept: float
    equation: str
    caution: str = ""


def _fit(x, y):
    n = len(x)
    cx, cy = fsum(x) / n, fsum(y) / n
    sxx = fsum((i - cx) ** 2 for i in x)
    if max(x) - min(x) <= max(1e-15, 16 * ulp(max(x))):
        raise ValueError("The chosen x range is too narrow for a linear fit.")
    slope = fsum((i - cx) * (j - cy) for i, j in zip(x, y)) / sxx
    intercept = cy - slope * cx
    text, caution = f"n = {n}, y = {slope:.6g} x {intercept:+.6g}", ""
    if n > 2:
        ss = fsum((j - cy) ** 2 for j in y)
        residual = fsum((j - slope * i - intercept) ** 2 for i, j in zip(x, y))
        if ss:
            r2 = 1 - residual / ss
            text += f", R² = {r2:.6g}"
            if r2 < 0.99:
                caution = "Check the fit and residuals before using the estimate."
        else:
            text += ", constant signal"
    else:
        caution = "Two points cannot test linearity."
    return _Fit(slope, intercept, text, caution)


def _window(x, y, window, minimum=3):
    low, high = window if window is not None else (x[0], x[-1])
    points = [(i, j) for i, j in zip(x, y) if low <= i <= high]
    if len(points) < minimum:
        raise ValueError(
            f"Select an increasing volume range containing at least {minimum} points."
        )
    return zip(*points)


def _add_fit(w: Working, template: str, fit: _Fit, title: str, **steps: Step) -> None:
    """Zeile mit Ausgleichsgerade `{fit.shown}`; ein schlechter oder ungeprüfter Fit steht oben als Warnung."""
    w.add(template, **steps, fit=Step(title=title, value=fit.equation))
    if fit.caution:
        w.also(Caution(fit.caution), join=". ")


def _derivative(q) -> Working:
    x, y = _window(q.volumes_ml, q.signals, q.window_ml, 4)
    i, d = _steepest(x, y)
    mid = (x[i] + x[i + 1]) / 2
    w = Working("First-derivative endpoint")
    w.say(f"Maximum |Δsignal/ΔV| occurs from {x[i]:.9g} to {x[i + 1]:.9g} mL.")
    w.eq(Step("Signed slope", put=f"({y[i + 1]:.6g} − ({y[i]:.6g})) / ({x[i + 1]:.9g} − {x[i]:.9g})", value=d[i],
              fmt="{:.6g} per mL"), after=".")
    w.eq(Step("Endpoint estimate at interval midpoint", value=mid, fmt="{:.9g} mL"), bold=True, after=".")
    w.also("Check for other transitions. Resolution is limited by the step size.")
    return w


def _steepest(x, y, *, interpolate=False):
    """Index des isoliert steilsten Innenintervalls und die ersten Differenzen."""
    d = [(y[i + 1] - y[i]) / (x[i + 1] - x[i]) for i in range(len(x) - 1)]
    peak = max(map(abs, d))
    # Bei der Interpolation dürfen benachbarte Intervalle fast gleich steil sein.
    # Getrennte Spitzen und ein flaches Maximum bleiben mehrdeutig.
    if interpolate:
        steep = [i for i, v in enumerate(d) if abs(v) >= 0.5 * peak]
        if steep[-1] - steep[0] + 1 != len(steep):
            raise ValueError("Select one transition with window_ml.")
    threshold = (1 - 1e-12 if interpolate else 0.95) * peak
    candidates = [i for i, v in enumerate(d) if abs(v) >= threshold]
    if interpolate and len(candidates) == 2:
        i, j = candidates
        # Eine einzelne Null der zweiten Differenz ist bei gleich steilen
        # Nachbarn zulässig, wenn beide Flanken zum Maximum hin ansteigen.
        if j == i + 1 and i >= 2 and j + 2 < len(d):
            sign = 1 if d[i] > 0 else -1
            a, b, c, e, f, g = (sign * v for v in d[i-2:j+3])
            if 0 <= a < b < c and e > f > g >= 0:
                return i, d
    if not peak or len(candidates) != 1 or candidates[0] in (0, len(d) - 1):
        raise ValueError(
            "No isolated interior slope maximum. Narrow the window or collect more points."
        )
    i = candidates[0]
    if min(d[i - 1] * d[i], d[i + 1] * d[i]) < 0:
        raise ValueError("Signal reverses near the steepest step. Inspect the readings.")
    return i, d


def _second_derivative(q: TitrationSecondDerivative) -> Working:
    # Erste Ableitung in den Intervallmitten m, zweite in den Mitten p zwischen ihnen.
    # Bei gleichen Schritten ist p = V selbst und die Formel die klassische
    # V = V_k + ΔV · Δ²E_k / (Δ²E_k − Δ²E_k+1); ungleiche Schritte rechnen mit p.
    x, y = _window(q.volumes_ml, q.signals, q.window_ml, 5)
    i, d = _steepest(x, y, interpolate=True)
    sign = 1 if d[i] > 0 else -1
    m = [(x[k] + x[k + 1]) / 2 for k in range(len(x) - 1)]
    w = Working("Second-derivative endpoint")
    if isclose(d[i], d[i + 1], rel_tol=1e-12):
        end = (m[i] + m[i + 1]) / 2
        w.say(f"Adjacent slopes at {m[i]:.9g} and {m[i + 1]:.9g} mL agree at {d[i]:.6g} per mL.")
        w.say("The second difference is zero between opposite signs.")
        w.eq(Step("V", put=f"({m[i]:.9g} + {m[i + 1]:.9g}) / 2", value=end, fmt="{:.9g} mL"), bold=True, after=".")
        return w
    s1 = sign * (d[i] - d[i - 1]) / (m[i] - m[i - 1])
    s2 = sign * (d[i + 1] - d[i]) / (m[i + 1] - m[i])
    p1, p2 = (m[i - 1] + m[i]) / 2, (m[i] + m[i + 1]) / 2
    if not (s1 > 0 > s2):
        raise ValueError("The second derivative does not change sign at the steepest step.")
    end = p1 + (p2 - p1) * s1 / (s1 - s2)
    w.add("{s.title}: {s.symbol} = {s.shown}.", s=Step(
        "Δsignal/ΔV", title=f"Steepest step from {x[i]:.9g} to {x[i + 1]:.9g} mL", value=d[i], fmt="{:.6g} per mL"))
    w.add("{s.title}: {s.shown}.", s=Step(title="Second derivative (sign of a rising step)",
                                         value=f"{s1:.6g} at {p1:.9g} mL, {s2:.6g} at {p2:.9g} mL"))
    w.eq(Step("V", put=f"{p1:.9g} + ({p2:.9g} − {p1:.9g}) × {s1:.6g} / ({s1:.6g} − ({s2:.6g}))", value=end, fmt="{:.9g} mL"),
         bold=True, after=".")
    w.say("Linear interpolation of the zero crossing. Assumes one inflection in the window; "
          "check for other transitions.")
    return w


def _intersection(q) -> Working:
    if q.first_ml[1] >= q.second_ml[0]:
        raise ValueError("Select two nonoverlapping ranges in increasing order.")
    y = q.signals
    w = Working("Two-line endpoint")
    if q.initial_ml is not None:
        y = [s * (q.initial_ml + v) / q.initial_ml for v, s in zip(q.volumes_ml, y)]
        w.say(f"Dilution correction: y = signal × ({q.initial_ml:g} + V) / {q.initial_ml:g}, V in mL.")
    x1, y1 = _window(q.volumes_ml, y, q.first_ml)
    x2, y2 = _window(q.volumes_ml, y, q.second_ml)
    a, b = _fit(x1, y1), _fit(x2, y2)
    if isclose(a.slope, b.slope, rel_tol=1e-8):
        raise ValueError(
            "Parallel or nearly parallel limbs do not define a reliable endpoint."
        )
    end = (b.intercept - a.intercept) / (a.slope - b.slope)
    if not x1[-1] <= end <= x2[0]:
        # Bei ähnlichen Steigungen verstärkt die Division Rundungsfehler.
        # Deshalb die Abweichung am nächsten Rand in Signaleinheiten prüfen.
        edge = x1[-1] if end < x1[-1] else x2[0]
        scale = max(abs(a.intercept), abs(b.intercept), max(map(abs, y1 + y2)))
        if abs((end - edge) * (a.slope - b.slope)) > 8 * ulp(scale):
            raise ValueError("Intersection lies outside the gap between the fitted limbs. Omit points near the bend.")
        end = edge
    _add_fit(w, "{fit.title}: {fit.shown}", a, "First limb")
    _add_fit(w, "{fit.title}: {fit.shown}", b, "Second limb")
    w.eq(Step("V", "(b₂ − b₁) / (a₁ − a₂)", value=end, fmt="{:.9g} mL"), bold=True, after=".")
    return w


def _gran(q) -> Working:
    x, ph = _window(q.volumes_ml, q.ph, q.window_ml)
    if q.branch == "weak_acid":
        if not x[0]:
            raise ValueError("Select the buffer region after the first addition.")
        y = [v * 10 ** (-p) for v, p in zip(x, ph)]
        formula = "V × 10^(−pH)"
    else:
        # Für Basen ist 10^pH proportional zu a(OH−) bei konstantem pKw.
        sign = 1 if q.branch == "strong_base" else -1
        y = [(q.initial_ml + v) * 10 ** (sign * p) for v, p in zip(x, ph)]
        formula = f"({q.initial_ml:g} + V) × 10^({'pH' if sign == 1 else '−pH'})"
    fit = _fit(x, y)
    if fit.slope >= 0 or abs(fit.slope) * (x[-1] - x[0]) <= 1e-9 * max(y):
        raise ValueError("Expected a falling pre-equivalence Gran function.")
    end = -fit.intercept / fit.slope
    if end <= x[-1]:
        raise ValueError("The endpoint must follow the fitted range.")
    w = Working("Gran endpoint")
    _add_fit(w, "{f.symbol} = {f.formula}, {f.note}. {fit.title}: {fit.shown}", fit, "Pre-equivalence fit of F against V",
             f=Step("F", formula, note="V in mL"))
    w.eq(Step("V", "−b / a", value=end, fmt="{:.9g} mL"), bold=True, after=".")
    w.also("Check linearity and stable activity coefficients.")
    return w


def _kinetics(q) -> Working:
    c = q.concentration_mol_l
    y = [v if q.order == 0 else log(v) if q.order == 1 else 1 / v for v in c]
    fit = _fit(q.time_s, y)
    k = fit.slope if q.order == 2 else -fit.slope
    if k <= 0 or (q.order != 1 and fit.intercept <= 0):
        raise ValueError(
            "The chosen order requires reactant decay and a positive fitted initial concentration."
        )
    if q.order == 1 and not -700 <= fit.intercept <= 700:
        raise ValueError(
            "Cannot extrapolate to time zero. Measure closer to the start."
        )
    if q.order == 0:
        start, units, formula, half, expr = (
            fit.intercept,
            "mol/L/s",
            "c = c₀ − kt",
            fit.intercept / (2 * k),
            "c₀/(2k)",
        )
    elif q.order == 1:
        start, units, formula, half, expr = (
            exp(fit.intercept),
            "s⁻¹",
            "ln c = ln c₀ − kt",
            log(2) / k,
            "ln 2/k",
        )
    else:
        start, units, formula = 1 / fit.intercept, "L/mol/s", "1/c = 1/c₀ + kt"
        half, expr = 1 / (k * start), "1/(kc₀)"
    w = Working(f"Order {q.order} kinetics")
    _add_fit(w, "{r.formula}. {fit.title}: {fit.shown}", fit, "Fit with x = t in seconds", r=Step(formula=formula, title="Rate law"))
    w.add("{c.symbol} = {c.shown}. **{k.symbol} = {k.shown}**.", results=("k",),
          c=Step("Fitted c₀", value=start, fmt="{:.6g} mol/L"), k=Step("k", value=k, fmt=f"{{:.6g}} {units}"))
    w.add("{h.title}: {h.formula} = **{h.shown}**.", results=("h",),
          h=Step(title="Half-life from fitted c₀", formula=expr, value=half, fmt="{:.6g} s"))
    w.also("Assumes a single decay law. Inspect residuals on the original concentration scale.")
    return w


def _arrhenius(q) -> Working:
    fit = _fit([1 / t for t in q.temperature_k], [log(k) for k in q.rate_constants])
    energy = -fit.slope * 8.31446261815324 / 1000
    a = (
        f"{exp(fit.intercept):.6g}"
        if abs(fit.intercept) < 700
        else f"exp({fit.intercept:.6g})"
    )
    w = Working("Arrhenius fit")
    _add_fit(w, "{r.formula}, {r.note}. {fit.shown}", fit, "Fit", r=Step(formula="ln k = ln A − (Eₐ/R) × (1/T)", note="T in K", title="Arrhenius equation"))
    w.eq(Step("Eₐ", put=f"−({fit.slope:.6g}) × 8.31446 / 1000", value=energy, fmt="{:.6g} kJ/mol"), bold=True, after=".")
    w.add("{a.symbol} = {a.shown} {a.note}.", cont=True, a=Step("A", value=a, note="in the supplied rate-constant units"))
    w.also("Use the same units and mechanism throughout.")
    return w


def evaluate(request: SeriesRequest) -> Working:
    """Evaluate one measured series and show the model, fit and units."""
    if isinstance(request, ArrheniusSeries):
        if len(request.temperature_k) != len(request.rate_constants):
            raise ValueError("Pair each temperature with one rate constant.")
        return _arrhenius(request)
    x = request.time_s if isinstance(request, KineticSeries) else request.volumes_ml
    y = (
        request.concentration_mol_l
        if isinstance(request, KineticSeries)
        else request.ph
        if isinstance(request, GranTitration)
        else request.signals
    )
    if len(x) != len(y) or any(b - a < 1e-15 for a, b in zip(x, x[1:])):
        raise ValueError(
            "Pair the readings and use strictly increasing, distinct times or volumes."
        )
    if isinstance(request, KineticSeries):
        return _kinetics(request)
    if isinstance(request, GranTitration):
        return _gran(request)
    if isinstance(request, TitrationIntersection):
        return _intersection(request)
    if isinstance(request, TitrationSecondDerivative):
        return _second_derivative(request)
    return _derivative(request)
