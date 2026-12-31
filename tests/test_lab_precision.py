"""G23: F-Test (zwei unabhängige Varianzen) und Reinheit per Massenbilanz.

Sollwerte unabhängig: scipy.stats.f (1.18.1, im Analysekernel gerechnet und hier als Zahl eingetragen),
geschlossene Formel F(2, d2): f = d2/2 · (q^(−2/d2) − 1), Handrechnung für die Massenbilanz."""

import re

import pytest
from pydantic import ValidationError

from chempane.calculator.lab import evaluate

A = [10.1, 10.3, 9.9, 10.2, 10.0, 10.4]
B = [10.0, 10.6, 9.5, 10.8, 9.7, 10.4]


def lab(**kw):
    return evaluate(kw).text


def num(text, label):
    return float(re.search(label + r"[^=]*=\s*\**([-\d.e+]+)", text).group(1))


def test_f_test_rejects_unequal_precision():
    t = lab(method="f_test", values=A, other=B)
    assert num(t, r"F = larger / smaller s² = [\d.]+ / [\d.]+") == pytest.approx(7.61905, rel=1e-5)
    assert num(t, r"Critical F") == pytest.approx(7.14638, rel=1e-5)
    assert num(t, r"p = 2 · P\(F > [\d.]+\)") == pytest.approx(0.0437666, rel=1e-3)
    assert "df = 5, 5" in t and "**Reject H0**" in t


def test_f_test_unequal_sizes_not_rejected():
    t = lab(method="f_test", values=[5.02, 4.98, 5.05, 4.97, 5.01], other=[5.00, 5.04, 4.95, 5.03, 4.99, 5.06, 4.96])
    assert "df = 6, 4" in t and "**Do not reject H0**" in t
    assert num(t, r"Critical F") == pytest.approx(9.19731, rel=1e-5)
    assert num(t, r"p = 2 · P\(F > [\d.]+\)") == pytest.approx(0.655398, rel=1e-3)


def test_f_test_alpha_001_and_order_symmetry():
    t = lab(method="f_test", values=A, other=B, alpha=0.01)
    assert num(t, r"Critical F") == pytest.approx(14.9396, rel=1e-5) and "**Do not reject H0**" in t
    swapped = lab(method="f_test", values=B, other=A)
    assert re.search(r"\*\*7\.61905\*\*", swapped) and "larger variance in values" in swapped


@pytest.mark.parametrize("d1,d2,expected", [(2, 10, 5 * (0.025 ** -0.2 - 1)), (2, 2, 39.0), (5, 5, 7.14638), (1, 1, 647.789), (10, 10, 3.71679)])
def test_critical_values_against_closed_form_and_scipy(d1, d2, expected):
    from chempane.calculator.precision import _f_upper_quantile
    assert _f_upper_quantile(0.025, d1, d2) == pytest.approx(expected, rel=2e-5)


@pytest.mark.parametrize("values,other", [([1, 1, 1], [2, 2, 2]), ([1, 1, 1], [1, 2, 3])])
def test_f_test_zero_spread_rejected(values, other):
    with pytest.raises(ValueError):
        lab(method="f_test", values=values, other=other)


def test_f_test_needs_two_values_each():
    with pytest.raises(ValidationError):
        lab(method="f_test", values=[1.0], other=[1.0, 2.0])


def test_purity_as_is():
    t = lab(method="mass_balance_purity", water_pct=0.5, solvents_pct=0.3, residue_pct=0.1, organic_impurities_pct=[0.2, 0.15, 0.05])
    assert "**98.7 %**" in t
    assert num(t, r"dried, solvent-free basis: P × 100 / \(100 − [\d.]+\)") == pytest.approx(99.495968, rel=1e-6)


def test_purity_organic_fraction():
    t = lab(method="mass_balance_purity", water_pct=0.5, solvents_pct=0.3, residue_pct=0.1,
            organic_impurities_pct=[0.2, 0.15, 0.05], organic_basis="organic_fraction")
    assert "**98.7036 %**" in t


def test_purity_without_related_substances():
    assert "**99.1 %**" in lab(method="mass_balance_purity", water_pct=0.5, solvents_pct=0.3, residue_pct=0.1)


@pytest.mark.parametrize("kw", [
    dict(water_pct=60.0, solvents_pct=40.0),
    dict(water_pct=50.0, organic_impurities_pct=[30.0, 20.0]),
    dict(organic_impurities_pct=[60.0, 40.0], organic_basis="organic_fraction"),
])
def test_purity_rejects_totals_of_100_or_more(kw):
    with pytest.raises(ValueError):
        lab(method="mass_balance_purity", **kw)


@pytest.mark.parametrize("kw", [dict(water_pct=-0.1), dict(residue_pct=100.5), dict(organic_impurities_pct=[101.0])])
def test_purity_rejects_invalid_percentages(kw):
    with pytest.raises(ValidationError):
        lab(method="mass_balance_purity", **kw)


def test_purity_requires_measurements():
    with pytest.raises(ValueError):
        lab(method="mass_balance_purity")


def test_two_sided_p_uses_the_smaller_tail_for_unequal_sample_sizes():
    # Varianzen 1 und 1. F(2,1) bei 1 hat die obere Fläche 1/√3.
    result = lab(method="f_test", values=[0, 1, 2], other=[0, 2**0.5])
    assert "0.8453" in result


def test_lower_tail_can_be_smaller_even_with_ratio_above_one():
    result = lab(method="f_test", values=[0, 1, 2], other=[0, 1.4])
    expected = 2 * (1 - 1 / (1 + 2 / 0.98)**0.5)
    assert f"{expected:.4g}" in result
