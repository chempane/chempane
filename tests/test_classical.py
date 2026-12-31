"""Rechenproben mit bekannten Stoffmengen und Gegenproben."""

import json
import re
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from chempane.calculator.classical import ClassicalRequest, evaluate

REQUEST = TypeAdapter(ClassicalRequest)


def run(method, **fields):
    return evaluate(REQUEST.validate_python(dict(method=method, **fields))).text


DIRECT = dict(titrant_mol_l=.1, titrant_ml=10, analyte_per_titrant=1)
BACK = dict(reagent_mol_l=.1, reagent_ml=50, back_mol_l=.2, back_ml=10,
            reagent_per_back=1, analyte_per_reagent=.5, analyte_g_mol=100, sample_mg=200)
STANDARD = dict(standard_mg=210, purity_percent=95, standard_g_mol=99.75,
                titrant_per_standard=2, titrant_ml=40.5, blank_ml=.5, nominal_mol_l=.08)
GRAV = dict(tare_mg=10000, final_mg=10203, blank_mg=3, product_g_mol=200,
            analyte_per_product=2, analyte_g_mol=40, sample_mg=400)
KJ = dict(sample_mg=1000, acid_eq_l=.1, titrant_ml=10.5, blank_ml=.5)


def test_chloride_and_redox_with_blank_and_aliquot():
    report = run("direct_titration", **DIRECT, analyte_g_mol=35.45, sample_ml=50)
    assert "709 mg/L" in report and "0.02 mol/L" in report
    report = run("direct_titration", titrant_mol_l=.02, titrant_ml=10.1, blank_ml=.1,
                 analyte_per_titrant=5, analyte_g_mol=55.845, aliquot_factor=10, sample_mg=1000)
    assert "558.45 mg" in report and "55.845 %" in report
    assert "1 mmol" in run("direct_titration", **DIRECT)


def test_back_titration_moles_before_subtraction():
    assert "75 %" in run("back_titration", **BACK)
    # 5 mmol vorgelegt, 2 mmol Rücktitrant binden hier 4 mmol Reagenz.
    assert "25 %" in run("back_titration", **{**BACK, "reagent_per_back": 2})


def test_standardization_from_pure_mass_and_blank():
    result = run("standardization", **STANDARD)
    assert "0.1 mol/L" in result and "1.25" in result


def test_gravimetry_and_electrode_gain():
    assert "20 %" in run("gravimetry", **GRAV)
    report = run("gravimetry", tare_mg=23000, final_mg=23063.546,
                 product_g_mol=63.546, analyte_per_product=1, analyte_g_mol=63.546, sample_ml=100)
    assert "635.46 mg/L" in report


def test_mass_loss_and_ash():
    sample = dict(tare_mg=20000, initial_mg=22000, final_mg=21750)
    assert "12.5 %" in run("drying_loss", **sample)
    assert "87.5 %" in run("ash", **sample)
    assert "0 %" in run("ash", **{**sample, "final_mg": 20000})


def test_kjeldahl_no_implicit_protein_conversion():
    text = run("kjeldahl", **KJ)
    assert "1.4007 %" in text and "protein" not in text.lower()
    text = run("kjeldahl", **KJ, protein_factor=6.25, aliquot_factor=2)
    assert "17.50875 %" in text


@pytest.mark.parametrize("p,carbonate,bicarbonate,hydroxide", [
    (0, 0, 10, 0), (3, 3, 4, 0), (5, 5, 0, 0), (8, 2, 0, 6), (10, 0, 0, 10),
])
def test_alkalinity_cumulative_volumes(p, carbonate, bicarbonate, hydroxide):
    result = run("alkalinity", sample_ml=100, acid_eq_l=.1, first_ml=p, total_ml=10)
    assert "500 mg/L as CaCO" in result
    assert f"CO₃²⁻ = {carbonate} mmol/L" in result
    assert f"HCO₃⁻ = {bicarbonate} mmol/L" in result
    assert f"OH⁻ = {hydroxide} mmol/L" in result


def test_edta_total_and_calcium_only():
    result = run("water_hardness", sample_ml=100, edta_mol_l=.01, total_ml=20, calcium_ml=12)
    assert "2 mmol/L" in result and "200.18 mg/L as CaCO" in result
    assert "Mg²⁺ = 0.8 mmol/L" in result and "Ca²⁺ = 1.2 mmol/L" in result


@pytest.mark.parametrize("method, fields", [
    ("direct_titration", {**DIRECT, "blank_ml": 10.1}),
    ("direct_titration", {**DIRECT, "sample_mg": 10}),
    ("direct_titration", {**DIRECT, "sample_ml": 0}),
    ("direct_titration", {**DIRECT, "titrant_ml": float("inf")}),
    ("direct_titration", {**DIRECT, "titrant_ml": True}),
    ("direct_titration", {**DIRECT, "aliquot_factor": .5}),
    ("direct_titration", {**DIRECT, "blank": 2}),
    ("back_titration", {**BACK, "back_ml": 26}),
    ("standardization", {**STANDARD, "purity_percent": 101}),
    ("standardization", {**STANDARD, "blank_ml": 40.5}),
    ("gravimetry", {**GRAV, "final_mg": 9900}),
    ("drying_loss", dict(tare_mg=10, initial_mg=100, final_mg=110)),
    ("ash", dict(tare_mg=10, initial_mg=10, final_mg=10)),
    ("kjeldahl", {**KJ, "blank_ml": 11}),
    ("alkalinity", dict(sample_ml=100, acid_eq_l=.1, first_ml=20, total_ml=10)),
    ("water_hardness", dict(sample_ml=100, edta_mol_l=.01, total_ml=10, calcium_ml=11)),
])
def test_invalid(method, fields):
    with pytest.raises(ValueError):
        run(method, **fields)


def test_examples_match_schema():
    doc = (Path(__file__).parents[1] / "docs" / "lab-classical.md").read_text()
    examples = [json.loads(obj) for obj in re.findall(r"```json\n(.*?)\n```", doc, re.S)]
    methods = set()
    for example in examples:
        assert run(**example).startswith("#")
        methods.add(example["method"])
    assert methods == {"direct_titration", "back_titration", "standardization", "gravimetry",
                       "drying_loss", "ash", "kjeldahl", "alkalinity", "water_hardness"}


def test_working_retains_milligram_difference_for_large_tare():
    text = run("gravimetry", tare_mg=200000, final_mg=200000.25,
               product_g_mol=100, analyte_per_product=1, analyte_g_mol=100)
    assert "200000.25" in text and "0.25 mg" in text
