"""Numerical HPLC and GC calculations from measurements supplied by the user."""

from __future__ import annotations

from bisect import bisect_left
from math import fsum, isfinite, log1p, ulp
from statistics import mean, stdev
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from chempane.calculator.schema import without_titles
from chempane.calculator.working import Caution, Step, Working

# Begrenzen auch Zwischenergebnisse bei Produkten und Quotienten.
_Positive = Annotated[float, Field(ge=1e-20, le=1e20)]
_Nonnegative = Annotated[float, Field(ge=0, le=1e20)]
_Window = Annotated[list[_Nonnegative], Field(min_length=2, max_length=2)]
_PeakList = Annotated[list[_Positive], Field(min_length=1, max_length=20)]


class _ChromatographyInput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False, json_schema_extra=without_titles)


class PeakIntegration(_ChromatographyInput):
    """Signed trapezoids above the line joining each [start, end] in minutes."""

    method: Literal["peak_integration"]
    times_min: list[_Nonnegative] = Field(min_length=3, max_length=500)
    signals: list[Annotated[float, Field(ge=-1e20, le=1e20)]] = Field(min_length=3, max_length=500)
    windows_min: list[_Window] = Field(min_length=1, max_length=20)


class AreaPercent(_ChromatographyInput):
    """One area per component. Relative sensitivities divide areas."""

    method: Literal["area_percent"]
    areas: list[_Nonnegative] = Field(min_length=1, max_length=20)
    response_factors: _PeakList | None = None


class _OnePoint(_ChromatographyInput):
    standard_area: _Positive
    sample_area: _Nonnegative
    standard_mg_l: _Positive
    dilution_factor: float = Field(default=1, ge=1, le=1e20)


class ExternalStandard(_OnePoint):
    """One-point external standard, blank-corrected areas."""

    method: Literal["external_standard"]


class InternalStandard(_OnePoint):
    """One-point internal standard (IS). Give both vials' IS levels and areas."""

    method: Literal["internal_standard"]
    standard_is_area: _Positive
    sample_is_area: _Positive
    standard_is_mg_l: _Positive
    sample_is_mg_l: _Positive


class ChromatographyMetrics(_ChromatographyInput):
    """Ordered peak times and full widths, one width convention throughout."""

    method: Literal["chromatography_metrics"]
    retention_min: _PeakList
    widths_min: _PeakList
    width_at: Literal["base", "half_height"]
    dead_time_min: _Positive | None = None
    column_mm: _Positive | None = None


class PeakTailing(_ChromatographyInput):
    """Full width and leading-edge-to-apex distance at 5% of peak height."""

    method: Literal["peak_tailing"]
    width_5_min: _Positive
    front_5_min: _Positive


_Levels = Annotated[list[_Positive], Field(min_length=3, max_length=100)]
_Pair = Annotated[list[_Positive], Field(min_length=2, max_length=2)]


class ResponseFactors(_ChromatographyInput):
    """Mean factors from blank-corrected areas. Optional constant IS level in all vials."""

    method: Literal["hplc", "gc"]
    standards_mg_l: _Levels
    areas: _Levels
    sample_area: _Nonnegative
    dilution_factor: float = Field(default=1, ge=1, le=1e20)
    is_mg_l: _Positive | None = None
    is_areas: _Levels | None = None
    sample_is_area: _Positive | None = None


class RetentionIndex(_ChromatographyInput):
    """Consecutive n-alkanes. Supply dead time only for the isothermal Kováts index."""

    method: Literal["kovats_index", "linear_retention_index"]
    lower_carbon: int = Field(ge=1, le=200)
    alkanes_min: _Pair
    retention_min: _Positive
    dead_time_min: _Positive | None = None


