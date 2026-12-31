"""Rechenproben mit vorgegebenen Sollwerten und Einheitengrenzen."""

import pytest
from pydantic import TypeAdapter

from chempane.calculator.instruments import InstrumentRequest, evaluate

REQUEST = TypeAdapter(InstrumentRequest)


def run(method, **params):
    return evaluate(REQUEST.validate_python({"method": method, **params})).text


NMR = dict(
    sample_mg=100,
    standard_mg=10,
    standard_purity_pct=99,
    analyte_integral=3,
    standard_integral=2,
    analyte_nuclei=1,
    standard_nuclei=3,
    analyte_molar_mass_g_mol=200,
    standard_molar_mass_g_mol=100,
)
UV = dict(epsilon_l_mol_cm=5000, path_cm=1)
MIX = dict(
    absorbance_1=0.51,
    absorbance_2=0.35,
    path_cm=1,
    blank_1=0.01,
    blank_2=0.05,
    epsilon_a1=3000,
    epsilon_a2=1000,
    epsilon_b1=1000,
    epsilon_b2=1000,
)
ISE = dict(standard_mv=100, standard_mol_l=0.01)
POLAR = dict(rotation_deg=-3, path_dm=2, pure_specific_rotation=-60)


def test_integrals_are_divided_by_nuclei_before_using_purity():
    text = run("qnmr", **NMR)
    assert "89.1 mg" in text and "89.1 %" in text
    assert "above 100" in run("qnmr", **dict(NMR, sample_mg=50)).lower()


def test_blank_is_subtracted_in_absorbance_and_ratioed_in_transmission():
    for reading in [
        dict(absorbance=1.2, blank_absorbance=0.2),
        dict(transmittance_pct=8, blank_transmittance_pct=80),
    ]:
        text = run(
            "beer_lambert", **UV, **reading, dilution_factor=5, molar_mass_g_mol=50
        )
        assert "0.0002 mol/L" in text and "0.001 mol/L" in text and "50 mg/L" in text
    assert "0 mol/L" in run("beer_lambert", **UV, transmittance_pct=100)


def test_two_wavelengths_blank_corrected_and_diluted():
    text = run("uv_mixture", **MIX, dilution_factor=10)
    assert "0.001 mol/L" in text and "0.002 mol/L" in text


def test_polarimetry_sign_and_scale():
    assert "0.025 g/mL" in run("polarimetry", **POLAR)
    text = run("polarimetry", **POLAR, concentration_g_ml=0.05)
    assert "-30" in text and "50 %" in text and "75 %" in text
    assert "25 %" in run(
        "polarimetry", **dict(POLAR, rotation_deg=3), concentration_g_ml=0.05
    )
    assert "0 %" in run(
        "polarimetry", **dict(POLAR, rotation_deg=0), concentration_g_ml=0.05
    )


def test_nernst_uses_kelvin_natural_log_and_electron_count():
    assert "0.17042" in run("nernst", standard_v=0.2, electrons=2, reaction_quotient=10)
    assert "-0.2 V" in run("nernst", standard_v=-0.2, electrons=1, reaction_quotient=1)


def test_ise_preserves_anion_sign_and_accepts_experimental_slope():
    assert "0.1 mol/L" in run("ion_selective", **ISE, sample_mv=42, slope_mv_decade=-58)
    assert "0.1 mol/L" in run("ion_selective", **ISE, sample_mv=40.84065, ion_charge=-1)
    assert "0.1 mol/L" in run(
        "ion_selective", **ISE, sample_mv=129.579675, ion_charge=2
    )


def test_coulometry_charge_current_blank_efficiency():
    for inputs in [
        dict(charge_c=193.97066424),
        dict(current_ma=100, time_s=1939.7066424),
    ]:
        text = run(
            "coulometry",
            **inputs,
            blank_c=1,
            electrons=2,
            efficiency_pct=80,
            molar_mass_g_mol=100,
            volume_ml=10,
        )
        assert "0.0008 mol" in text and "80 mg" in text and "0.08 mol/L" in text


def test_specific_and_molar_conductivity():
    for inputs in [dict(resistance_ohm=500), dict(conductance_ms=2)]:
        text = run(
            "conductivity",
            **inputs,
            cell_constant_cm_inv=0.5,
            concentration_mol_l=0.01,
            blank_ms_cm=0.1,
        )
        assert "0.9 mS/cm" in text and "90 S" in text


