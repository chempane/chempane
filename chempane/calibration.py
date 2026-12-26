"""Kalibriergerade: lineare Regression, Güte, Rückrechnung, Nachweisgrenzen.

Reine Mathematik ohne matplotlib und ohne MCP — der Plot liegt daneben in
`calibration_plot`, damit beides einzeln prüfbar bleibt.

Die Rückrechnung ist kein Anhängsel: Eine Kalibriergerade wird gemessen, um
unbekannte Proben zu bestimmen. Steigung und R² allein beantworten keine
Frage, die jemand stellt.
"""

from __future__ import annotations

import math
import re
from functools import lru_cache

# ICH Q2: Schätzung aus Reststandardabweichung s(y) der Kalibriergeraden und
# Steigung (LOD = 3,3·s(y)/a, LOQ = 10·s(y)/a). Nicht DIN 32645 — deren
# Kalibrierverfahren rechnet mit t-Quantil und Prognoseintervall.
LOD_FACTOR = 3.3
LOQ_FACTOR = 10.0


def format_number(value: float, fmt: str = ".6g") -> str:
    """Zahl mit echtem Minus (U+2212) statt ASCII-Bindestrich."""
    text = f"{abs(value):{fmt}}".replace("-", "−")
    return f"−{text}" if value < 0 and text != "0" else text


def standard_unit(x_label: str) -> str:
    """Nur explizite Konzentrationseinheiten am Achsenende übernehmen."""
    match = re.search(
        r"(?:^|[\s(\[])([fpnuµμmcdk]?(?:g|mol)\s*/\s*[munµμdc]?[Ll]"
        r"|[fpnuµμm]?M|ppm|ppb|%)\s*[)\]]?\s*$", x_label,
    )
    return match[1] if match else ""


def two_significant(value: float) -> str:
    """Zwei signifikante Stellen ohne Exponent: 0.2049 → 0.20, 204.9 → 200."""
    if not value or not math.isfinite(value):
        return format_number(value)
    # Erst runden, dann die Stellen zählen: 0.999 wird 1.0, nicht 1.00.
    value = float(f"{value:.2g}")
    places = 1 - math.floor(math.log10(abs(value)))
    if abs(places) > 8:
        return format_number(value, ".2g")
    return format_number(round(value, places), f".{max(0, places)}f")


def sample_value(value: float, regression: dict) -> str:
    """Auf die erste signifikante Stelle der Reststreuung in x-Einheiten runden."""
    if not has_residual_scatter(regression):
        return format_number(value)
    scatter = regression["s_y"] / abs(regression["slope"])
    if not (0 < scatter < math.inf):
        return format_number(value)
    places = -math.floor(math.log10(scatter))
    if abs(places) > 8:
        digits = max(1, math.floor(math.log10(abs(value))) + places + 1) if value else 1
        return format_number(value, f".{min(digits, 6)}g")
    return format_number(round(value, places), f".{max(0, places)}f")


def _signed(value: float, op: str = "+") -> str:
    """„+ 0.6“ / „− 0.6“: Rechenzeichen und Betrag, echtes Minus (U+2212).

    `op` ist das Zeichen, das vor einem positiven Wert steht; ein negativer
    Wert kehrt es um, statt „+ -0.6“ oder „− -0.6“ zu schreiben.
    """
    text = f"{abs(value):.6g}".replace("-", "−")
    if value < 0 and text != "0":
        op = "−" if op == "+" else "+"
    return f"{op} {text}"


def linear_regression(
    x: list[float], y: list[float], through_origin: bool = False
) -> dict:
    """Kleinste Quadrate: y = a·x + b (oder y = a·x durch den Ursprung)."""
    if len(x) != len(y):
        raise ValueError(
            f"x ({len(x)} values) and y ({len(y)} values) must have the same "
            "length — every standard needs exactly one signal."
        )
    if len(x) < 3:
        raise ValueError(
            f"A calibration needs at least three standards, got {len(x)}. "
            "A line always fits two points, so two prove nothing about linearity."
        )
    if max(x) - min(x) == 0:
        raise ValueError(
            "All standards have the same concentration, so the x values do not "
            "differ and no slope can be determined. Vary the concentration."
        )

    n = len(x)
    if through_origin:
        # Ursprungsgerade: a = Σxy / Σx²; sinnvoll, wenn das Verfahren
        # nachweislich keinen Blindwert hat.
        sxx = sum(xi * xi for xi in x)
        sxy = sum(xi * yi for xi, yi in zip(x, y))
        slope = sxy / sxx
        intercept = 0.0
    else:
        mean_x = sum(x) / n
        mean_y = sum(y) / n
        sxx = sum((xi - mean_x) ** 2 for xi in x)
        sxy = sum((xi - mean_x) * (yi - mean_y) for xi, yi in zip(x, y))
        slope = sxy / sxx
        intercept = mean_y - slope * mean_x

    predicted = [slope * xi + intercept for xi in x]
    residuals = [yi - pi for yi, pi in zip(y, predicted)]

    mean_y = sum(y) / n
    ss_tot = sum((yi - mean_y) ** 2 for yi in y)
    ss_res = sum(r * r for r in residuals)
    r_squared = 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0

    # Reststandardabweichung s(y) und daraus die Standardfehler.
    df = n - (1 if through_origin else 2)
    s_y = math.sqrt(ss_res / df) if df > 0 and ss_res > 0 else 0.0

    # sxx ist nur bei freiem Achsenabschnitt zentriert. Ein fest vorgegebener
    # Nullpunkt hat keine Schätzunsicherheit.
    se_slope = s_y / math.sqrt(sxx)
    se_intercept = 0.0 if through_origin else s_y * math.sqrt(1.0 / n + mean_x**2 / sxx)

    return {
        "slope": slope,
        "intercept": intercept,
        "r_squared": r_squared,
        "residuals": residuals,
        "predicted": predicted,
        "s_y": s_y,
        "se_slope": se_slope,
        "se_intercept": se_intercept,
        "n": n,
        "x": list(x),
        "y": list(y),
        "x_min": min(x),
        "x_max": max(x),
        "through_origin": through_origin,
        "equation": (
            f"y = {format_number(slope)} · x"
            + ("" if through_origin else f" {_signed(intercept)}")
        ),
    }