class SystemSuitability(_ChromatographyInput):
    """Replicate areas, symmetry at 5% and critical pair with full widths at half height."""

    method: Literal["system_suitability"]
    areas: _Levels
    max_rsd_pct: _Positive
    width_5_min: _Positive
    front_5_min: _Positive
    symmetry_limits: _Pair
    retention_min: _Pair
    half_widths_min: _Pair
    min_resolution: _Positive


ChromatographyRequest = (
    ResponseFactors | RetentionIndex | SystemSuitability
    | PeakIntegration | AreaPercent | ExternalStandard | InternalStandard | ChromatographyMetrics | PeakTailing
)


def _fmt(number: float) -> str:
    if not isfinite(number):
        raise ValueError("Result outside numerical range. Check units and input values.")
    return f"{number:.6g}"


def _check_times(times: list[float]) -> None:
    if any(t2 <= t1 for t1, t2 in zip(times, times[1:])):
        raise ValueError("Times must be strictly increasing.")


def _val(symbol: str, value: float, unit: str = "", formula: str = "", put: str = "", title: str = "", note: str = "") -> Step:
    """Schritt mit der Zahlenprüfung aus `_fmt`."""
    return Step(symbol, formula, put, value, title=title, note=note, unit=unit.strip(), shown=_fmt(value) + unit)


def _integrate(req: PeakIntegration) -> Working:
    ts, ys = req.times_min, req.signals
    if len(ts) != len(ys):
        raise ValueError("Provide one detector signal for each time.")
    _check_times(ts)

    def signal(t: float) -> float:
        i = bisect_left(ts, t)
        if ts[i] == t:
            return ys[i]
        fraction = (t - ts[i-1]) / (ts[i] - ts[i-1])
        return ys[i-1] + fraction * (ys[i] - ys[i-1])

    w = Working("Chromatographic peak integration", "\n\n")
    w.say("Linear baseline b between window endpoints. Net signal h = y − b.")
    w.say("Signed area = Σ (hᵢ + hᵢ₊₁) × (tᵢ₊₁ − tᵢ) / 2. Boundaries use linear interpolation.")
    previous_end = ts[0]
    for i, (start, end) in enumerate(req.windows_min, 1):
        if not previous_end <= start < end <= ts[-1]:
            raise ValueError("Use ordered, non-overlapping windows within the measured time range.")
        previous_end = end
        a, b = signal(start), signal(end)
        net = [(start, 0.)]
        for t, y in zip(ts, ys):
            if start < t < end:
                baseline = a + ((t - start) / (end - start)) * (b - a)
                net.append((t, y - baseline))
        if len(net) == 1:
            raise ValueError(f"Window {i} needs at least one measured point strictly inside.")
        net.append((end, 0.))
        area = fsum((h1 + h2) * (t2 - t1) / 2 for (t1, h1), (t2, h2) in zip(net, net[1:]))
        apex, height = max(net[1:-1], key=lambda pair: abs(pair[1]))
        w.add("- {s.title}: {s.put} → **{s.shown}**. {s.note}.", results=("s",), s=_val(
            "", area, " signal·min", title=f"Window {i}",
            put=f"{_fmt(start)} to {_fmt(end)} min, baseline {_fmt(a)} to {_fmt(b)}, {len(net)-1} trapezoids",
            note=f"Largest sampled excursion {_fmt(height)} at {_fmt(apex)} min"))
        if any(h < 0 for _, h in net):
            w.say(Caution("Check baseline and polarity. The signed sum retains negative contributions."), before="  ")
    w.say("Check both endpoints against the baseline. Overlapping peaks are not deconvolved.")
    return w


