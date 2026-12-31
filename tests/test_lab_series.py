"""Messreihen mit unabhängig konstruierten Endpunkten und Geschwindigkeitskonstanten."""

import math

import pytest
from pydantic import TypeAdapter

from chempane.calculator.series import SeriesRequest, evaluate

REQUEST = TypeAdapter(SeriesRequest)


def run(method, **kw):
    return evaluate(REQUEST.validate_python({"method": method, **kw})).text


@pytest.mark.parametrize("sign", [-1, 1])
def test_derivative_uses_interval_width_and_midpoint(sign):
    result = run(
        "titration_derivative",
        volumes_ml=[0, 3, 3.2, 5],
        signals=[0, sign * 6, sign * 8, sign * 9],
    )
    assert "3.1 mL" in result and f"{10 * sign} per mL" in result
    assert "3 to 3.2 mL" in result


@pytest.mark.parametrize(
    "signals",
    [
        [0, 0, 0, 0, 0],
        [1, 9, 10, 11, 12],
        [0, 9, 0, 1, 0],
        [0, 1, 8, 15, 16],
        [1, 2, 3, 4, 5],
    ],
)
def test_derivative_rejects_flat_boundary_tied_or_reversing(signals):
    with pytest.raises(ValueError):
        run("titration_derivative", volumes_ml=list(range(5)), signals=signals)


def test_select_second_endpoint():
    kwargs = dict(volumes_ml=list(range(7)), signals=[0, 1, 11, 12, 13, 23, 24])
    with pytest.raises(ValueError):
        run("titration_derivative", **kwargs)
    assert "4.5 mL" in run("titration_derivative", **kwargs, window_ml=[3, 6])


def test_intersection_after_volume_correction():
    v = [0, 1, 2, 3, 4, 5, 6]
    raw = [y * 10 / (10 + x) for x, y in zip(v, [7, 6, 5, 99, 5, 6, 7])]
    result = run(
        "titration_intersection",
        volumes_ml=v,
        signals=raw,
        first_ml=[0, 2],
        second_ml=[4, 6],
        initial_ml=10,
    )
    assert "3 mL" in result and "R²" in result


@pytest.mark.parametrize(
    "y,a,b",
    [
        ([1, 2, 3, 4, 5, 6], [0, 2], [3, 5]),
        ([1, 2, 3, 10, 12, 14], [0, 2], [3, 5]),
        ([1, 2, 3, 4, 3, 2], [0, 3], [3, 5]),
        ([1, 2, 3, 4, 3, 2], [0, 1], [3, 5]),
    ],
)
def test_intersection_disallows_unsupported_breaks(y, a, b):
    with pytest.raises(ValueError):
        run(
            "titration_intersection",
            volumes_ml=list(range(6)),
            signals=y,
            first_ml=a,
            second_ml=b,
        )


@pytest.mark.parametrize("branch", ["strong_acid", "strong_base", "weak_acid"])
def test_gran_before_equivalence(branch):
    v = [1, 2, 4, 6, 8]
    ph = [-math.log10(0.1 * (10 - x) / (20 + x)) for x in v]
    if branch == "strong_base":
        ph = [14 - p for p in ph]
    if branch == "weak_acid":
        ph = [5 + math.log10(x / (10 - x)) for x in v]
    result = run(
        "gran_titration",
        branch=branch,
        volumes_ml=v,
        ph=ph,
        window_ml=[1, 8],
        initial_ml=20,
    )
    assert "10 mL" in result and "R²" in result


def test_gran_rejects_wrong_side():
    with pytest.raises(ValueError):
        run(
            "gran_titration",
            branch="strong_acid",
            volumes_ml=[1, 2, 3],
            ph=[6, 5, 4],
            window_ml=[1, 3],
            initial_ml=25,
        )


@pytest.mark.parametrize(
    "order,concentrations,k,half",
    [
        (0, [1, 0.8, 0.6], "0.02 mol/L/s", "25 s"),
        (1, [1, 0.5, 0.25], "0.0693147 s⁻¹", "10 s"),
        (2, [1, 0.5, 1 / 3], "0.1 L/mol/s", "10 s"),
    ],
)
def test_reactant_decay(order, concentrations, k, half):
    text = run(
        "kinetics", order=order, time_s=[0, 10, 20], concentration_mol_l=concentrations
    )
    assert k in text and half in text and "R² = 1" in text


@pytest.mark.parametrize(
    "bad",
    [
        {"time_s": [0, 1, 1]},
        {"order": 3},
        {"order": True},
        {"time_s": [0, 1]},
        {"concentration_mol_l": [1, 2, 3]},
        {"concentration_mol_l": [1, 0.5, 0]},
        {"concentration_mol_l": [1, 0.5, math.nan]},
        {"time_s": ["0", 1, 2]},
        {"unit": "hours"},
        {"time_s": list(range(201)), "concentration_mol_l": [1] * 201},
    ],
)
def test_kinetic_validation(bad):
    args = dict(order=1, time_s=[0, 1, 2], concentration_mol_l=[1, 0.5, 0.25])
    with pytest.raises(ValueError):
        run("kinetics", **(args | bad))


@pytest.mark.parametrize("temps", [[300, 330, 350], [350, 300]])
def test_arrhenius(temps):
    rates = [1e8 * math.exp(-60000 / (8.31446261815324 * t)) for t in temps]
    text = run("arrhenius", temperature_k=temps, rate_constants=rates)
    assert "60 kJ/mol" in text and "1e+08" in text
    assert ("R²" in text) == (len(temps) > 2)


@pytest.mark.parametrize(
    "temps,rates",
    [([0, 100], [1, 2]), ([100, 100], [1, 2]), ([300, 310], [0, 1]), ([300, 310], [1])],
)
def test_arrhenius_rejects_invalid(temps, rates):
    with pytest.raises(ValueError):
        run("arrhenius", temperature_k=temps, rate_constants=rates)
