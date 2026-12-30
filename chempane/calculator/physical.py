"""Worked physical chemistry calculations for dilute solutions and laboratory measurements."""

from math import exp, expm1, fsum, log1p, log10
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from chempane.calculator.schema import without_titles
from chempane.calculator.working import Step, Working

Positive = Annotated[float, Field(ge=1e-12, le=1e12)]
Nonnegative = Annotated[float, Field(ge=0, le=1e12)]
Celsius = Annotated[float, Field(gt=-273.15, le=1e6)]
Coefficient = Annotated[int, Field(ge=1, le=10)]
R = 8.31446261815324  # kPa L / (mol K)


class _PhysicalInput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False, json_schema_extra=without_titles)


class Partition(_PhysicalInput):
    """Equilibrium concentrations of the same analyte in both phases."""

    method: Literal["partition"]
    organic_mg_l: Positive
    aqueous_mg_l: Positive


class Extraction(_PhysicalInput):
    """Successive fresh organic portions. D = organic / aqueous concentration."""

    method: Literal["extraction"]
    distribution_ratio: Positive
    aqueous_ml: Positive
    portions_ml: list[Positive] = Field(min_length=1, max_length=20)
    initial_mg: Positive | None = None


class SolubilityProduct(_PhysicalInput):
    """Ion counts per formula unit and either molar solubility or Ksp."""

    method: Literal["solubility_product"]
    cations: Coefficient
    anions: Coefficient
    solubility_mol_l: Positive | None = None
    ksp: Annotated[float, Field(ge=1e-240, le=1e260)] | None = None


class GasVolumetry(_PhysicalInput):
    """Absolute gas pressure, including vapor. Supply dry analyte mass for molar mass."""

    method: Literal["gas_volumetry"]
    gas_ml: Positive
    total_kpa: Positive
    vapor_kpa: Nonnegative = 0
    temperature_k: Positive
    mass_g: Positive | None = None


class Calorimetry(_PhysicalInput):
    """Constant-pressure experiment with solution and vessel at the same initial temperature."""

    method: Literal["calorimetry"]
    solution_g: Positive
    specific_heat_j_g_k: Positive
    calorimeter_j_k: Nonnegative = 0
    initial_c: Celsius
    final_c: Celsius
    reaction_mol: Positive | None = None


class ColligativeMass(_PhysicalInput):
    """Use positive solvent constant Kf or Kb and solvent mass alone."""

    method: Literal["cryoscopy", "ebullioscopy"]
    solvent_c: Celsius
    solution_c: Celsius
    constant_k_kg_mol: Positive
    solvent_g: Positive
    solute_g: Positive
    vant_hoff: Positive = 1


class Osmometry(_PhysicalInput):
    """Osmotic pressure against pure solvent. Supply solute mass per liter for molar mass."""

    method: Literal["osmometry"]
    osmotic_kpa: Positive
    temperature_k: Positive
    vant_hoff: Positive = 1
    mass_concentration_g_l: Positive | None = None


class Density(_PhysicalInput):
    method: Literal["density"]
    mass_g: Positive
    volume_ml: Positive


class Pycnometry(_PhysicalInput):
    """Empty and filled vessel masses at one temperature and fill level."""

    method: Literal["pycnometry"]
    empty_g: Positive
    with_reference_g: Positive
    with_sample_g: Positive
    reference_g_ml: Positive


class Viscosity(_PhysicalInput):
    """Relative capillary measurement. Reference viscosity in millipascal seconds."""

    method: Literal["viscosity"]
    sample_s: Positive
    reference_s: Positive
    sample_g_ml: Positive
    reference_g_ml: Positive
    reference_mpa_s: Positive


PhysicalRequest = (
    Partition | Extraction | SolubilityProduct | GasVolumetry | Calorimetry
    | ColligativeMass | Osmometry | Density | Pycnometry | Viscosity
)


def _extraction(q: Extraction) -> Working:
    d, water = q.distribution_ratio, q.aqueous_ml
    # log1p und expm1 erhalten auch kleinste Ausbeuten bei sehr kleinem D.
    loss = fsum(log1p(d * v / water) for v in q.portions_ml)
    remaining = exp(-loss)
    recovery = -expm1(-loss)
    portions = ", ".join(f"{v:.15g}" for v in q.portions_ml)
    w = Working("Liquid–liquid extraction", "\n\n")
    w.say("Assumes constant D and aqueous volume, equilibrium with each fresh portion and complete phase separation.")
    w.add("{d.symbol} = {d.shown}, {v.symbol} = {v.shown}, {p.symbol} = {p.shown}.",
          d=Step("D", value=d, fmt="{:.15g}"), v=Step("aqueous volume", value=water, fmt="{:.15g} mL"),
          p=Step("organic portions in mL", value=f"[{portions}]"))
    w.eq(Step("Fraction left", put=f"product of 1 / (1 + {d:.15g} × Vᵢ / {water:.15g}) over all portions", value=remaining, fmt="{:.6g}"))
    w.eq(Step("Recovery", "100 × (1 − fraction left)", value=100 * recovery, fmt="{:.6g} %"), bold=True)
    if q.initial_mg is not None:
        w.add("From {i.shown} initially in water, the {e.symbol} contain **{e.shown}** and the {a.symbol} retains **{a.shown}**.",
              results=("e", "a"), i=Step("Initial amount", value=q.initial_mg, fmt="{:.15g} mg"),
              e=Step("combined extracts", value=q.initial_mg * recovery, fmt="{:.6g} mg"),
              a=Step("aqueous phase", value=q.initial_mg * remaining, fmt="{:.6g} mg"))
    return w


