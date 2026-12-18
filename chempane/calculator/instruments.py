"""Instrumental analysis from measured quantities, with explicit units and working."""

from __future__ import annotations

import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from chempane.calculator.schema import without_titles

# SI-Definitionen: F = e N_A, R = k_B N_A.
_F = 1.602176634e-19 * 6.02214076e23
_R = 1.380649e-23 * 6.02214076e23
Positive = Annotated[float, Field(ge=1e-30, le=1e30)]
Nonnegative = Annotated[float, Field(ge=0, le=1e30)]
Signed = Annotated[float, Field(ge=-1e30, le=1e30)]
Percent = Annotated[float, Field(ge=1e-30, le=100)]
Count = Annotated[int, Field(ge=1, le=100000)]
Dilution = Annotated[float, Field(ge=1, le=1e12)]
Temperature = Annotated[float, Field(ge=1, le=10000)]


class _Instrument(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False, json_schema_extra=without_titles)


class QuantitativeNMR(_Instrument):
    """Mass fraction in a weighed mixture by qNMR with a weighed internal standard."""

    method: Literal["qnmr"]
    sample_mg: Positive
    standard_mg: Positive
    standard_purity_pct: Percent
    analyte_integral: Nonnegative
    standard_integral: Positive
    analyte_nuclei: Count
    standard_nuclei: Count
    analyte_molar_mass_g_mol: Positive
    standard_molar_mass_g_mol: Positive


class BeerLambert(_Instrument):
    """Single absorber. Supply absorbance or percent transmittance and the matching blank."""

    method: Literal["beer_lambert"]
    epsilon_l_mol_cm: Positive
    path_cm: Positive
    absorbance: Nonnegative | None = None
    blank_absorbance: Nonnegative | None = None
    transmittance_pct: Percent | None = None
    blank_transmittance_pct: Percent | None = None
    dilution_factor: Dilution = 1
    molar_mass_g_mol: Positive | None = None


class UVVisibleMixture(_Instrument):
    """Two absorbers A and B at wavelengths 1 and 2. All epsilon values in L/(mol cm)."""

    method: Literal["uv_mixture"]
    path_cm: Positive
    absorbance_1: Nonnegative
    absorbance_2: Nonnegative
    blank_1: Nonnegative = 0
    blank_2: Nonnegative = 0
    epsilon_a1: Nonnegative
    epsilon_a2: Nonnegative
    epsilon_b1: Nonnegative
    epsilon_b2: Nonnegative
    dilution_factor: Dilution = 1


class Polarimetry(_Instrument):
    """Use concentration for specific rotation, pure specific rotation for concentration, both for ee."""

    method: Literal["polarimetry"]
    rotation_deg: Signed
    blank_deg: Signed = 0
    path_dm: Positive
    concentration_g_ml: Positive | None = None
    pure_specific_rotation: Signed | None = Field(
        default=None, description="Signed value in ° mL/(g dm)."
    )


class NernstPotential(_Instrument):
    """Potential at a dimensionless activity quotient for the reaction as written."""

    method: Literal["nernst"]
    standard_v: Signed
    electrons: Count
    reaction_quotient: Positive
    temperature_k: Temperature = 298.15


class IonSelectiveElectrode(_Instrument):
    """Matched matrix. Give either signed slope or signed ion charge for an ideal electrode."""

    method: Literal["ion_selective"]
    standard_mv: Signed
    sample_mv: Signed
    standard_mol_l: Positive
    slope_mv_decade: Signed | None = None
    ion_charge: Annotated[int, Field(ge=-100, le=100)] | None = None
    temperature_k: Temperature | None = None
    dilution_factor: Dilution = 1


class Coulometry(_Instrument):
    """Charge magnitude or constant current magnitude and time. Electrons per analyte unit."""

    method: Literal["coulometry"]
    electrons: Count
    charge_c: Positive | None = None
    current_ma: Positive | None = None
    time_s: Positive | None = None
    blank_c: Nonnegative = 0
    efficiency_pct: Percent = 100
    molar_mass_g_mol: Positive | None = None
    volume_ml: Positive | None = None


class Conductivity(_Instrument):
    """Conductivity from cell constant and resistance or conductance."""

    method: Literal["conductivity"]
    cell_constant_cm_inv: Positive
    resistance_ohm: Positive | None = None
    conductance_ms: Positive | None = None
    blank_ms_cm: Nonnegative = 0
    concentration_mol_l: Positive | None = None