def _percent(req: AreaPercent) -> Working:
    factors = req.response_factors or [1.] * len(req.areas)
    if len(factors) != len(req.areas):
        raise ValueError("Give one relative detector response factor per area.")
    corrected = [a / f for a, f in zip(req.areas, factors)]
    total = fsum(corrected)
    if total <= 0:
        raise ValueError("At least one corrected area must be positive.")
    w = Working("Area normalization", "\n\n")
    w.say("Share = (area / relative sensitivity) × 100 / Σ(area / relative sensitivity).")
    for i, (area, factor, value) in enumerate(zip(req.areas, factors, corrected), 1):
        w.add("- {s.title}: {s.put} = **{s.shown}**", results=("s",), s=_val(
            "", 100 * value / total, " %", put=f"({_fmt(area)} / {_fmt(factor)}) × 100 / {_fmt(total)}", title=f"Peak {i}"))
    if req.response_factors is None:
        w.say("Equal detector responses assumed.")
    w.say("Shares refer only to the listed peaks. Area normalization alone cannot establish purity.")
    return w


def _one_point(req: ExternalStandard | InternalStandard) -> Working:
    if isinstance(req, InternalStandard):
        ratio_std = req.standard_area / req.standard_is_area
        ratio_sample = req.sample_area / req.sample_is_area
        response = ratio_std / (req.standard_mg_l / req.standard_is_mg_l)
        c = ratio_sample * req.sample_is_mg_l / response
        w = Working("One-point internal standard", "\n\n")
        w.add("{r.symbol} = {r.formula} {r.note}.\n\n{r.symbol} = {r.put} = {r.shown}", r=_val(
            "R", response, formula="(A / A_IS) / (c / c_IS)", note="in the calibrator",
            put=f"({_fmt(req.standard_area)} / {_fmt(req.standard_is_area)}) / "
                f"({_fmt(req.standard_mg_l)} / {_fmt(req.standard_is_mg_l)})"))
        w.add("{c.symbol} = {c.formula}.\n\n{c.put} = **{c.shown}**", results=("c",), c=_val(
            "Sample vial concentration", c, " mg/L", "(A / A_IS) × c_IS / R",
            f"({_fmt(req.sample_area)} / {_fmt(req.sample_is_area)}) × {_fmt(req.sample_is_mg_l)} / {_fmt(response)}"))
    else:
        c = req.sample_area / req.standard_area * req.standard_mg_l
        w = Working("One-point external standard", "\n\n")
        w.add("{c.symbol} = {c.formula} ({c.note}).\n\n{c.put} = **{c.shown}**", results=("c",), c=_val(
            "Sample vial concentration", c, " mg/L", "A_sample / A_standard × c_standard",
            f"{_fmt(req.sample_area)} / {_fmt(req.standard_area)} × {_fmt(req.standard_mg_l)}", note="equal injection volumes"))
    w.eq(_val("Original solution", c * req.dilution_factor, " mg/L", put=f"{_fmt(c)} × {_fmt(req.dilution_factor)}"), bold=True)
    w.say("Requires a proportional, blank-corrected response. A single level cannot establish linearity or LOQ.")
    return w


