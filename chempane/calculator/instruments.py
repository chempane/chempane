"""Instrumental analysis from measured quantities, with explicit units and working."""

from __future__ import annotations

import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from chempane.calculator.schema import without_titles
from chempane.calculator.working import Caution, Step, Working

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


def _qnmr(r: QuantitativeNMR) -> Working:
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
    w = Working("Quantitative NMR", "\n\n")
    w.eq(Step("nₓ/nₛ", "(Iₓ/Nₓ)/(Iₛ/Nₛ)", f"({r.analyte_integral:g}/{r.analyte_nuclei})/({r.standard_integral:g}/{r.standard_nuclei})",
              ratio, "{:.7g}"))
    w.eq(Step("mₓ", put=f"{ratio:.7g} × {r.standard_mg:g} mg × ({r.standard_purity_pct:g}/100)"
              f" × ({r.analyte_molar_mass_g_mol:g}/{r.standard_molar_mass_g_mol:g})", value=mass, fmt="{:.7g} mg"), bold=True)
    w.eq(Step("Mass fraction", put=f"{mass:.7g} / {r.sample_mg:g} × 100", value=pct, fmt="{:.7g} %"), bold=True)
    w.say("Requires resolved, fully relaxed signals of the same isotope on one integral scale.")
    if pct > 100:
        w.also(Caution("Result above 100 %. Check integration, masses and purity."))
    return w


def _beer(r: BeerLambert) -> Working:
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
    w = Working("Beer–Lambert law", "\n\n")
    w.eq(Step("A", put=working, value=a, fmt="{:.7g}"))
    w.eq(Step("c", "A/(εl)", f"{a:.7g}/({r.epsilon_l_mol_cm:g} × {r.path_cm:g})", c, "{:.7g} mol/L"), bold=True)
    w.eq(Step("Original", put=f"{c:.7g} × {r.dilution_factor:g}", value=stock, fmt="{:.7g} mol/L"), bold=True)
    if r.molar_mass_g_mol is not None:
        w.eq(Step("Original mass concentration", put=f"{stock:.7g} × {r.molar_mass_g_mol:g} × 1000",
                  value=stock * r.molar_mass_g_mol * 1000, fmt="{:.7g} mg/L"), bold=True)
    w.say("Check that the measured absorbance is in the linear range.")
    return w


def _mixture(r: UVVisibleMixture) -> Working:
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
    w = Working("Two-wavelength spectrophotometry", "\n\n")
    for n, reading, blank, ea, eb in ((1, r.absorbance_1, r.blank_1, a, b), (2, r.absorbance_2, r.blank_2, c, d)):
        w.add("{s.put} = {s.shown}", s=Step(title=f"Wavelength {n}", put=f"({reading:g} − {blank:g})/{r.path_cm:g}",
                                            value=f"{ea:g} cA + {eb:g} cB"))
    solving = "Solving the additive absorbance equations"
    w.add("{a.title} gives {a.symbol} = {a.shown}, {b.symbol} = {b.shown} mol/L.",
          a=Step("cA", title=solving, value=x, fmt="{:.7g}", unit="mol/L"),
          b=Step("cB", title=solving, value=y, fmt="{:.7g}", unit="mol/L"))
    w.add("Original ({a.formula}): {a.symbol} **{a.shown}**, {b.symbol} **{b.shown}**.", results=("a", "b"),
          a=Step("A", f"× {r.dilution_factor:g}", value=x * r.dilution_factor, fmt="{:.7g} mol/L", title="Original"),
          b=Step("B", f"× {r.dilution_factor:g}", value=y * r.dilution_factor, fmt="{:.7g} mol/L", title="Original"))
    if scale / abs(det) > 100:
        w.also(Caution("Poorly conditioned response. Small errors may dominate."))
    return w