class OpticalCalibration(_Instrument):
    """Fixed conditions. Use intensity for emission, absorbance for AAS or band response for IR."""

    method: Literal["fluorimetry", "aas", "flame_photometry", "quantitative_ir"]
    standards_mg_l: list[Nonnegative] = Field(min_length=3, max_length=100)
    signals: list[Signed] = Field(min_length=3, max_length=100)
    sample_signal: Signed
    dilution_factor: Dilution = 1


class MultiUV(_Instrument):
    """One row per wavelength, one column per component. Blank-corrected absorbances."""

    method: Literal["uv_multicomponent"]
    epsilon_l_mol_cm: list[Annotated[list[Nonnegative], Field(min_length=3, max_length=12)]] = Field(
        min_length=3, max_length=100
    )
    absorbances: list[Signed] = Field(min_length=3, max_length=100)
    path_cm: Positive
    dilution_factor: Dilution = 1


class DerivativeSpectrum(_Instrument):
    """Three adjacent points in wavelength order. Derivatives at the central point."""

    method: Literal["derivative_spectroscopy"]
    wavelengths_nm: list[Positive] = Field(min_length=3, max_length=3)
    absorbances: list[Signed] = Field(min_length=3, max_length=3)


InstrumentRequest = (
    OpticalCalibration | MultiUV | DerivativeSpectrum
    | QuantitativeNMR
    | BeerLambert
    | UVVisibleMixture
    | Polarimetry
    | NernstPotential
    | IonSelectiveElectrode
    | Coulometry
    | Conductivity
)


def _nonzero(value: float, name: str) -> float:
    if abs(value) < 1e-30:
        raise ValueError(f"{name} must be nonzero with magnitude at least 1e-30.")
    return value


def _net(value: float, blank: float) -> float:
    if blank > value:
        raise ValueError("The blank exceeds the reading. Check the baseline and units.")
    return value - blank


def _qnmr(r: QuantitativeNMR) -> str:
    ratio = (r.analyte_integral / r.analyte_nuclei) / (
        r.standard_integral / r.standard_nuclei
    )
    mass = (
        ratio
        * r.standard_mg
        * r.standard_purity_pct
        / 100
        * (r.analyte_molar_mass_g_mol / r.standard_molar_mass_g_mol)
    )
    pct = mass / r.sample_mg * 100
    return (
        "# Quantitative NMR\n\n"
        f"nₓ/nₛ = (Iₓ/Nₓ)/(Iₛ/Nₛ) = ({r.analyte_integral:g}/{r.analyte_nuclei})"
        f"/({r.standard_integral:g}/{r.standard_nuclei}) = {ratio:.7g}\n\n"
        f"mₓ = {ratio:.7g} × {r.standard_mg:g} mg × ({r.standard_purity_pct:g}/100)"
        f" × ({r.analyte_molar_mass_g_mol:g}/{r.standard_molar_mass_g_mol:g}) = **{mass:.7g} mg**\n\n"
        f"Mass fraction = {mass:.7g} / {r.sample_mg:g} × 100 = **{pct:.7g} %**\n\n"
        "Requires resolved, fully relaxed signals of the same isotope on one integral scale."
        + (
            " Result above 100 %. Check integration, masses and purity."
            if pct > 100
            else ""
        )
    )


def _beer(r: BeerLambert) -> str:
    if (
        r.absorbance is not None
        and r.transmittance_pct is None
        and r.blank_transmittance_pct is None
    ):
        blank = r.blank_absorbance or 0
        a = _net(r.absorbance, blank)
        working = f"{r.absorbance:g} − {blank:g}"
    elif (
        r.transmittance_pct is not None
        and r.absorbance is None
        and r.blank_absorbance is None
    ):
        blank = r.blank_transmittance_pct or 100
        if r.transmittance_pct > blank:
            raise ValueError(
                "Transmission exceeds blank transmission. Check the baseline."
            )
        a = math.log10(blank / r.transmittance_pct)
        working = f"log₁₀({blank:g}/{r.transmittance_pct:g})"
    else:
        raise ValueError(
            "Use absorbance or transmittance_pct with the matching blank only."
        )
    c = a / (r.epsilon_l_mol_cm * r.path_cm)
    stock = c * r.dilution_factor
    text = (
        "# Beer–Lambert law\n\n"
        f"A = {working} = {a:.7g}\n\n"
        f"c = A/(εl) = {a:.7g}/({r.epsilon_l_mol_cm:g} × {r.path_cm:g}) = **{c:.7g} mol/L**\n\n"
        f"Original = {c:.7g} × {r.dilution_factor:g} = **{stock:.7g} mol/L**"
    )
    if r.molar_mass_g_mol is not None:
        text += (
            f"\n\nOriginal mass concentration = {stock:.7g} × {r.molar_mass_g_mol:g} × 1000"
            f" = **{stock * r.molar_mass_g_mol * 1000:.7g} mg/L**"
        )
    return text + "\n\nCheck that the measured absorbance is in the linear range."


