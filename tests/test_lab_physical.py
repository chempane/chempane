"""Kontrollfälle für Verteilung und physikalische Messungen."""

import json
import re
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from chempane.calculator.physical import PhysicalRequest, evaluate

REQUEST = TypeAdapter(PhysicalRequest)


def run(method, **params):
    return evaluate(REQUEST.validate_python(dict(method=method, **params))).text


def test_distribution_and_logarithm():
    assert "log10 D = -1" in run("partition", organic_mg_l=2, aqueous_mg_l=20)


def test_fresh_portions_and_mass_balance():
    common = dict(distribution_ratio=4, aqueous_ml=100, initial_mg=20)
    text = run("extraction", **common, portions_ml=[25, 25])
    assert "75 %" in text and "15 mg" in text and "5 mg" in text
    assert "66.6667 %" in run("extraction", **common, portions_ml=[50])
    assert "83.3333 %" in run("extraction", **common, portions_ml=[25, 50])


def test_small_recovery_survives_roundoff():
    assert "1e-16 %" in run("extraction", distribution_ratio=1e-12, aqueous_ml=1e4, portions_ml=[.01])


def test_solubility_product_in_both_directions():
    # 1:2, K = 4s³
    params = dict(cations=1, anions=2)
    assert "4e-09" in run("solubility_product", **params, solubility_mol_l=.001)
    assert "0.001 mol/L" in run("solubility_product", **params, ksp=4e-9)
    assert "108" in run("solubility_product", cations=3, anions=2, solubility_mol_l=1)


def test_ideal_gas_at_known_pressure():
    result = run("gas_volumetry", total_kpa=102, vapor_kpa=2, gas_ml=2494.3387854,
                 temperature_k=300, mass_g=3.2)
    assert "0.1 mol" in result and "32 g/mol" in result


@pytest.mark.parametrize("final,expected", [(25, "-21 kJ/mol"), (15, "21 kJ/mol")])
def test_heat_sign_and_vessel(final, expected):
    result = run("calorimetry", solution_g=100, specific_heat_j_g_k=4, calorimeter_j_k=20,
                 initial_c=20, final_c=final, reaction_mol=.1)
    assert expected in result


@pytest.mark.parametrize("method,solution", [("cryoscopy", -0.372), ("ebullioscopy", .372)])
def test_colligative_molar_mass(method, solution):
    result = run(method, solvent_c=0, solution_c=solution, constant_k_kg_mol=1.86,
                 solvent_g=100, solute_g=1, vant_hoff=2)
    assert "0.1 mol/kg" in result and "100 g/mol" in result


def test_osmotic_pressure():
    result = run("osmometry", osmotic_kpa=49.886775708, temperature_k=300, vant_hoff=2,
                 mass_concentration_g_l=1)
    assert "0.01 mol/L" in result and "100 g/mol" in result


def test_densities_and_viscosity():
    assert "0.9 g/mL" in run("density", mass_g=9, volume_ml=10)
    assert "0.9 g/mL" in run("pycnometry", empty_g=15, with_reference_g=25,
                             with_sample_g=24, reference_g_ml=1)
    result = run("viscosity", sample_s=60, reference_s=30, sample_g_ml=.9,
                 reference_g_ml=1, reference_mpa_s=1.5)
    assert "2.7 mPa" in result and "3 mm" in result


@pytest.mark.parametrize("method,params", [
    ("partition", dict(organic_mg_l=0, aqueous_mg_l=10)),
    ("extraction", dict(distribution_ratio=1, aqueous_ml=1, portions_ml=[1] * 21)),
    ("extraction", dict(distribution_ratio=1, aqueous_ml=1, portions_ml=[])),
    ("extraction", dict(distribution_ratio=1, aqueous_ml=1, portions_ml=[1, 0])),
    ("solubility_product", dict(cations=1, anions=2)),
    ("solubility_product", dict(cations=1, anions=2, ksp=1, solubility_mol_l=1)),
    ("solubility_product", dict(cations=1, anions=-1, ksp=1)),
    ("gas_volumetry", dict(total_kpa=5, vapor_kpa=5, gas_ml=1, temperature_k=300)),
    ("cryoscopy", dict(solvent_c=0, solution_c=1, constant_k_kg_mol=1, solvent_g=10, solute_g=1)),
    ("ebullioscopy", dict(solvent_c=0, solution_c=0, constant_k_kg_mol=1, solvent_g=10, solute_g=1)),
    ("osmometry", dict(osmotic_kpa=1, temperature_k=0)),
    ("pycnometry", dict(empty_g=15, with_sample_g=24, with_reference_g=15, reference_g_ml=1)),
    ("pycnometry", dict(empty_g=15, with_sample_g=14, with_reference_g=25, reference_g_ml=1)),
    ("viscosity", dict(sample_s=0, reference_s=30, sample_g_ml=.9, reference_g_ml=1, reference_mpa_s=1.5)),
    ("density", dict(mass_g=float("inf"), volume_ml=1)),
    ("density", dict(mass_g=True, volume_ml=1)),
    ("density", dict(mass_g="1", volume_ml=1)),
    ("density", dict(mass_g=1, volume_ml=1, unknown=0)),
])
def test_invalid(method, params):
    with pytest.raises(ValueError):
        run(method, **params)


def test_public_examples():
    doc = (Path(__file__).parents[1] / "docs/lab-physical.md").read_text()
    examples = [json.loads(body) for body in re.findall(r"```json\n(.*?)\n```", doc, re.S)]
    assert len({x["method"] for x in examples}) == 11
    for example in examples:
        assert run(**example).startswith("# ")