def _polar(r: Polarimetry) -> Working:
    angle = r.rotation_deg - r.blank_deg
    pure = r.pure_specific_rotation
    w = Working("Polarimetry", "\n\n")
    w.eq(Step("α", put=f"{r.rotation_deg:g} − ({r.blank_deg:g})", value=angle, fmt="{:.7g}°"))
    if pure is not None:
        _nonzero(pure, "pure_specific_rotation")
        w.say("Use the same wavelength, solvent and temperature as the reference.")
    if r.concentration_g_ml is None:
        if pure is None:
            raise ValueError("Provide concentration_g_ml or pure_specific_rotation.")
        concentration = angle / (r.path_dm * pure)
        if concentration < 0:
            raise ValueError("Opposite signs. Check the reference enantiomer.")
        w.add("{c.note}, {c.symbol} = {c.formula} = {c.put} = **{c.shown}**", results=("c",),
              c=Step("c", "α/(l[α])", f"{angle:.7g}/({r.path_dm:g} × ({pure:g}))", concentration, "{:.7g} g/mL",
                     note="For the pure enantiomer"))
        return w
    specific = angle / (r.path_dm * r.concentration_g_ml)
    w.eq(Step("[α]", "α/(lc)", f"{angle:.7g}/({r.path_dm:g} × {r.concentration_g_ml:g})", specific, "{:.7g} ° mL/(g dm)"), bold=True)
    if pure is not None:
        ee = specific / pure * 100
        if abs(ee) > 100 + 1e-10:
            raise ValueError(
                "Absolute ee exceeds 100 %. Check reference conditions and concentration."
            )
        ee = max(-100, min(100, ee))
        w.add("{e.note}, {e.symbol} = {e.put} = **{e.shown}**. {r.symbol} {r.formula} = **{r.shown}**, {o.symbol} **{o.shown}**.",
              results=("e", "r", "o"),
              e=Step("signed ee", put=f"{specific:.7g}/({pure:g}) × 100", value=ee, fmt="{:.7g} %",
                     note="Assuming only the two enantiomers"),
              r=Step("Reference fraction", "(100 + ee)/2", value=(100 + ee) / 2, fmt="{:.7g} %"),
              o=Step("opposite", value=(100 - ee) / 2, fmt="{:.7g} %"))
    return w


def _nernst(r: NernstPotential) -> Working:
    e = r.standard_v - _R * r.temperature_k / (r.electrons * _F) * math.log(
        r.reaction_quotient
    )
    w = Working("Nernst potential", "\n\n")
    w.add("{E.symbol} = {E.formula}\n\n{E.symbol} = {E.put} = **{E.shown}**", results=("E",),
          E=Step("E", "E° − RT ln(Q)/(nF)", f"{r.standard_v:g} − {_R:.8g} × {r.temperature_k:g} × ln({r.reaction_quotient:g})"
                 f"/({r.electrons} × {_F:.8g})", e, "{:.7g} V"))
    w.say("Use dimensionless activities for the reaction in the direction corresponding to E°.")
    return w


def _ise(r: IonSelectiveElectrode) -> Working:
    if r.ion_charge is not None and r.slope_mv_decade is None:
        z = _nonzero(r.ion_charge, "ion_charge")
        t = r.temperature_k or 298.15
        slope = math.log(10) * 1000 * _R * t / (z * _F)
        basis = Step("Ideal slope S", f"1000 ln(10) RT/(zF) at {t:g} K, z = {z:g}", value=slope, fmt="{:.7g} mV/decade")
    elif (
        r.ion_charge is None
        and r.slope_mv_decade is not None
        and r.temperature_k is None
    ):
        slope = _nonzero(r.slope_mv_decade, "slope_mv_decade")
        basis = Step("Measured slope S", value=slope, fmt="{:.7g} mV/decade")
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
    w = Working("Ion-selective electrode", "\n\n")
    w.eq(basis, after=".")
    w.eq(Step("c", "cₛ × 10^((E − Eₛ)/S)", f"{r.standard_mol_l:g} × 10^(({r.sample_mv:g} − ({r.standard_mv:g}))/({slope:.7g}))",
              c, "{:.7g} mol/L"), bold=True)
    w.eq(Step("Original", put=f"{c:.7g} × {r.dilution_factor:g}", value=c * r.dilution_factor, fmt="{:.7g} mol/L"), bold=True)
    w.say("Assumes equal activity coefficients, matched temperature and a linear electrode response in log activity.")
    return w


def _coulometry(r: Coulometry) -> Working:
    if r.charge_c is not None and r.current_ma is None and r.time_s is None:
        q = r.charge_c
        charge = Step("Q", value=q, fmt="{:.8g} C")
    elif r.charge_c is None and r.current_ma is not None and r.time_s is not None:
        q = r.current_ma * r.time_s / 1000
        charge = Step("Q", "It", f"{r.current_ma:g} × {r.time_s:g}/1000", q, "{:.8g} C")
    else:
        raise ValueError("Supply integrated charge_c or both current_ma and time_s.")
    mol = _net(q, r.blank_c) * (r.efficiency_pct / 100) / (r.electrons * _F)
    w = Working("Coulometry", "\n\n")
    w.eq(charge)
    w.eq(Step("n", "(Q − Qblank)η/(zF)", f"({q:.8g} − {r.blank_c:g}) × ({r.efficiency_pct:g}/100)/({r.electrons} × {_F:.8g})",
              mol, "{:.7g} mol"), bold=True)
    if r.molar_mass_g_mol is not None:
        w.eq(Step("m", put=f"{mol:.7g} × {r.molar_mass_g_mol:g} × 1000", value=mol * r.molar_mass_g_mol * 1000, fmt="{:.7g} mg"), bold=True)
    if r.volume_ml is not None:
        w.eq(Step("c", put=f"{mol:.7g} × 1000/{r.volume_ml:g}", value=mol * 1000 / r.volume_ml, fmt="{:.7g} mol/L"), bold=True)
    return w


