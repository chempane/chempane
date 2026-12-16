"""Kalibriergerade: lineare Regression, Güte, Rückrechnung, Nachweisgrenzen.

Reine Mathematik ohne matplotlib und ohne MCP — der Plot liegt daneben in
`calibration_plot`, damit beides einzeln prüfbar bleibt.

Die Rückrechnung ist kein Anhängsel: Eine Kalibriergerade wird gemessen, um
unbekannte Proben zu bestimmen. Steigung und R² allein beantworten keine
Frage, die jemand stellt.
"""

from __future__ import annotations

import math

# ICH Q2: Schätzung aus Reststandardabweichung s(y) der Kalibriergeraden und
# Steigung (LOD = 3,3·s(y)/a, LOQ = 10·s(y)/a). Nicht DIN 32645 — deren
# Kalibrierverfahren rechnet mit t-Quantil und Prognoseintervall.
LOD_FACTOR = 3.3
LOQ_FACTOR = 10.0


def format_number(value: float, fmt: str = ".6g") -> str:
    """Zahl mit echtem Minus (U+2212) statt ASCII-Bindestrich."""
    text = f"{abs(value):{fmt}}".replace("-", "−")
    return f"−{text}" if value < 0 and text != "0" else text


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

    mean_x = sum(x) / n
    sxx_centered = sum((xi - mean_x) ** 2 for xi in x)
    se_slope = s_y / math.sqrt(sxx_centered) if sxx_centered > 0 else 0.0
    se_intercept = (
        s_y * math.sqrt(1.0 / n + mean_x**2 / sxx_centered)
        if sxx_centered > 0
        else 0.0
    )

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


def interpolate(signal: float, regression: dict) -> dict:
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
            "Check the blank and extend the calibration to lower concentrations."
            if concentration < regression["x_min"]
            else "Dilute the sample into the range or extend the calibration."
        )
        notes.append(
            f"{format_number(concentration, '.4g')} lies outside the calibrated range "
            f"{format_number(regression['x_min'], '.4g')} … {format_number(regression['x_max'], '.4g')}. {advice}"
        )

    # Vertrauensbereich der Rückrechnung, Näherung über den Standardfehler
    # der Steigung. Reicht für die Frage „wie genau ist das?".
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


def detection_limits(regression: dict) -> dict:
    """Nachweis- und Bestimmungsgrenze aus Reststreuung und Steigung (ICH Q2)."""
    slope = regression["slope"]
    s_y = regression["s_y"]

    notes = []
    # Rundungsreste einer exakten Geraden sind keine messbare Streuung.
    noise_floor = 8 * math.ulp(max(map(abs, regression["y"])))
    if slope == 0 or s_y <= noise_floor:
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