def _mixture(r: UVVisibleMixture) -> str:
    a, b = r.epsilon_a1, r.epsilon_b1
    c, d = r.epsilon_a2, r.epsilon_b2
    y1 = _net(r.absorbance_1, r.blank_1) / r.path_cm
    y2 = _net(r.absorbance_2, r.blank_2) / r.path_cm
    det = a * d - b * c
    # Konditionszahl in der Maximumsnorm für die 2×2-Matrix.
    scale = max(a + b, c + d) * max(d + b, c + a)
    if abs(det) <= 1e-9 * scale:
        raise ValueError(
            "Wavelengths cannot resolve both absorbers reliably. Choose independent responses."
        )
    x = (d * y1 - b * y2) / det
    y = (a * y2 - c * y1) / det
    if min(x, y) < -1e-12 * max(abs(x), abs(y)):
        raise ValueError(
            "Negative concentration. Check the blanks, absorptivities and mixture model."
        )
    x, y = max(x, 0), max(y, 0)
    return (
        "# Two-wavelength spectrophotometry\n\n"
        f"({r.absorbance_1:g} − {r.blank_1:g})/{r.path_cm:g} = {a:g} cA + {b:g} cB\n\n"
        f"({r.absorbance_2:g} − {r.blank_2:g})/{r.path_cm:g} = {c:g} cA + {d:g} cB\n\n"
        f"Solving the additive absorbance equations gives cA = {x:.7g}, cB = {y:.7g} mol/L.\n\n"
        f"Original (× {r.dilution_factor:g}): A **{x * r.dilution_factor:.7g} mol/L**, "
        f"B **{y * r.dilution_factor:.7g} mol/L**."
        + (
            " Poorly conditioned response. Small errors may dominate."
            if scale / abs(det) > 100
            else ""
        )
    )


def _polar(r: Polarimetry) -> str:
    angle = r.rotation_deg - r.blank_deg
    pure = r.pure_specific_rotation
    text = (
        "# Polarimetry\n\n"
        f"α = {r.rotation_deg:g} − ({r.blank_deg:g}) = {angle:.7g}°\n\n"
    )
    if pure is not None:
        _nonzero(pure, "pure_specific_rotation")
        text += "Use the same wavelength, solvent and temperature as the reference.\n\n"
    if r.concentration_g_ml is None:
        if pure is None:
            raise ValueError("Provide concentration_g_ml or pure_specific_rotation.")
        concentration = angle / (r.path_dm * pure)
        if concentration < 0:
            raise ValueError("Opposite signs. Check the reference enantiomer.")
        return text + (
            f"For the pure enantiomer, c = α/(l[α]) = {angle:.7g}/({r.path_dm:g} × "
            f"({pure:g})) = **{concentration:.7g} g/mL**"
        )
    specific = angle / (r.path_dm * r.concentration_g_ml)
    text += (
        f"[α] = α/(lc) = {angle:.7g}/({r.path_dm:g} × {r.concentration_g_ml:g})"
        f" = **{specific:.7g} ° mL/(g dm)**"
    )
    if pure is not None:
        ee = specific / pure * 100
        if abs(ee) > 100 + 1e-10:
            raise ValueError(
                "Absolute ee exceeds 100 %. Check reference conditions and concentration."
            )
        ee = max(-100, min(100, ee))
        text += (
            f"\n\nAssuming only the two enantiomers, signed ee = {specific:.7g}/({pure:g}) × 100"
            f" = **{ee:.7g} %**. Reference fraction (100 + ee)/2 = **{(100 + ee) / 2:.7g} %**, "
            f"opposite **{(100 - ee) / 2:.7g} %**."
        )
    return text


def _nernst(r: NernstPotential) -> str:
    e = r.standard_v - _R * r.temperature_k / (r.electrons * _F) * math.log(
        r.reaction_quotient
    )
    return (
        "# Nernst potential\n\n"
        "E = E° − RT ln(Q)/(nF)\n\n"
        f"E = {r.standard_v:g} − {_R:.8g} × {r.temperature_k:g} × ln({r.reaction_quotient:g})"
        f"/({r.electrons} × {_F:.8g}) = **{e:.7g} V**\n\n"
        "Use dimensionless activities for the reaction in the direction corresponding to E°."
    )