def interpolate(signal: float, regression: dict, *, unit: str | None = None) -> dict:
    """Signal → Konzentration, mit Warnung bei Extrapolation."""
    slope = regression["slope"]
    if slope == 0:
        raise ValueError(
            "The slope is zero — the signal does not depend on concentration, "
            "so nothing can be read back from it."
        )

    concentration = (signal - regression["intercept"]) / slope
    # Eine Grenzprobe kann nach der Inversion wenige Gleitkommaschritte
    # außerhalb liegen. Nur diese Rundungsreste am jeweiligen Rand abfangen.
    for boundary in (regression["x_min"], regression["x_max"]):
        if abs(concentration - boundary) <= 8 * math.ulp(boundary):
            concentration = boundary
            break

    notes = []
    extrapolated = not (
        regression["x_min"] <= concentration <= regression["x_max"]
    )
    if extrapolated:
        advice = (
            "Check the blank or add lower standards."
            if concentration < regression["x_min"]
            else "Dilute or add higher standards."
        )
        value = format_number(concentration, ".4g") if unit is None else sample_value(concentration, regression)
        suffix = f" {unit}" if unit else ""
        low, high = format_number(regression["x_min"], ".4g"), format_number(regression["x_max"], ".4g")
        notes.append(f"{value}{suffix} lies outside the range {low}–{high}{suffix}. {advice}")

    # Nur die Reststreuung in x-Einheiten. Das Intervall liefert inverse_interval.
    uncertainty = 0.0
    if regression["s_y"] > 0 and slope != 0:
        uncertainty = regression["s_y"] / abs(slope)

    divisor = f"({format_number(slope)})" if slope < 0 else format_number(slope)

    return {
        "signal": signal,
        "concentration": concentration,
        "extrapolated": extrapolated,
        "uncertainty": uncertainty,
        "formula": "x = (y − b) / a",
        "substitution": (
            f"x = ({format_number(signal)} {_signed(regression['intercept'], '−')}) "
            f"/ {divisor}"
        ),
        "notes": notes,
    }


def has_residual_scatter(regression: dict) -> bool:
    """Rundungsreste einer exakten Geraden sind keine messbare Streuung."""
    return regression["s_y"] > 8 * math.ulp(max(map(abs, regression["y"])))


def detection_limits(regression: dict) -> dict:
    """Nachweis- und Bestimmungsgrenze aus Reststreuung und Steigung (ICH Q2)."""
    slope = regression["slope"]
    s_y = regression["s_y"]

    notes = []
    if slope == 0 or not has_residual_scatter(regression):
        notes.append(
            "A zero slope prevents estimation of detection and quantitation limits."
            if slope == 0
            else "No residual scatter above numerical precision. Detection and "
            "quantitation limits cannot be estimated from these standards."
        )
        return {"lod": 0.0, "loq": 0.0, "s_y": s_y, "notes": notes}

    lod = LOD_FACTOR * s_y / abs(slope)
    loq = LOQ_FACTOR * s_y / abs(slope)

    return {
        "lod": lod,
        "loq": loq,
        "s_y": s_y,
        "formula": "LOD = 3.3 · s(y) / |a|,  LOQ = 10 · s(y) / |a|",
        "substitution": f"s(y) = {format_number(s_y)}, a = {format_number(slope)}",
        "notes": notes,
    }


@lru_cache(maxsize=64)
def _critical_95(df: int) -> float:
    from chempane.calculator.stats import _t_quantile

    return _t_quantile(.975, df)


