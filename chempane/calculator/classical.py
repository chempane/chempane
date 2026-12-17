"""Classical wet chemistry with explicit stoichiometric ratios and units."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from chempane.calculator.schema import without_titles

# mg, mL, mmol. Zahlenbereiche verhindern Überläufe bis zur letzten Umrechnung.
Positive = Annotated[float, Field(ge=1e-12, le=1e12)]
Reading = Annotated[float, Field(ge=0, le=1e12)]
Factor = Annotated[float, Field(ge=1, le=1e12)]


class _Input(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False, json_schema_extra=without_titles)


class _Portion(_Input):
    analyte_g_mol: Positive | None = None
    sample_mg: Positive | None = None
    sample_ml: Positive | None = None
    aliquot_factor: Factor = 1


class DirectTitration(_Portion):
    """Use actual titrant concentration and mol analyte per mol titrant."""

    method: Literal["direct_titration"]
    titrant_mol_l: Positive
    titrant_ml: Positive
    blank_ml: Reading = 0
    analyte_per_titrant: Positive


class BackTitration(_Portion):
    """Initial reagent less excess assayed with a second titrant. Use net volumes."""

    method: Literal["back_titration"]
    reagent_mol_l: Positive
    reagent_ml: Positive
    back_mol_l: Positive
    back_ml: Reading
    reagent_per_back: Positive
    analyte_per_reagent: Positive


class Standardization(_Input):
    """One weighed primary standard. Titer is actual divided by nominal molarity."""

    method: Literal["standardization"]
    standard_mg: Positive
    purity_percent: float = Field(ge=1e-12, le=100)
    standard_g_mol: Positive
    titrant_per_standard: Positive
    titrant_ml: Positive
    blank_ml: Reading = 0
    nominal_mol_l: Positive


class Gravimetry(_Portion):
    """Final mass includes the vessel or electrode. Ratio in mol per mol."""

    method: Literal["gravimetry"]
    tare_mg: Reading
    final_mg: Positive
    blank_mg: Reading = 0
    product_g_mol: Positive
    analyte_per_product: Positive
    analyte_g_mol: Positive


class ResidueMass(_Input):
    """Weighings before and after treatment both include the same tare."""

    method: Literal["drying_loss", "ash"]
    tare_mg: Reading
    initial_mg: Positive
    final_mg: Reading


class Kjeldahl(_Input):
    """Direct acid titration of trapped ammonia. Concentration in equivalents/L."""

    method: Literal["kjeldahl"]
    sample_mg: Positive
    acid_eq_l: Positive
    titrant_ml: Positive
    blank_ml: Reading
    aliquot_factor: Factor = 1
    protein_factor: Positive | None = None


class Alkalinity(_Input):
    """Cumulative net acid volumes to the first and total endpoints."""

    method: Literal["alkalinity"]
    sample_ml: Positive
    acid_eq_l: Positive
    first_ml: Reading
    total_ml: Reading


class WaterHardness(_Input):
    """Net EDTA readings for total and optionally calcium on equal portions."""

    method: Literal["water_hardness"]
    sample_ml: Positive
    edta_mol_l: Positive
    total_ml: Reading
    calcium_ml: Reading | None = None


ClassicalRequest = (
    DirectTitration | BackTitration | Standardization | Gravimetry
    | ResidueMass | Kjeldahl | Alkalinity | WaterHardness
)


def _net(value: float, blank: float) -> float:
    if value <= blank:
        raise ValueError("The reading must exceed the blank for a positive determination.")
    return value - blank


def _percent(mass: float, sample: float, label: str) -> str:
    fraction = mass / sample
    line = f"{label} = {mass:.8g} mg / {sample:.8g} mg × 100 = **{100*fraction:.8g} %**"
    if fraction > 1 + 1e-12:
        line += ". Above 100% by mass. Check the sample basis, ratio and units."
    return line


def _portion(q: _Portion, amount: float) -> list[str]:
    """Aliquotfaktor nur einmal anwenden. Bezugsgröße ist die gesamte Originalprobe."""
    lines = []
    total = amount * q.aliquot_factor
    lines.append(f"Original amount = {amount:.8g} mmol × {q.aliquot_factor:.15g} = **{total:.8g} mmol**")
    if q.sample_ml is not None:
        lines.append(f"c = {total:.8g} mmol / {q.sample_ml:.15g} mL = **{total/q.sample_ml:.8g} mol/L**")
    if q.analyte_g_mol is not None:
        mass = total * q.analyte_g_mol
        lines.append(f"Mass = {total:.8g} mmol × {q.analyte_g_mol:.15g} mg/mmol = **{mass:.8g} mg**")
        if q.sample_mg is not None:
            lines.append(_percent(mass, q.sample_mg, "Mass fraction"))
        if q.sample_ml is not None:
            lines.append(
                f"Mass concentration = {mass:.8g} mg × 1000 / {q.sample_ml:.15g} mL = "
                f"**{mass*1000/q.sample_ml:.8g} mg/L**"
            )
    elif q.sample_mg is not None:
        raise ValueError("Supply analyte_g_mol for the mass fraction.")
    return lines


def _amount(q: DirectTitration | BackTitration | Gravimetry) -> list[str]:
    if isinstance(q, DirectTitration):
        net = _net(q.titrant_ml, q.blank_ml)
        amount = net * q.titrant_mol_l * q.analyte_per_titrant
        lines = [
            "# Direct titration",
            "Use the mole ratio at the selected endpoint.",
            f"V = ({q.titrant_ml:.15g} − {q.blank_ml:.15g}) mL = {net:.8g} mL",
            f"n = c × V × ratio = {q.titrant_mol_l:.15g} mol/L × {net:.8g} mL × "
            f"{q.analyte_per_titrant:.15g} = {amount:.8g} mmol",
        ]
    elif isinstance(q, BackTitration):
        added = q.reagent_mol_l * q.reagent_ml
        excess = q.back_mol_l * q.back_ml * q.reagent_per_back
        if excess >= added:
            raise ValueError("Excess must be less than the reagent added. Check net volumes and ratios.")
        amount = (added - excess) * q.analyte_per_reagent
        lines = [
            "# Back titration",
            f"Added reagent = {q.reagent_mol_l:.15g} mol/L × {q.reagent_ml:.15g} mL = {added:.8g} mmol",
            f"Excess reagent = {q.back_mol_l:.15g} mol/L × {q.back_ml:.15g} mL × {q.reagent_per_back:.15g}"
            f" = {excess:.8g} mmol",
            f"Analyte = (added − excess) × ratio = ({added:.8g} − {excess:.8g}) mmol × "
            f"{q.analyte_per_reagent:.15g} = {amount:.8g} mmol",
        ]
    else:
        mass = _net(q.final_mg - q.tare_mg, q.blank_mg)
        amount = mass / q.product_g_mol * q.analyte_per_product
        lines = [
            "# Gravimetry",
            "Assumes quantitative isolation of a pure product of known composition.",
            f"Product = ({q.final_mg:.15g} − {q.tare_mg:.15g} − {q.blank_mg:.15g}) mg = {mass:.8g} mg",
            f"Analyte = product mass / molar mass × ratio = {mass:.8g} mg / "
            f"{q.product_g_mol:.15g} mg/mmol × {q.analyte_per_product:.15g} = {amount:.8g} mmol",
        ]
    return lines + _portion(q, amount)


def _standard(q: Standardization) -> list[str]:
    net = _net(q.titrant_ml, q.blank_ml)
    amount = q.standard_mg * (q.purity_percent / 100) / q.standard_g_mol
    actual = amount * q.titrant_per_standard / net
    return [
        "# Titrant standardization",
        f"Standard = {q.standard_mg:.15g} mg × ({q.purity_percent:.15g}/100) / "
        f"{q.standard_g_mol:.15g} mg/mmol = {amount:.8g} mmol",
        f"Actual c = {amount:.8g} mmol × {q.titrant_per_standard:.15g} / "
        f"({q.titrant_ml:.15g} − {q.blank_ml:.15g}) mL = **{actual:.8g} mol/L**",
        f"Titer = actual / nominal = {actual:.8g} / {q.nominal_mol_l:.15g} = **{actual/q.nominal_mol_l:.8g}**",
    ]


def _residue(q: ResidueMass) -> list[str]:
    if not q.tare_mg <= q.final_mg <= q.initial_mg or q.initial_mg <= q.tare_mg:
        raise ValueError("Require tare ≤ final ≤ initial and a positive initial sample mass.")
    sample = q.initial_mg - q.tare_mg
    residue = q.final_mg - q.tare_mg
    ash = q.method == "ash"
    return [
        "# Ash" if ash else "# Loss on drying",
        f"Sample = ({q.initial_mg:.15g} − {q.tare_mg:.15g}) mg = {sample:.8g} mg",
        f"Residue = ({q.final_mg:.15g} − {q.tare_mg:.15g}) mg = {residue:.8g} mg",
        _percent(residue, sample, "Ash") if ash else _percent(sample - residue, sample, "Drying loss"),
        "Basis: initial sample mass." if ash else "Loss includes all volatiles removed under the test conditions.",
    ]


def _kjeldahl(q: Kjeldahl) -> list[str]:
    net = _net(q.titrant_ml, q.blank_ml)
    mass = q.acid_eq_l * net * 14.007 * q.aliquot_factor
    lines = [
        "# Kjeldahl nitrogen",
        "Direct acid titration of trapped ammonia. One acid equivalent per mole of ammonia.",
        f"N mass = {q.acid_eq_l:.15g} eq/L × ({q.titrant_ml:.15g} − {q.blank_ml:.15g}) mL "
        f"× 14.007 mg/meq × {q.aliquot_factor:.15g} = {mass:.8g} mg",
        _percent(mass, q.sample_mg, "Nitrogen"),
    ]
    if q.protein_factor is not None:
        lines.extend([
            f"Estimated crude protein = N mass × {q.protein_factor:.15g}. Includes nonprotein nitrogen.",
            _percent(mass*q.protein_factor, q.sample_mg, "Crude protein"),
        ])
    return lines


def _alkalinity(q: Alkalinity) -> list[str]:
    if q.first_ml > q.total_ml:
        raise ValueError("The first volume cannot exceed the cumulative total volume.")
    scale = 1000 * q.acid_eq_l / q.sample_ml
    p, t = q.first_ml * scale, q.total_ml * scale
    return [
        "# Two-endpoint alkalinity",
        f"Endpoint factor = 1000 × {q.acid_eq_l:.15g} eq/L / {q.sample_ml:.15g} mL = {scale:.8g} meq/L per mL",
        f"P = {q.first_ml:.15g} × {scale:.8g} = {p:.8g} meq/L, T = {q.total_ml:.15g} × {scale:.8g} = {t:.8g} meq/L",
        f"Total alkalinity = T × 50 mg/meq = **{t*50:.8g} mg/L as CaCO₃**",
        "Classical endpoint approximation assuming only carbonate, bicarbonate and hydroxide contribute.",
        f"min(P, T − P) gives CO₃²⁻ = {min(p, t-p):.8g} mmol/L",
        f"max(T − 2P, 0) gives HCO₃⁻ = {max(t-2*p, 0):.8g} mmol/L",
        f"max(2P − T, 0) gives OH⁻ = {max(2*p-t, 0):.8g} mmol/L",
    ]


def _hardness(q: WaterHardness) -> list[str]:
    total = q.total_ml * q.edta_mol_l * 1000 / q.sample_ml
    lines = [
        "# EDTA water hardness",
        "Assumes 1:1 complexation with Ca²⁺ and Mg²⁺ only.",
        f"Total = {q.total_ml:.15g} mL × {q.edta_mol_l:.15g} mol/L × 1000 / {q.sample_ml:.15g} mL = {total:.8g} mmol/L",
        f"Hardness = {total:.8g} mmol/L × 100.09 mg/mmol = **{total*100.09:.8g} mg/L as CaCO₃**",
    ]
    if q.calcium_ml is not None:
        if q.calcium_ml > q.total_ml:
            raise ValueError("Calcium-only volume cannot exceed total EDTA volume for equal portions.")
        ca = q.calcium_ml * q.edta_mol_l * 1000 / q.sample_ml
        lines.append(f"Calcium-only endpoint {q.calcium_ml:.15g} mL gives Ca²⁺ = {ca:.8g} mmol/L")
        lines.append(f"Total minus calcium gives Mg²⁺ = {total-ca:.8g} mmol/L")
    return lines


def evaluate(request: ClassicalRequest) -> str:
    """Return one worked classical analysis."""
    if isinstance(request, (DirectTitration, BackTitration, Gravimetry)):
        lines = _amount(request)
    elif isinstance(request, Standardization):
        lines = _standard(request)
    elif isinstance(request, ResidueMass):
        lines = _residue(request)
    elif isinstance(request, Kjeldahl):
        lines = _kjeldahl(request)
    elif isinstance(request, Alkalinity):
        lines = _alkalinity(request)
    else:
        lines = _hardness(request)
    return "\n\n".join(lines)