def _solubility(q: SolubilityProduct) -> Working:
    a, b = q.cations, q.anions
    if (q.ksp is None) == (q.solubility_mol_l is None):
        raise ValueError("Provide exactly one of ksp and solubility_mol_l.")
    w = Working("Solubility product", "\n\n")
    w.say("Assumes complete dissociation in pure solvent, unit activity coefficients and no side equilibria. "
          "Concentrations use a 1 mol/L standard state.")
    w.say(f"With s in mol/L, Ksp = ({a} × s)^{a} × ({b} × s)^{b} = {a**a * b**b} × s^{a+b}")
    if q.ksp is not None:
        s = 10 ** ((log10(q.ksp) - a * log10(a) - b * log10(b)) / (a + b))
        w.eq(Step("s", put=f"({q.ksp:.15g} / {a**a * b**b})^(1/{a+b})", value=s, fmt="{:.6g} mol/L"), bold=True)
    else:
        s = q.solubility_mol_l
        w.eq(Step("Ksp", put=f"{a**a * b**b} × ({s:.15g})^{a+b}", value=(a * s)**a * (b * s)**b, fmt="{:.6g}"), bold=True)
    w.add("{c.symbol} = {c.shown}, {a.symbol} = {a.shown}.", c=Step("Cation concentration", value=a * s, fmt="{:.6g} mol/L"),
          a=Step("anion concentration", value=b * s, fmt="{:.6g} mol/L"))
    return w


def _gas(q: GasVolumetry) -> Working:
    pressure = q.total_kpa - q.vapor_kpa
    if pressure <= 0:
        raise ValueError("Vapor pressure must be below total absolute pressure.")
    n = pressure * q.gas_ml / (1000 * R * q.temperature_k)
    w = Working("Gas volumetry", "\n\n")
    w.say("Ideal gas with only solvent vapor present as a second component. "
          "Use absolute pressure corrected for liquid level differences.")
    w.eq(Step("Dry pressure", put=f"{q.total_kpa:.15g} − {q.vapor_kpa:.15g}", value=pressure, fmt="{:.8g} kPa"))
    w.eq(Step("n", "pV / (RT)", f"{pressure:.8g} × ({q.gas_ml:.15g} / 1000) / ({R:.10g} × {q.temperature_k:.15g})", n, "{:.6g} mol"), bold=True)
    if q.mass_g is not None:
        w.eq(Step("M", "m / n", f"{q.mass_g:.15g} g / {n:.8g} mol", q.mass_g / n, "{:.6g} g/mol"), bold=True)
    return w


def _heat(q: Calorimetry) -> Working:
    dt = q.final_c - q.initial_c
    heat = -(q.solution_g * q.specific_heat_j_g_k + q.calorimeter_j_k) * dt
    w = Working("Constant-pressure calorimetry", "\n\n")
    w.say("Assumes no heat loss or other heat sources, constant heat capacities and only pressure–volume work.")
    w.eq(Step("ΔT", put=f"{q.final_c:.15g} − ({q.initial_c:.15g})", value=dt, fmt="{:.8g} K"))
    w.eq(Step("Reaction heat", "−(m c + Ccal) ΔT", f"−({q.solution_g:.15g} × {q.specific_heat_j_g_k:.15g} + "
              f"{q.calorimeter_j_k:.15g}) × ({dt:.8g})", heat or 0, "{:.6g} J"), bold=True)
    if q.reaction_mol is not None:
        w.eq(Step("ΔH per mole of reaction", put=f"{heat or 0:.8g} / (1000 × {q.reaction_mol:.15g})",
                  value=heat / 1000 / q.reaction_mol or 0, fmt="{:.6g} kJ/mol"), bold=True)
    return w


def _colligative(q: ColligativeMass) -> Working:
    freezing = q.method == "cryoscopy"
    high, low = (q.solvent_c, q.solution_c) if freezing else (q.solution_c, q.solvent_c)
    dt = high - low
    if dt < 1e-12:
        raise ValueError("Expected a measurable freezing point depression or boiling point elevation.")
    b = dt / (q.vant_hoff * q.constant_k_kg_mol)
    molar_mass = q.solute_g * 1000 / (b * q.solvent_g)
    w = Working("Freezing point depression" if freezing else "Boiling point elevation", "\n\n")
    w.say("Assumes a dilute solution, nonvolatile solute and the same pressure for both measurements. "
          "The solid phase must be pure solvent for cryoscopy.")
    w.eq(Step("ΔT", put=f"{high:.15g} − ({low:.15g})", value=dt, fmt="{:.8g} K"))
    w.eq(Step("Molality b", "ΔT / (i K)", f"{dt:.8g} / ({q.vant_hoff:.15g} × {q.constant_k_kg_mol:.15g})", b, "{:.6g} mol/kg"), bold=True)
    w.eq(Step("M", "solute mass / (b × solvent mass in kg)", f"{q.solute_g:.15g} / ({b:.8g} × {q.solvent_g:.15g} / 1000)",
              molar_mass, "{:.6g} g/mol"), bold=True)
    return w


