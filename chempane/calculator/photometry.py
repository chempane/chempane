"""Photometric assays from a measured calibration or specific absorbance."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from chempane.payloads import AssaySample

SUBSTANCE_CONSTANTS: dict[str, dict] = {
    "ascorbinsaeure": {
        "a1pct1cm": 695,
        "wavelength_nm": 245,
        "path_length_cm": 1.0,
        "solvent": "HCl 0,1 mol/L",
    },
}


def calculate_gehalt_uv(
    einwaagen: list[float],
    absorptionen: list[float],
    substance: str,
    verduennungsfaktor: float,
    kolbenvolumen_ml: float,
    a1pct1cm: float | None = None,
    path_length_cm: float = 1.0,
    wavelength_nm: float | None = None,
    solvent: str = "",
) -> list[dict]:
    """Calculate Gehalt% from UV absorption measurements.

    Beer-Lambert derivation:
    A1%1cm is the absorption of a 1% (= 10 mg/mL) solution at 1 cm path length.
    c [g/100mL] = A / (A1%1cm × d)
    c [mg/mL] = c × 10

    Gehalt = (c_cuvette × VF × V_kolben) / Einwaage × 100%
           = (A × VF × V_kolben) / (A1%1cm × d × m) × 1000

    The factor 1000 = 10 (g/100mL → mg/mL) × 100 (fraction → percentage).

    Returns list of dicts with keys: label, gehalt, formula,
    substitution, result, explanation.
    """
    if len(einwaagen) != len(absorptionen):
        raise ValueError(
            f"weights_mg ({len(einwaagen)} values) and measurements "
            f"({len(absorptionen)} values) must have the same length."
        )
    if len(einwaagen) == 0:
        raise ValueError("weights_mg and measurements must not be empty.")
    # Namen und Zählung wie am Werkzeug: Parametername, Messung ab 1.
    for i, m in enumerate(einwaagen, start=1):
        if m <= 0:
            raise ValueError(f"weights_mg: value {i} = {m} — must be positive.")
    for i, a in enumerate(absorptionen, start=1):
        if a < 0:
            raise ValueError(f"measurements: value {i} = {a} — must not be negative.")
    for name, val in (
        ("dilution_factor", verduennungsfaktor),
        ("flask_volume_ml", kolbenvolumen_ml),
    ):
        if val <= 0:
            raise ValueError(f"{name} = {val} — must be positive.")
    # A(1%,1cm) direkt übergeben schlägt die Tabelle: die Konstante steht in
    # jeder Monographie, die Tabelle kennt nur eine Handvoll Substanzen. Ohne
    # diesen Weg wäre die Funktion auf genau diese Handvoll beschränkt.
    if a1pct1cm is not None:
        if a1pct1cm <= 0:
            raise ValueError(f"a1_1cm = {a1pct1cm} — must be positive.")
        if path_length_cm <= 0:
            raise ValueError(f"path_length_cm = {path_length_cm} — must be positive.")
        a1pct = a1pct1cm
        d = path_length_cm
        measured_at = f" at {wavelength_nm} nm" if wavelength_nm else ""
        in_solvent = f", measured in {solvent}" if solvent else ""
    else:
        if substance not in SUBSTANCE_CONSTANTS:
            erlaubt = ", ".join(sorted(SUBSTANCE_CONSTANTS.keys()))
            raise ValueError(
                f"Unknown substance: {substance!r}. Known values: {erlaubt}. "
                "Alternatively pass a1pct1cm directly — the monograph has it."
            )
        consts = SUBSTANCE_CONSTANTS[substance]
        a1pct = consts["a1pct1cm"]
        d = consts["path_length_cm"]
        measured_at = f" at {consts['wavelength_nm']} nm"
        in_solvent = f", measured in {consts['solvent']}"

    formula = "w = (A · VF · V_Kolben) / (A¹%₁cm · d · m) · 1000"
    explanation = (
        f"A = absorbance measured{measured_at}. "
        f"A¹%₁cm = {a1pct} is the specific absorbance (absorbance of a 1 % "
        f"solution at 1 cm path length{in_solvent}). "
        f"VF = {verduennungsfaktor} is the dilution factor. "
        f"V_flask = {kolbenvolumen_ml} mL."
    )

    results = []
    for i, (m, a) in enumerate(zip(einwaagen, absorptionen), start=1):
        gehalt = a * verduennungsfaktor * kolbenvolumen_ml / (a1pct * d * m) * 1000
        substitution = (
            f"w = ({a} · {verduennungsfaktor} · {kolbenvolumen_ml}) "
            f"/ ({a1pct} · {d} · {m}) · 1000"
        )
        results.append(
            {
                "label": f"Content, measurement {i}",
                "gehalt": gehalt,
                "formula": formula,
                "substitution": substitution,
                "result": f"{gehalt:.2f} %",
                "explanation": explanation if i == 1 else "",
            }
        )
    return results


def calibrated_sample(
    sample: AssaySample, unit: str, regression: dict, limits: dict, index: int, diagnostics: bool = False,
) -> tuple[dict, list[str]]:
    """Eine Präparation je Punkt. Grenzen gelten vor der Rückrechnung auf den Ansatz."""
    from math import isfinite, prod

    from chempane.calculator.stats import descriptive_stats
    from chempane.calibration import format_number, interpolate, interval_note

    def fmt(number, precision=".6g"):
        if not isfinite(number):
            raise ValueError("Sample calculation exceeds the numeric range. Check units and factors.")
        return format_number(number, precision)

    mean = descriptive_stats(sample.readings)["mean"]
    point = interpolate(mean, regression)
    point["sample_index"] = index
    point["has_recovery"] = sample.reference is not None or sample.spike_added is not None
    readings = [interpolate(s, regression) for s in sample.readings]
    stats = descriptive_stats([r["concentration"] for r in readings])
    measured = point["concentration"]
    n = len(readings)
    summary = (
        f"Sample {index} (n = {n}): mean signal {fmt(mean)} → "
        f"{point['substitution']}"
        f" = {fmt(measured)} {unit}"
    )
    if n > 1:
        precision = ".4g" if diagnostics else ".6g"
        summary += f", SD {fmt(stats['std_abs'], precision)} {unit}"
        if measured > 0:
            summary += f", RSD {fmt(stats['std_abs'] / measured * 100, precision)} %"

    problems = []
    for pos, reading in enumerate(readings, 1):
        x = reading["concentration"]
        flags = []
        if reading["extrapolated"]:
            flags.append("outside calibrated range")
        if limits["lod"] and x < limits["lod"]:
            flags.append("below estimated LOD")
        elif limits["loq"] and x < limits["loq"]:
            flags.append("below estimated LOQ")
        elif x < 0:
            flags.append("negative concentration")
        if flags:
            problems.append(f"#{pos} ({fmt(x)} {unit}) " + ", ".join(flags))

    if problems:
        return point, [summary, f"Content withheld (sample {index}) — " + "; ".join(problems) + "."]

    factor = prod(sample.dilution_factors)
    if not isfinite(factor):
        raise ValueError("The combined dilution factor exceeds the numeric range.")
    factors = " × ".join(map(fmt, sample.dilution_factors)) or "1"
    stock = measured * factor
    working = f"Stock (sample {index}): {fmt(measured)} {unit} × {factors} = **{fmt(stock)} {unit}**"
    notes = [summary, working]
    if sample.reference is not None:
        notes.append(
            f"Reference recovery (sample {index}): {fmt(measured)} / {fmt(sample.reference)}"
            f" × 100 = **{fmt(measured / sample.reference * 100)} %**"
        )
    elif sample.spike_added is not None:
        recovery = (measured - sample.unspiked) / sample.spike_added * 100
        notes.append(
            f"Spike recovery (sample {index}): ({fmt(measured)} − {fmt(sample.unspiked)})"
            f" / {fmt(sample.spike_added)} × 100 = **{fmt(recovery)} %**"
        )
    scales = [("stock", unit, factor)]
    if sample.stock_ml is None:
        if diagnostics:
            notes.append(interval_note(regression, point, n, unit, tuple(scales)))
        return point, notes
    # mg/mL und g/L sind numerisch gleich, ebenso µg/mL und mg/L.
    divisor = 1 if unit in ("mg/mL", "g/L") else 1000
    mass = stock * sample.stock_ml / divisor
    working += f". Analyte: {fmt(stock)} {unit} × {fmt(sample.stock_ml)} mL"
    if divisor != 1:
        working += " / 1000"
    working += f" = **{fmt(mass)} mg**"
    notes[1] = working
    mass_factor = factor * sample.stock_ml / divisor
    scales.append(("analyte", "mg", mass_factor))
    if sample.sample_mg is not None:
        scales.append(("content", "%", mass_factor / sample.sample_mg * 100))
        scales.append(("content", "mg/g", mass_factor / sample.sample_mg * 1000))
        fraction = mass / sample.sample_mg
        notes.append(
            f"Mass fraction (sample {index}): {fmt(mass)} mg / {fmt(sample.sample_mg)} mg"
            f" = **{fmt(fraction * 100)} %** ({fmt(fraction * 1000)} mg/g)"
        )
        if fraction > 1:
            notes.append(f"⚠ Sample {index}: above 100 % by mass. Check the units, sample mass and dilution factors.")
    if sample.tablets is not None:
        scales.append(("per tablet", "mg/tablet", mass_factor / sample.tablets))
        notes.append(f"Per tablet (sample {index}): {fmt(mass)} mg / {sample.tablets} = **{fmt(mass / sample.tablets)} mg/tablet**")
    if diagnostics:
        notes.append(interval_note(regression, point, n, unit, tuple(scales)))
    return point, notes