def _metrics(req: ChromatographyMetrics) -> Working:
    times, widths = req.retention_min, req.widths_min
    if len(times) != len(widths):
        raise ValueError("Provide one width per peak.")
    _check_times(times)
    dead = req.dead_time_min
    if dead is not None and dead >= times[0]:
        raise ValueError("Dead time must precede all retained peaks.")
    plate, resolution = (16., 2.) if req.width_at == "base" else (5.54, 1.18)
    w = Working("Chromatography metrics", "\n\n")
    w.say(f"Full widths at {req.width_at.replace('_', ' ')} in minutes. "
          f"N = {plate:g} × (t_R / w)² for approximately Gaussian peaks.")
    if req.column_mm is not None:
        w.say(f"H = column length / N, length {_fmt(req.column_mm)} mm.")
    if dead is not None:
        w.say(f"k = (t_R − t₀) / t₀ with t₀ = {_fmt(dead)} min.")
    w.group = "Peaks"
    for i, (t, width) in enumerate(zip(times, widths), 1):
        n, peak = plate * (t / width)**2, f"Peak {i}"
        found = {"n": _val("N", n, put=f"{plate:g} × ({_fmt(t)} / {_fmt(width)})²", title=peak)}
        line = "- {n.title}: {n.put} → {n.symbol} = {n.shown}"
        if req.column_mm is not None:
            found["h"] = _val("H", req.column_mm / n, " mm", title=peak)
            line += ", {h.symbol} = {h.shown}"
        if dead is not None:
            found["k"] = _val("k", (t - dead) / dead, title=peak)
            line += ", {k.symbol} = {k.shown}"
        w.add(line, **found)
    if len(times) > 1:
        w.say(f"Adjacent pairs: Rs = {resolution:g} × Δt_R / (w₁ + w₂)." +
              (" Selectivity α = k₂ / k₁." if dead is not None else ""))
    w.group = "Adjacent pairs"
    for i in range(1, len(times)):
        dt = times[i] - times[i-1]
        rs = resolution * dt / (widths[i-1] + widths[i])
        found = {"r": _val("Rs", rs, put=f"{resolution:g} × {_fmt(dt)} / ({_fmt(widths[i-1])} + {_fmt(widths[i])})", title=f"{i}–{i+1}")}
        line = "- {r.title}: {r.put} → {r.symbol} = {r.shown}"
        if dead is not None:
            found["a"] = _val("α", (times[i] - dead) / (times[i-1] - dead), title=f"{i}–{i+1}")
            line += ", {a.symbol} = {a.shown}"
        w.add(line, **found)
    return w


def _factors(q: ResponseFactors) -> Working:
    levels = q.standards_mg_l
    if len(set(levels)) < 3 or len(levels) != len(q.areas):
        raise ValueError("Use at least three distinct standards with one area each.")
    factors = [a / c for a, c in zip(q.areas, levels)]
    signal = q.sample_area
    formula = "F = A / c (area per mg/L), sample signal = A"
    if any(v is not None for v in (q.is_mg_l, q.is_areas, q.sample_is_area)):
        if not q.is_mg_l or not q.sample_is_area or not q.is_areas or len(q.is_areas) != len(levels):
            raise ValueError("Provide the common IS concentration and one IS area per vial.")
        factors = [f * q.is_mg_l / a for f, a in zip(factors, q.is_areas)]
        signal *= q.is_mg_l / q.sample_is_area
        formula = "F = (A / A_IS) × (c_IS / c), sample signal = A × c_IS / A_IS"
    avg = mean(factors)
    c = signal / avg
    low, high = min(levels), max(levels)
    if c < low - 8 * ulp(low) or c > high + 8 * ulp(high):
        raise ValueError("Sample outside the calibrated range. Adjust dilution or standards.")
    w = Working(f"{q.method.upper()} response factors", "\n\n")
    w.add("{f.formula}. {f.symbol}: {f.shown}", f=Step("Factors", formula, value=", ".join(map(_fmt, factors))))
    w.add("{m.symbol} = {m.shown}, {r.symbol} = {r.formula} = {r.shown}.", m=_val("Mean", avg),
          r=_val("RSD", 100 * stdev(factors) / avg, "%", "100 × SD / mean"))
    w.also("Check proportionality and the method's RSD criterion.")
    w.add("{v.symbol} = {v.put} = {v.shown}. {o.symbol} = {o.put} = **{o.shown}**.", results=("o",),
          v=_val("Vial", c, " mg/L", put=f"{_fmt(signal)} / {_fmt(avg)}"),
          o=_val("Original", c * q.dilution_factor, " mg/L", put=f"{_fmt(c)} × {_fmt(q.dilution_factor)}"))
    return w