def _osmometry(q: Osmometry) -> Working:
    c = q.osmotic_kpa / (q.vant_hoff * R * q.temperature_k)
    w = Working("Osmometry", "\n\n")
    w.say("Assumes a dilute solution separated from pure solvent by a membrane impermeable to the solute.")
    w.eq(Step("c", "π / (i RT)", f"{q.osmotic_kpa:.15g} / ({q.vant_hoff:.15g} × {R:.10g} × {q.temperature_k:.15g})", c, "{:.6g} mol/L"), bold=True)
    if q.mass_concentration_g_l is not None:
        w.eq(Step("M", put=f"{q.mass_concentration_g_l:.15g} g/L / {c:.8g} mol/L", value=q.mass_concentration_g_l / c, fmt="{:.6g} g/mol"), bold=True)
    return w


def _density(q: Density | Pycnometry) -> Working:
    if isinstance(q, Density):
        w = Working("Density", "\n\n")
        w.say("Use net mass and the corresponding volume at the measurement temperature.")
        w.eq(Step("ρ", "m / V", f"{q.mass_g:.15g} g / {q.volume_ml:.15g} mL", q.mass_g / q.volume_ml, "{:.6g} g/mL"), bold=True)
        return w
    ref = q.with_reference_g - q.empty_g
    sample = q.with_sample_g - q.empty_g
    if min(ref, sample) <= 0:
        raise ValueError("Both filled masses must exceed the empty pycnometer mass.")
    volume = ref / q.reference_g_ml
    w = Working("Liquid pycnometry", "\n\n")
    w.say("Use identical fill levels at one temperature without bubbles. Air buoyancy is neglected.")
    w.eq(Step("V", "(filled reference − empty) / ρref", f"({q.with_reference_g:.15g} − {q.empty_g:.15g}) / {q.reference_g_ml:.15g}",
              volume, "{:.8g} mL"))
    w.eq(Step("ρ", "(filled sample − empty) / V", f"({q.with_sample_g:.15g} − {q.empty_g:.15g}) / {volume:.8g}",
              sample / volume, "{:.6g} g/mL"), bold=True)
    return w


def _viscosity(q: Viscosity) -> Working:
    eta = q.reference_mpa_s * q.sample_g_ml * q.sample_s / (q.reference_g_ml * q.reference_s)
    w = Working("Capillary viscosity", "\n\n")
    w.say("Use the same capillary at the same temperature with Newtonian liquids in laminar flow. "
          "Kinetic energy corrections are neglected.")
    w.eq(Step("η", "ηref × ρ t / (ρref tref)", f"{q.reference_mpa_s:.15g} × {q.sample_g_ml:.15g} × {q.sample_s:.15g} / "
              f"({q.reference_g_ml:.15g} × {q.reference_s:.15g})", eta, "{:.6g} mPa·s"), bold=True)
    w.eq(Step("ν", "η / ρ", f"{eta:.8g} / {q.sample_g_ml:.15g}", eta / q.sample_g_ml, "{:.6g} mm²/s"), bold=True)
    return w


def _partition(q: Partition) -> Working:
    d = q.organic_mg_l / q.aqueous_mg_l
    w = Working("Distribution ratio", "\n\n")
    w.say("Use equilibrium totals at fixed temperature and pH. D equals a partition ratio only for a single unchanged chemical form.")
    w.eq(Step("D", "c(organic) / c(aqueous)", f"{q.organic_mg_l:.15g} / {q.aqueous_mg_l:.15g}", d, "{:.6g}"), bold=True)
    w.add("**{s.symbol} = {s.shown}**", results=("s",), s=Step("log10 D", value=log10(d), fmt="{:.6g}"))
    return w


def evaluate(request: PhysicalRequest) -> Working:
    """Return one worked physical chemistry calculation."""
    if isinstance(request, Partition):
        return _partition(request)
    if isinstance(request, Extraction):
        return _extraction(request)
    if isinstance(request, SolubilityProduct):
        return _solubility(request)
    if isinstance(request, GasVolumetry):
        return _gas(request)
    if isinstance(request, Calorimetry):
        return _heat(request)
    if isinstance(request, ColligativeMass):
        return _colligative(request)
    if isinstance(request, Osmometry):
        return _osmometry(request)
    if isinstance(request, (Density, Pycnometry)):
        return _density(request)
    return _viscosity(request)