def _ise(r: IonSelectiveElectrode) -> str:
    if r.ion_charge is not None and r.slope_mv_decade is None:
        z = _nonzero(r.ion_charge, "ion_charge")
        t = r.temperature_k or 298.15
        slope = math.log(10) * 1000 * _R * t / (z * _F)
        basis = f"Ideal slope S = 1000 ln(10) RT/(zF) at {t:g} K, z = {z:g}"
    elif (
        r.ion_charge is None
        and r.slope_mv_decade is not None
        and r.temperature_k is None
    ):
        slope = _nonzero(r.slope_mv_decade, "slope_mv_decade")
        basis = "Measured slope S"
    else:
        raise ValueError(
            "Provide ion_charge with optional temperature_k or slope_mv_decade alone."
        )
    log_c = math.log10(r.standard_mol_l) + (r.sample_mv - r.standard_mv) / slope
    if not -300 <= log_c <= 300 - math.log10(r.dilution_factor):
        raise ValueError(
            "Concentration outside numeric range. Check units, electrode sign and slope."
        )
    c = 10**log_c
    return (
        "# Ion-selective electrode\n\n"
        f"{basis} = {slope:.7g} mV/decade.\n\n"
        f"c = cₛ × 10^((E − Eₛ)/S) = {r.standard_mol_l:g} × "
        f"10^(({r.sample_mv:g} − ({r.standard_mv:g}))/({slope:.7g})) = **{c:.7g} mol/L**\n\n"
        f"Original = {c:.7g} × {r.dilution_factor:g} = **{c * r.dilution_factor:.7g} mol/L**\n\n"
        "Assumes equal activity coefficients, matched temperature and a linear electrode response in log activity."
    )


def _coulometry(r: Coulometry) -> str:
    if r.charge_c is not None and r.current_ma is None and r.time_s is None:
        q = r.charge_c
        work = f"Q = {q:.8g} C"
    elif r.charge_c is None and r.current_ma is not None and r.time_s is not None:
        q = r.current_ma * r.time_s / 1000
        work = f"Q = It = {r.current_ma:g} × {r.time_s:g}/1000 = {q:.8g} C"
    else:
        raise ValueError("Supply integrated charge_c or both current_ma and time_s.")
    mol = _net(q, r.blank_c) * (r.efficiency_pct / 100) / (r.electrons * _F)
    text = (
        f"# Coulometry\n\n{work}\n\n"
        f"n = (Q − Qblank)η/(zF) = ({q:.8g} − {r.blank_c:g}) × ({r.efficiency_pct:g}/100)"
        f"/({r.electrons} × {_F:.8g}) = **{mol:.7g} mol**"
    )
    if r.molar_mass_g_mol is not None:
        text += (
            f"\n\nm = {mol:.7g} × {r.molar_mass_g_mol:g} × 1000"
            f" = **{mol * r.molar_mass_g_mol * 1000:.7g} mg**"
        )
    if r.volume_ml is not None:
        text += f"\n\nc = {mol:.7g} × 1000/{r.volume_ml:g} = **{mol * 1000 / r.volume_ml:.7g} mol/L**"
    return text


def _conductivity(r: Conductivity) -> str:
    if r.resistance_ohm is not None and r.conductance_ms is None:
        g = 1000 / r.resistance_ohm
        work = f"G = 1000/R = 1000/{r.resistance_ohm:g} = {g:.7g} mS"
    elif r.resistance_ohm is None and r.conductance_ms is not None:
        g = r.conductance_ms
        work = f"G = {g:.7g} mS"
    else:
        raise ValueError("Provide resistance_ohm or conductance_ms.")
    k = _net(g * r.cell_constant_cm_inv, r.blank_ms_cm)
    text = (
        f"# Conductivity\n\n{work}\n\n"
        f"κ = Kcell G − κblank = {r.cell_constant_cm_inv:g} × {g:.7g} − {r.blank_ms_cm:g}"
        f" = **{k:.7g} mS/cm**"
    )
    if r.concentration_mol_l is not None:
        text += (
            f"\n\nΛ = κ (mS/cm) / c (mol/L) = {k:.7g}/{r.concentration_mol_l:g}"
            f" = **{k / r.concentration_mol_l:.7g} S cm²/mol**"
        )
    return text + "\n\nUse cell calibration and blank at the measurement temperature."