def _index(q: RetentionIndex) -> Working:
    low, high = q.alkanes_min
    t = q.retention_min
    if not low <= t <= high or low == high:
        raise ValueError("Use increasing alkane times bracketing the peak.")
    if q.method == "kovats_index":
        if q.dead_time_min is None or q.dead_time_min >= low:
            raise ValueError("Supply a dead time smaller than both alkane times.")
        base = low - q.dead_time_min
        fraction = log1p((t - low) / base) / log1p((high - low) / base)
        title = "Isothermal Kováts index"
        rule = "f = ln(t′ / t′₁) / ln(t′₂ / t′₁), adjusted times"
    else:
        if q.dead_time_min is not None:
            raise ValueError("Omit dead time for programmed GC.")
        fraction = (t - low) / (high - low)
        title = "Programmed GC linear retention index"
        rule = "f = (t − t₁) / (t₂ − t₁), total times"
    w = Working(title, "\n\n")
    w.say(rule)
    w.eq(_val("I", 100 * (q.lower_carbon + fraction), put=f"100 × ({q.lower_carbon} + {_fmt(fraction)})"), bold=True, after=".")
    return w


def _suitability(q: SystemSuitability) -> Working:
    _check_times(q.retention_min)
    lo, hi = q.symmetry_limits
    if lo > hi or q.front_5_min >= q.width_5_min:
        raise ValueError("Check symmetry limits and the front distance at 5% height.")
    rsd = 100 * stdev(q.areas) / mean(q.areas)
    symmetry = q.width_5_min / (2 * q.front_5_min)
    rs = 1.18 * (q.retention_min[1] - q.retention_min[0]) / sum(q.half_widths_min)

    def within(a, b):
        return a <= b + 4 * ulp(b)

    checks = [
        (within(rsd, q.max_rsd_pct), _val("RSD", rsd, "%", "100 × SD / mean", note=f"max {_fmt(q.max_rsd_pct)}%")),
        (within(lo, symmetry) and within(symmetry, hi),
         _val("Symmetry", symmetry, formula="w₅ / (2f)", note=f"range {_fmt(lo)}–{_fmt(hi)}")),
        (within(q.min_resolution, rs), _val("Rs", rs, formula="1.18 × Δt / (w₁ + w₂)", note=f"min {_fmt(q.min_resolution)}")),
    ]
    w = Working(f"System suitability: {sum(ok for ok, _ in checks)} of 3 criteria met", "\n\n")
    for ok, step in checks:
        step.title, step.warn = "PASS" if ok else "FAIL", not ok
        w.add("{s.title}: {s.symbol} = {s.formula} = {s.shown} ({s.note})", s=step)
    w.say(f"Only the supplied limits checked, n = {len(q.areas)} injections. Verify the applicable procedure.")
    return w


def _tailing(q: PeakTailing) -> Working:
    if q.front_5_min >= q.width_5_min:
        raise ValueError("The front distance must be smaller than the full width at 5% height.")
    w = Working("Peak tailing", "\n\n")
    w.add("{t.symbol} = {t.formula}.\n\n{t.put} → {t.symbol} = {t.shown}", results=("t",), t=_val(
        "T", q.width_5_min / (2 * q.front_5_min), formula="full width at 5% height / (2 × front distance at 5% height)",
        put=f"{_fmt(q.width_5_min)} / (2 × {_fmt(q.front_5_min)})"))
    w.say("A symmetric peak has T = 1. Compare with the method's own criterion.")
    return w


def evaluate(request: ChromatographyRequest) -> Working:
    """Return a worked calculation with units and assumptions."""
    if isinstance(request, ResponseFactors):
        return _factors(request)
    if isinstance(request, RetentionIndex):
        return _index(request)
    if isinstance(request, SystemSuitability):
        return _suitability(request)
    if isinstance(request, PeakIntegration):
        return _integrate(request)
    if isinstance(request, AreaPercent):
        return _percent(request)
    if isinstance(request, (InternalStandard, ExternalStandard)):
        return _one_point(request)
    if isinstance(request, ChromatographyMetrics):
        return _metrics(request)
    if isinstance(request, PeakTailing):
        return _tailing(request)
    raise ValueError("Unknown chromatography method.")
