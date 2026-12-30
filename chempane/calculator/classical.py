"""Classical wet chemistry with explicit stoichiometric ratios and units."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from chempane.calculator.schema import without_titles
from chempane.calculator.working import Caution, Step, Working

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


def _percent(w: Working, mass: float, sample: float, label: str) -> None:
    fraction = mass / sample
    w.eq(Step(label, put=f"{mass:.8g} mg / {sample:.8g} mg × 100", value=100 * fraction, fmt="{:.8g} %"), bold=True,
         after=Caution(". Above 100% by mass. Check the sample basis, ratio and units.") if fraction > 1 + 1e-12 else "")


def _portion(w: Working, q: _Portion, amount: float) -> None:
    """Aliquotfaktor nur einmal anwenden. Bezugsgröße ist die gesamte Originalprobe."""
    total = amount * q.aliquot_factor
    w.eq(Step("Original amount", put=f"{amount:.8g} mmol × {q.aliquot_factor:.15g}", value=total, fmt="{:.8g} mmol"), bold=True)
    if q.sample_ml is not None:
        w.eq(Step("c", put=f"{total:.8g} mmol / {q.sample_ml:.15g} mL", value=total / q.sample_ml, fmt="{:.8g} mol/L"), bold=True)
    if q.analyte_g_mol is not None:
        mass = total * q.analyte_g_mol
        w.eq(Step("Mass", put=f"{total:.8g} mmol × {q.analyte_g_mol:.15g} mg/mmol", value=mass, fmt="{:.8g} mg"), bold=True)
        if q.sample_mg is not None:
            _percent(w, mass, q.sample_mg, "Mass fraction")
        if q.sample_ml is not None:
            w.eq(Step("Mass concentration", put=f"{mass:.8g} mg × 1000 / {q.sample_ml:.15g} mL",
                      value=mass * 1000 / q.sample_ml, fmt="{:.8g} mg/L"), bold=True)
    elif q.sample_mg is not None:
        raise ValueError("Supply analyte_g_mol for the mass fraction.")


def _amount(q: DirectTitration | BackTitration | Gravimetry) -> Working:
    if isinstance(q, DirectTitration):
        net = _net(q.titrant_ml, q.blank_ml)
        amount = net * q.titrant_mol_l * q.analyte_per_titrant
        w = Working("Direct titration", "\n\n")
        w.say("Use the mole ratio at the selected endpoint.")
        w.eq(Step("V", put=f"({q.titrant_ml:.15g} − {q.blank_ml:.15g}) mL", value=net, fmt="{:.8g} mL"))
        w.eq(Step("n", "c × V × ratio", f"{q.titrant_mol_l:.15g} mol/L × {net:.8g} mL × {q.analyte_per_titrant:.15g}",
                  amount, "{:.8g} mmol"))
    elif isinstance(q, BackTitration):
        added = q.reagent_mol_l * q.reagent_ml
        excess = q.back_mol_l * q.back_ml * q.reagent_per_back
        if excess >= added:
            raise ValueError("Excess must be less than the reagent added. Check net volumes and ratios.")
        amount = (added - excess) * q.analyte_per_reagent
        w = Working("Back titration", "\n\n")
        w.eq(Step("Added reagent", put=f"{q.reagent_mol_l:.15g} mol/L × {q.reagent_ml:.15g} mL", value=added, fmt="{:.8g} mmol"))
        w.eq(Step("Excess reagent", put=f"{q.back_mol_l:.15g} mol/L × {q.back_ml:.15g} mL × {q.reagent_per_back:.15g}",
                  value=excess, fmt="{:.8g} mmol"))
        w.eq(Step("Analyte", "(added − excess) × ratio", f"({added:.8g} − {excess:.8g}) mmol × {q.analyte_per_reagent:.15g}",
                  amount, "{:.8g} mmol"))
    else:
        mass = _net(q.final_mg - q.tare_mg, q.blank_mg)
        amount = mass / q.product_g_mol * q.analyte_per_product
        w = Working("Gravimetry", "\n\n")
        w.say("Assumes quantitative isolation of a pure product of known composition.")
        w.eq(Step("Product", put=f"({q.final_mg:.15g} − {q.tare_mg:.15g} − {q.blank_mg:.15g}) mg", value=mass, fmt="{:.8g} mg"))
        w.eq(Step("Analyte", "product mass / molar mass × ratio",
                  f"{mass:.8g} mg / {q.product_g_mol:.15g} mg/mmol × {q.analyte_per_product:.15g}", amount, "{:.8g} mmol"))
    _portion(w, q, amount)
    return w


def _standard(q: Standardization) -> Working:
    net = _net(q.titrant_ml, q.blank_ml)
    amount = q.standard_mg * (q.purity_percent / 100) / q.standard_g_mol
    actual = amount * q.titrant_per_standard / net
    w = Working("Titrant standardization", "\n\n")
    w.eq(Step("Standard", put=f"{q.standard_mg:.15g} mg × ({q.purity_percent:.15g}/100) / {q.standard_g_mol:.15g} mg/mmol",
              value=amount, fmt="{:.8g} mmol"))
    w.eq(Step("Actual c", put=f"{amount:.8g} mmol × {q.titrant_per_standard:.15g} / ({q.titrant_ml:.15g} − {q.blank_ml:.15g}) mL",
              value=actual, fmt="{:.8g} mol/L"), bold=True)
    w.eq(Step("Titer", "actual / nominal", f"{actual:.8g} / {q.nominal_mol_l:.15g}", actual / q.nominal_mol_l, "{:.8g}"), bold=True)
    return w


def _residue(q: ResidueMass) -> Working:
    if not q.tare_mg <= q.final_mg <= q.initial_mg or q.initial_mg <= q.tare_mg:
        raise ValueError("Require tare ≤ final ≤ initial and a positive initial sample mass.")
    sample = q.initial_mg - q.tare_mg
    residue = q.final_mg - q.tare_mg
    ash = q.method == "ash"
    w = Working("Ash" if ash else "Loss on drying", "\n\n")
    w.eq(Step("Sample", put=f"({q.initial_mg:.15g} − {q.tare_mg:.15g}) mg", value=sample, fmt="{:.8g} mg"))
    w.eq(Step("Residue", put=f"({q.final_mg:.15g} − {q.tare_mg:.15g}) mg", value=residue, fmt="{:.8g} mg"))
    if ash:
        _percent(w, residue, sample, "Ash")
        w.say("Basis: initial sample mass.")
    else:
        _percent(w, sample - residue, sample, "Drying loss")
        w.say("Loss includes all volatiles removed under the test conditions.")
    return w


def _kjeldahl(q: Kjeldahl) -> Working:
    net = _net(q.titrant_ml, q.blank_ml)
    mass = q.acid_eq_l * net * 14.007 * q.aliquot_factor
    w = Working("Kjeldahl nitrogen", "\n\n")
    w.say("Direct acid titration of trapped ammonia. One acid equivalent per mole of ammonia.")
    w.eq(Step("N mass", put=f"{q.acid_eq_l:.15g} eq/L × ({q.titrant_ml:.15g} − {q.blank_ml:.15g}) mL "
              f"× 14.007 mg/meq × {q.aliquot_factor:.15g}", value=mass, fmt="{:.8g} mg"))
    _percent(w, mass, q.sample_mg, "Nitrogen")
    if q.protein_factor is not None:
        w.say(f"Estimated crude protein = N mass × {q.protein_factor:.15g}. Includes nonprotein nitrogen.")
        _percent(w, mass * q.protein_factor, q.sample_mg, "Crude protein")
    return w


def _alkalinity(q: Alkalinity) -> Working:
    if q.first_ml > q.total_ml:
        raise ValueError("The first volume cannot exceed the cumulative total volume.")
    scale = 1000 * q.acid_eq_l / q.sample_ml
    p, t = q.first_ml * scale, q.total_ml * scale
    w = Working("Two-endpoint alkalinity", "\n\n")
    w.eq(Step("Endpoint factor", put=f"1000 × {q.acid_eq_l:.15g} eq/L / {q.sample_ml:.15g} mL", value=scale, fmt="{:.8g} meq/L per mL"))
    w.add("{p.symbol} = {p.put} = {p.shown}, {t.symbol} = {t.put} = {t.shown}",
          p=Step("P", put=f"{q.first_ml:.15g} × {scale:.8g}", value=p, fmt="{:.8g} meq/L"),
          t=Step("T", put=f"{q.total_ml:.15g} × {scale:.8g}", value=t, fmt="{:.8g} meq/L"))
    w.eq(Step("Total alkalinity", "T × 50 mg/meq", value=t * 50, fmt="{:.8g} mg/L as CaCO₃"), bold=True)
    w.say("Classical endpoint approximation assuming only carbonate, bicarbonate and hydroxide contribute.")
    for rule, ion, level in (("min(P, T − P)", "CO₃²⁻", min(p, t - p)), ("max(T − 2P, 0)", "HCO₃⁻", max(t - 2 * p, 0)),
                             ("max(2P − T, 0)", "OH⁻", max(2 * p - t, 0))):
        w.add("{s.formula} gives {s.symbol} = {s.shown}", s=Step(ion, rule, value=level, fmt="{:.8g} mmol/L"))
    return w


def _hardness(q: WaterHardness) -> Working:
    total = q.total_ml * q.edta_mol_l * 1000 / q.sample_ml
    w = Working("EDTA water hardness", "\n\n")
    w.say("Assumes 1:1 complexation with Ca²⁺ and Mg²⁺ only.")
    w.eq(Step("Total", put=f"{q.total_ml:.15g} mL × {q.edta_mol_l:.15g} mol/L × 1000 / {q.sample_ml:.15g} mL",
              value=total, fmt="{:.8g} mmol/L"))
    w.eq(Step("Hardness", put=f"{total:.8g} mmol/L × 100.09 mg/mmol", value=total * 100.09, fmt="{:.8g} mg/L as CaCO₃"), bold=True)
    if q.calcium_ml is not None:
        if q.calcium_ml > q.total_ml:
            raise ValueError("Calcium-only volume cannot exceed total EDTA volume for equal portions.")
        ca = q.calcium_ml * q.edta_mol_l * 1000 / q.sample_ml
        w.add("{s.put} gives {s.symbol} = {s.shown}",
              s=Step("Ca²⁺", put=f"Calcium-only endpoint {q.calcium_ml:.15g} mL", value=ca, fmt="{:.8g} mmol/L"))
        w.add("{s.formula} gives {s.symbol} = {s.shown}",
              s=Step("Mg²⁺", "Total minus calcium", value=total - ca, fmt="{:.8g} mmol/L"))
    return w


def evaluate(request: ClassicalRequest) -> Working:
    """Return one worked classical analysis."""
    if isinstance(request, (DirectTitration, BackTitration, Gravimetry)):
        return _amount(request)
    if isinstance(request, Standardization):
        return _standard(request)
    if isinstance(request, ResidueMass):
        return _residue(request)
    if isinstance(request, Kjeldahl):
        return _kjeldahl(request)
    if isinstance(request, Alkalinity):
        return _alkalinity(request)
    return _hardness(request)