@pytest.mark.parametrize(
    "method,params",
    [
        ("qnmr", dict(NMR, standard_purity_pct=101)),
        ("qnmr", dict(NMR, standard_integral=0)),
        ("qnmr", dict(NMR, analyte_nuclei=True)),
        ("qnmr", dict(NMR, sample_mass=1)),
        ("beer_lambert", UV),
        ("beer_lambert", dict(UV, absorbance=0.1, blank_absorbance=0.2)),
        ("beer_lambert", dict(UV, absorbance=0.1, transmittance_pct=1)),
        ("beer_lambert", dict(UV, transmittance_pct=0)),
        ("beer_lambert", dict(UV, absorbance=0.1, blank_transmittance_pct=98)),
        ("beer_lambert", dict(UV, absorbance=float("inf"))),
        ("uv_mixture", dict(MIX, epsilon_a1=1000)),
        ("uv_mixture", dict(MIX, absorbance_2=1)),
        ("uv_mixture", dict(MIX, epsilon_a1=1000.000000001)),
        ("polarimetry", dict(POLAR, rotation_deg=3)),
        ("polarimetry", dict(POLAR, path_dm=0)),
        ("polarimetry", dict(POLAR, concentration_g_ml=0.01)),
        ("nernst", dict(standard_v=0.1, electrons=1, reaction_quotient=0)),
        (
            "nernst",
            dict(standard_v=0.1, electrons=1, reaction_quotient=2, temperature_k=0),
        ),
        ("ion_selective", dict(ISE, sample_mv=2, ion_charge=0)),
        ("ion_selective", dict(ISE, sample_mv=1, slope_mv_decade=0)),
        ("ion_selective", dict(ISE, sample_mv=1, ion_charge=1, slope_mv_decade=59)),
        ("ion_selective", dict(ISE, sample_mv=999, slope_mv_decade=0.1)),
        ("ion_selective", dict(ISE, sample_mv=-999, slope_mv_decade=0.1)),
        ("coulometry", dict(charge_c=1, current_ma=1, time_s=1, electrons=1)),
        ("coulometry", dict(current_ma=1, electrons=1)),
        ("coulometry", dict(charge_c=1, blank_c=2, electrons=1)),
        ("conductivity", dict(cell_constant_cm_inv=1, resistance_ohm=0)),
        (
            "conductivity",
            dict(cell_constant_cm_inv=1, resistance_ohm=1, conductance_ms=1),
        ),
        ("conductivity", dict(cell_constant_cm_inv=1, conductance_ms=1, blank_ms_cm=2)),
    ],
)
def test_bad_input(method, params):
    with pytest.raises(ValueError):
        run(method, **params)


# Befund aus dem Live-Vergleich vom 18.12.2026: dieselbe Eingabe druckte lokal
# "residual norm = 1.49468e-16" und auf dem Server "2.18988e-16" - Rechenrauschen als Messwert.
EXAKT = dict(
    epsilon_l_mol_cm=[[100, 0, 0], [0, 100, 0], [0, 0, 100], [50, 50, 50]],
    absorbances=[0.1, 0.2, 0.3, 0.3],
    path_cm=1,
)


def test_multicomponent_prints_no_rounding_noise_as_residual():
    text = run("uv_multicomponent", **EXAKT)
    assert "residual norm = 0 (below numerical precision)" in text
    assert "e-1" not in text
    assert "**0.001, 0.002, 0.003 mol/L**" in text


def test_multicomponent_keeps_a_real_residual():
    werte = dict(EXAKT, absorbances=[0.1, 0.2, 0.3, 0.33])
    text = run("uv_multicomponent", **werte)
    assert "below numerical precision" not in text
    # Vier Gleichungen, drei Unbekannte, Abweichung 0,03 in der Summenzeile:
    # Restnorm = 0,03 / sqrt(1 + 3 × 0,25) = 0,0226779.
    assert "residual norm = 0.0226779" in text


def test_multicomponent_absent_component_is_zero_not_noise():
    werte = dict(EXAKT, absorbances=[0.1, 0.2, 0.0, 0.15])
    text = run("uv_multicomponent", **werte)
    assert "**0.001, 0.002, 0 mol/L**" in text
