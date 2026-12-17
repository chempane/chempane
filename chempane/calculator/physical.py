"""Worked physical chemistry calculations for dilute solutions and laboratory measurements."""

from math import exp, expm1, fsum, log1p, log10
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from chempane.calculator.schema import without_titles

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


def _extraction(q: Extraction) -> list[str]:
    d, water = q.distribution_ratio, q.aqueous_ml
    # log1p und expm1 erhalten auch kleinste Ausbeuten bei sehr kleinem D.
    loss = fsum(log1p(d * v / water) for v in q.portions_ml)
    remaining = exp(-loss)
    recovery = -expm1(-loss)
    portions = ", ".join(f"{v:.15g}" for v in q.portions_ml)
    lines = [
        "# Liquid–liquid extraction",
        "Assumes constant D and aqueous volume, equilibrium with each fresh portion and complete phase separation.",
        f"D = {d:.15g}, aqueous volume = {water:.15g} mL, organic portions in mL = [{portions}].",
        f"Fraction left = product of 1 / (1 + {d:.15g} × Vᵢ / {water:.15g}) over all portions = {remaining:.6g}",
        f"Recovery = 100 × (1 − fraction left) = **{100 * recovery:.6g} %**",
    ]
    if q.initial_mg is not None:
        lines.append(
            f"From {q.initial_mg:.15g} mg initially in water, the combined extracts contain "
            f"**{q.initial_mg * recovery:.6g} mg** and the aqueous phase retains **{q.initial_mg * remaining:.6g} mg**."
        )
    return lines


def _solubility(q: SolubilityProduct) -> list[str]:
    a, b = q.cations, q.anions
    if (q.ksp is None) == (q.solubility_mol_l is None):
        raise ValueError("Provide exactly one of ksp and solubility_mol_l.")
    lines = [
        "# Solubility product",
        "Assumes complete dissociation in pure solvent, unit activity coefficients and no side equilibria. Concentrations use a 1 mol/L standard state.",
        f"With s in mol/L, Ksp = ({a} × s)^{a} × ({b} × s)^{b} = {a**a * b**b} × s^{a+b}",
    ]
    if q.ksp is not None:
        s = 10 ** ((log10(q.ksp) - a * log10(a) - b * log10(b)) / (a + b))
        lines.append(f"s = ({q.ksp:.15g} / {a**a * b**b})^(1/{a+b}) = **{s:.6g} mol/L**")
    else:
        s = q.solubility_mol_l
        k = (a * s)**a * (b * s)**b
        lines.append(f"Ksp = {a**a * b**b} × ({s:.15g})^{a+b} = **{k:.6g}**")
    lines.append(f"Cation concentration = {a*s:.6g} mol/L, anion concentration = {b*s:.6g} mol/L.")
    return lines


def _gas(q: GasVolumetry) -> list[str]:
    pressure = q.total_kpa - q.vapor_kpa
    if pressure <= 0:
        raise ValueError("Vapor pressure must be below total absolute pressure.")
    n = pressure * q.gas_ml / (1000 * R * q.temperature_k)
    lines = [
        "# Gas volumetry",
        "Ideal gas with only solvent vapor present as a second component. Use absolute pressure corrected for liquid level differences.",
        f"Dry pressure = {q.total_kpa:.15g} − {q.vapor_kpa:.15g} = {pressure:.8g} kPa",
        f"n = pV / (RT) = {pressure:.8g} × ({q.gas_ml:.15g} / 1000) / ({R:.10g} × {q.temperature_k:.15g}) = **{n:.6g} mol**",
    ]
    if q.mass_g is not None:
        lines.append(f"M = m / n = {q.mass_g:.15g} g / {n:.8g} mol = **{q.mass_g/n:.6g} g/mol**")
    return lines


def _heat(q: Calorimetry) -> list[str]:
    dt = q.final_c - q.initial_c
    heat = -(q.solution_g * q.specific_heat_j_g_k + q.calorimeter_j_k) * dt
    lines = [
        "# Constant-pressure calorimetry",
        "Assumes no heat loss or other heat sources, constant heat capacities and only pressure–volume work.",
        f"ΔT = {q.final_c:.15g} − ({q.initial_c:.15g}) = {dt:.8g} K",
        f"Reaction heat = −(m c + Ccal) ΔT = −({q.solution_g:.15g} × {q.specific_heat_j_g_k:.15g} + {q.calorimeter_j_k:.15g}) × ({dt:.8g}) = **{heat or 0:.6g} J**",
    ]
    if q.reaction_mol is not None:
        lines.append(f"ΔH per mole of reaction = {heat or 0:.8g} / (1000 × {q.reaction_mol:.15g}) = **{heat / 1000 / q.reaction_mol or 0:.6g} kJ/mol**")
    return lines