def _conductivity(r: Conductivity) -> Working:
    if r.resistance_ohm is not None and r.conductance_ms is None:
        g = 1000 / r.resistance_ohm
        conductance = Step("G", "1000/R", f"1000/{r.resistance_ohm:g}", g, "{:.7g} mS")
    elif r.resistance_ohm is None and r.conductance_ms is not None:
        g = r.conductance_ms
        conductance = Step("G", value=g, fmt="{:.7g} mS")
    else:
        raise ValueError("Provide resistance_ohm or conductance_ms.")
    k = _net(g * r.cell_constant_cm_inv, r.blank_ms_cm)
    w = Working("Conductivity", "\n\n")
    w.eq(conductance)
    w.eq(Step("κ", "Kcell G − κblank", f"{r.cell_constant_cm_inv:g} × {g:.7g} − {r.blank_ms_cm:g}", k, "{:.7g} mS/cm"), bold=True)
    if r.concentration_mol_l is not None:
        w.eq(Step("Λ", "κ (mS/cm) / c (mol/L)", f"{k:.7g}/{r.concentration_mol_l:g}", k / r.concentration_mol_l,
                  "{:.7g} S cm²/mol"), bold=True)
    w.say("Use cell calibration and blank at the measurement temperature.")
    return w


def _optical(q: OpticalCalibration) -> Working:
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
    w = Working(f"{q.method.replace('_', ' ').upper()} calibration", "\n\n")
    w.add("{f.shown}, {r.symbol} = {r.shown}.", f=Step(title="Fit", value=fit["equation"]),
          r=Step("R²", value=fit["r_squared"], fmt="{:.6g}"))
    w.also("Check linearity and matrix matching.")
    if loq and c < loq:
        w.say(Caution(f"Content withheld: vial below estimated LOQ = 10 × s(y) / |a| = {loq:.6g} mg/L."))
        return w
    if loq:
        w.add("{s.symbol} = {s.shown}.", s=Step("Estimated LOQ", value=loq, fmt="{:.6g} mg/L"))
    else:
        w.say("No measurable residual scatter to estimate LOQ.")
    w.add("{c.put} = {c.shown}. {o.symbol} = {o.put} = **{o.shown}**.", results=("o",), cont=True,
          c=Step(title="Vial", put=point["substitution"], value=c, fmt="{:.6g} mg/L"),
          o=Step("Original", put=f"{c:.6g} × {q.dilution_factor:g}", value=c * q.dilution_factor, fmt="{:.6g} mg/L"))
    return w


def _multi_uv(q: MultiUV) -> Working:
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
    w = Working("UV/Vis mixture", "\n\n")
    w.add("Least squares {a.symbol} = {a.formula}, {r.symbol} = {r.shown}. {o.symbol} ({o.note}): **{o.shown}**.", results=("o",),
          a=Step("A", f"{q.path_cm:g} cm × ε × c", title="Least squares"), r=Step("residual norm", value=shown),
          o=Step("Original", value=f"{levels} mol/L", note=f"c × {q.dilution_factor:g}, column order"))
    return w


def _derivatives(q: DerivativeSpectrum) -> Working:
    x, y, z = q.wavelengths_nm
    if not x < y < z:
        raise ValueError("Wavelengths must increase strictly.")
    a, b, c = q.absorbances
    h, k = y - x, z - y
    left, right = (b - a) / h, (c - b) / k
    first = (k * left + h * right) / (h + k)
    second = 2 * (right - left) / (h + k)
    w = Working(f"Local quadratic at {y:g} nm", "\n\n")
    w.add("{i.symbol} = {i.shown}. {s.symbol} = {s.shown}. {f.symbol} = {f.formula}, {g.symbol} = {g.formula}: **{f.shown}, {g.shown}**.",
          results=("f", "g"), i=Step("Intervals h, k", value=f"{h:g}, {k:g} nm"),
          s=Step("Slopes L, R", value=f"{left:.6g}, {right:.6g} nm⁻¹"),
          f=Step("A′", "(kL + hR)/(h+k)", value=first, fmt="{:.6g} nm⁻¹"),
          g=Step("A″", "2(R−L)/(h+k)", value=second, fmt="{:.6g} nm⁻²"))
    return w


def evaluate(request: InstrumentRequest) -> Working:
    """Worked calculation for a validated instrument request."""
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