def _optical(q: OpticalCalibration) -> str:
    from chempane.calibration import detection_limits, interpolate, linear_regression

    if len(set(q.standards_mg_l)) < 3:
        raise ValueError("Provide at least three distinct concentration levels.")
    fit = linear_regression(q.standards_mg_l, q.signals)
    if fit["slope"] <= 0:
        raise ValueError("Expected increasing response. Check standards and signals.")
    point = interpolate(q.sample_signal, fit)
    if point["extrapolated"]:
        raise ValueError("Sample outside the calibrated range. Adjust dilution or standards.")
    c = point["concentration"]
    loq = detection_limits(fit)["loq"]
    header = (
        f"# {q.method.replace('_', ' ').upper()} calibration\n\n"
        f"{fit['equation']}, R² = {fit['r_squared']:.6g}. Check linearity and matrix matching.\n\n"
    )
    if loq and c < loq:
        return header + f"Content withheld: vial below estimated LOQ = 10 × s(y) / |a| = {loq:.6g} mg/L."
    limit = f"Estimated LOQ = {loq:.6g} mg/L." if loq else "No measurable residual scatter to estimate LOQ."
    return (
        header + f"{limit} {point['substitution']} = {c:.6g} mg/L. "
        f"Original = {c:.6g} × {q.dilution_factor:g} = **{c * q.dilution_factor:.6g} mg/L**."
    )


def _multi_uv(q: MultiUV) -> str:
    import numpy as np

    rows = q.epsilon_l_mol_cm
    n = len(rows[0])
    if len(rows) != len(q.absorbances) or len(rows) < n or any(len(row) != n for row in rows):
        raise ValueError("Supply a rectangular matrix with one row per reading and at least as many rows as columns.")
    matrix = np.asarray(rows) * q.path_cm
    try:
        c, _, rank, _ = np.linalg.lstsq(matrix, q.absorbances, rcond=1e-10)
    except np.linalg.LinAlgError as exc:
        raise ValueError("Unable to resolve the component spectra.") from exc
    if rank < n:
        raise ValueError("Spectra are dependent or ill-conditioned. Choose different wavelengths.")
    if min(c) < -1e-12 * max(abs(c)):
        raise ValueError("Negative concentration. Check the blank and component spectra.")
    # Rechenrauschen ist kein Messwert: Anteile und Restnorm unter 1e-9 des Größten gelten als 0,
    # sonst druckt jede Plattform eine andere Zahl um 1e-16 (Live-Vergleich 18.12.2026).
    c = np.where(c > 1e-9 * max(c), c, 0.0)
    residual = np.linalg.norm(matrix @ c - q.absorbances)
    if residual <= 1e-9 * np.linalg.norm(q.absorbances):
        shown = "0 (below numerical precision)"
    else:
        shown = f"{residual:.6g}"
    levels = ", ".join(f"{v:.6g}" for v in c * q.dilution_factor)
    return (
        "# UV/Vis mixture\n\n"
        f"Least squares A = {q.path_cm:g} cm × ε × c, residual norm = {shown}. "
        f"Original (c × {q.dilution_factor:g}, column order): **{levels} mol/L**."
    )


def _derivatives(q: DerivativeSpectrum) -> str:
    x, y, z = q.wavelengths_nm
    if not x < y < z:
        raise ValueError("Wavelengths must increase strictly.")
    a, b, c = q.absorbances
    h, k = y - x, z - y
    left, right = (b - a) / h, (c - b) / k
    first = (k * left + h * right) / (h + k)
    second = 2 * (right - left) / (h + k)
    return (
        f"# Local quadratic at {y:g} nm\n\n"
        f"Intervals h, k = {h:g}, {k:g} nm. Slopes L, R = {left:.6g}, {right:.6g} nm⁻¹. "
        f"A′ = (kL + hR)/(h+k), A″ = 2(R−L)/(h+k): **{first:.6g} nm⁻¹, {second:.6g} nm⁻²**."
    )


def evaluate(request: InstrumentRequest) -> str:
    """Render a validated instrument calculation as Markdown."""
    match request:
        case OpticalCalibration():
            return _optical(request)
        case MultiUV():
            return _multi_uv(request)
        case DerivativeSpectrum():
            return _derivatives(request)
        case QuantitativeNMR():
            return _qnmr(request)
        case BeerLambert():
            return _beer(request)
        case UVVisibleMixture():
            return _mixture(request)
        case Polarimetry():
            return _polar(request)
        case NernstPotential():
            return _nernst(request)
        case IonSelectiveElectrode():
            return _ise(request)
        case Coulometry():
            return _coulometry(request)
        case Conductivity():
            return _conductivity(request)
        case _:
            raise ValueError("Unsupported instrument method.")