def _colligative(q: ColligativeMass) -> list[str]:
    freezing = q.method == "cryoscopy"
    high, low = (q.solvent_c, q.solution_c) if freezing else (q.solution_c, q.solvent_c)
    dt = high - low
    if dt < 1e-12:
        raise ValueError("Expected a measurable freezing point depression or boiling point elevation.")
    b = dt / (q.vant_hoff * q.constant_k_kg_mol)
    molar_mass = q.solute_g * 1000 / (b * q.solvent_g)
    return [
        "# Freezing point depression" if freezing else "# Boiling point elevation",
        "Assumes a dilute solution, nonvolatile solute and the same pressure for both measurements. The solid phase must be pure solvent for cryoscopy.",
        f"ΔT = {high:.15g} − ({low:.15g}) = {dt:.8g} K",
        f"Molality b = ΔT / (i K) = {dt:.8g} / ({q.vant_hoff:.15g} × {q.constant_k_kg_mol:.15g}) = **{b:.6g} mol/kg**",
        f"M = solute mass / (b × solvent mass in kg) = {q.solute_g:.15g} / ({b:.8g} × {q.solvent_g:.15g} / 1000) = **{molar_mass:.6g} g/mol**",
    ]


def _osmometry(q: Osmometry) -> list[str]:
    c = q.osmotic_kpa / (q.vant_hoff * R * q.temperature_k)
    lines = [
        "# Osmometry",
        "Assumes a dilute solution separated from pure solvent by a membrane impermeable to the solute.",
        f"c = π / (i RT) = {q.osmotic_kpa:.15g} / ({q.vant_hoff:.15g} × {R:.10g} × {q.temperature_k:.15g}) = **{c:.6g} mol/L**",
    ]
    if q.mass_concentration_g_l is not None:
        lines.append(f"M = {q.mass_concentration_g_l:.15g} g/L / {c:.8g} mol/L = **{q.mass_concentration_g_l/c:.6g} g/mol**")
    return lines


def _density(q: Density | Pycnometry) -> list[str]:
    if isinstance(q, Density):
        return [
            "# Density",
            "Use net mass and the corresponding volume at the measurement temperature.",
            f"ρ = m / V = {q.mass_g:.15g} g / {q.volume_ml:.15g} mL = **{q.mass_g/q.volume_ml:.6g} g/mL**",
        ]
    ref = q.with_reference_g - q.empty_g
    sample = q.with_sample_g - q.empty_g
    if min(ref, sample) <= 0:
        raise ValueError("Both filled masses must exceed the empty pycnometer mass.")
    volume = ref / q.reference_g_ml
    return [
        "# Liquid pycnometry",
        "Use identical fill levels at one temperature without bubbles. Air buoyancy is neglected.",
        f"V = (filled reference − empty) / ρref = ({q.with_reference_g:.15g} − {q.empty_g:.15g}) / {q.reference_g_ml:.15g} = {volume:.8g} mL",
        f"ρ = (filled sample − empty) / V = ({q.with_sample_g:.15g} − {q.empty_g:.15g}) / {volume:.8g} = **{sample/volume:.6g} g/mL**",
    ]


def _viscosity(q: Viscosity) -> list[str]:
    eta = q.reference_mpa_s * q.sample_g_ml * q.sample_s / (q.reference_g_ml * q.reference_s)
    return [
        "# Capillary viscosity",
        "Use the same capillary at the same temperature with Newtonian liquids in laminar flow. Kinetic energy corrections are neglected.",
        f"η = ηref × ρ t / (ρref tref) = {q.reference_mpa_s:.15g} × {q.sample_g_ml:.15g} × {q.sample_s:.15g} / ({q.reference_g_ml:.15g} × {q.reference_s:.15g}) = **{eta:.6g} mPa·s**",
        f"ν = η / ρ = {eta:.8g} / {q.sample_g_ml:.15g} = **{eta/q.sample_g_ml:.6g} mm²/s**",
    ]


def evaluate(request: PhysicalRequest) -> str:
    """Return one worked physical chemistry calculation."""
    if isinstance(request, Partition):
        d = request.organic_mg_l / request.aqueous_mg_l
        lines = [
            "# Distribution ratio",
            "Use equilibrium totals at fixed temperature and pH. D equals a partition ratio only for a single unchanged chemical form.",
            f"D = c(organic) / c(aqueous) = {request.organic_mg_l:.15g} / {request.aqueous_mg_l:.15g} = **{d:.6g}**",
            f"**log10 D = {log10(d):.6g}**",
        ]
    elif isinstance(request, Extraction):
        lines = _extraction(request)
    elif isinstance(request, SolubilityProduct):
        lines = _solubility(request)
    elif isinstance(request, GasVolumetry):
        lines = _gas(request)
    elif isinstance(request, Calorimetry):
        lines = _heat(request)
    elif isinstance(request, ColligativeMass):
        lines = _colligative(request)
    elif isinstance(request, Osmometry):
        lines = _osmometry(request)
    elif isinstance(request, (Density, Pycnometry)):
        lines = _density(request)
    else:
        lines = _viscosity(request)
    return "\n\n".join(lines)