def inverse_interval(regression: dict, concentration: float, repeats: int) -> dict | None:
    """Linearisiertes 95-%-Intervall der inversen OLS-Kalibrierung.

    Die Streuung der Standards schätzt die gemeinsame Signalvarianz.
    Präparation, Wägung und Unsicherheit der Sollwerte sind nicht enthalten.
    """
    if repeats < 1:
        raise ValueError("At least one reading is required.")
    if not regression["slope"] or not has_residual_scatter(regression):
        return None
    x = regression["x"]
    n = len(x)
    origin = regression["through_origin"]
    df = n - (1 if origin else 2)
    center = 0.0 if origin else sum(x) / n
    sxx = sum((xi - center) ** 2 for xi in x)
    scale = regression["s_y"] / abs(regression["slope"])
    t = _critical_95(df)
    # Umfasst das Steigungsintervall null, ist eine endliche, symmetrische
    # Rückrechnung nicht aussagekräftig.
    if t * scale >= math.sqrt(sxx):
        return None
    leverage = (0 if origin else 1 / n) + (concentration - center) ** 2 / sxx
    se = scale * math.sqrt(1 / repeats + leverage)
    return {"se": se, "df": df, "lower": concentration - t * se, "upper": concentration + t * se}


def interval_note(regression: dict, point: dict, repeats: int, unit: str = "",
                  scales: tuple[tuple[str, str, float], ...] = ()) -> str:
    """Zusätzliche Ergebnisgrößen verwenden dieselben festen Umrechnungsfaktoren."""
    ci = inverse_interval(regression, point["concentration"], repeats)
    prefix = f"Sample {point['sample_index']}: " if "sample_index" in point else ""
    if ci is None:
        return prefix + "Calibration interval unavailable. Check residual scatter and slope precision."

    def bounds(factor, label):
        low, high = ci["lower"] * factor, ci["upper"] * factor
        if not math.isfinite(low) or not math.isfinite(high):
            raise ValueError("Confidence limits exceed the numeric range.")
        return f"[{format_number(low)}, {format_number(high)}] {label}".rstrip()

    measured = bounds(1, unit)
    extra = "".join(f", {name} {bounds(factor, label)}" for name, label, factor in scales)
    note = (
        f"{prefix}Approx. 95% CI (calibration only, df = {ci['df']}): {measured}"
        f" (SE {format_number(ci['se'], '.4g')}{' ' + unit if unit else ''}){extra}."
    )
    if ci["lower"] < regression["x_min"] or ci["upper"] > regression["x_max"]:
        note += " Interval extends outside the calibrated range."
    return note


def signal_ratios(signals: list[float], reference: list[float], blank: float) -> list[float]:
    """Je Injektion teilen, erst danach mitteln."""
    if len(signals) != len(reference):
        raise ValueError("Pair each analyte signal with one internal standard signal.")
    if any(v <= blank for v in reference):
        raise ValueError("Every blank-corrected internal standard signal must be positive.")
    return [s / (r - blank) for s, r in zip(signals, reference)]


def standard_addition_fit(concentrations, signals, addition):
    """Abszissenschnitt bei gleichem Endvolumen oder mit Volumenkorrektur."""
    volumes = addition.final_ml
    aliquot = addition.aliquot_ml
    if isinstance(volumes, list):
        if len(volumes) != len(concentrations):
            raise ValueError("Provide one final volume per addition.")
    else:
        volumes = [volumes] * len(concentrations)
    if min(volumes) < aliquot:
        raise ValueError("The final volume must include the whole aliquot.")
    if min(concentrations) != 0:
        raise ValueError("Include an unspiked aliquot (zero added), then positive additions.")
    variable = len(set(volumes)) > 1
    # Bei variablem Endvolumen beide Achsen auf das Aliquot beziehen.
    scales = [v / aliquot if variable else 1 for v in volumes]
    x = [c * f for c, f in zip(concentrations, scales)]
    y = [s * f for s, f in zip(signals, scales)]
    if len(set(x)) < 3:
        raise ValueError("Use at least three distinct spike levels including zero.")
    reg = linear_regression(x, y)
    slope = reg["slope"]
    if not slope or not all(math.isfinite(v) for v in (slope, reg["intercept"])):
        raise ValueError("A finite nonzero slope is required for standard addition.")
    intercept = -reg["intercept"] / slope
    ratio = 1 if variable else volumes[0] / aliquot
    original = -intercept * ratio
    stock = original * addition.dilution_factor
    if not math.isfinite(stock):
        raise ValueError("Check volumes, signals and dilution factor.")
    unit = addition.unit
    fmt = format_number
    notes = [
        "Variable volumes: both axes multiplied by final volume / aliquot volume."
        if variable else f"Constant final volume {fmt(volumes[0])} mL, aliquot {fmt(aliquot)} mL.",
    ]
    if original < 0 or abs(slope) <= _critical_95(len(x) - 2) * reg["se_slope"]:
        notes.append("Content withheld: check the slope, blank and spike levels.")
    else:
        reg["addition_intercept"] = intercept
        notes.extend([
            f"x-intercept = −b / a = {fmt(intercept)} {unit}. Assumes a linear response and no residual background.",
            f"Aliquot solution: −({fmt(intercept)}) × {fmt(ratio)} = **{fmt(original)} {unit}**",
            f"Original sample: {fmt(original)} × {fmt(addition.dilution_factor)} = **{fmt(stock)} {unit}**",
        ])
    return reg, notes, variable
