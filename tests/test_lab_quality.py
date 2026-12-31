"""Rechenproben zum Statistikteil von calculate_lab."""

import json
import re
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from chempane.calculator.quality import QualityRequest, evaluate

REQUEST = TypeAdapter(QualityRequest)


def run(method, **params):
    return evaluate(REQUEST.validate_python({"method": method, **params})).text


def test_precision_bias_and_interval():
    result = run("replicate_stats", values=[9, 10, 11], reference=8)
    for expected in ("mean = 10", "SD = 1", "RSD = 10%", "bias = 2", "25%", "[7.51586, 12.4841]"):
        assert expected in result


def test_zero_mean_and_zero_reference():
    result = run("replicate_stats", values=[-1, 0, 1], reference=0)
    assert "RSD undefined" in result and "relative bias undefined" in result


def test_constant_series_has_no_reportable_interval():
    assert "interval unavailable" in run("replicate_stats", values=[.1, .1, .1])


# R stats::t.test, conf.level = .95, zweiseitig, gepaart bzw. Welch.
@pytest.mark.parametrize("method, params, expected", [
    ("one_sample_t", dict(values=[9, 10, 11], reference=7), ("5.19615", "df = 2", "Reject H0")),
    ("paired_t", dict(values=[1, 3, 5], other=[0, 1, 2]), ("3.4641", "[-0.484138, 4.48414]", "Do not reject")),
    ("welch_t", dict(values=[1, 2, 3], other=[5, 7, 9]),
     ("-3.87298", "df = 2.94118", "[-9.1554, -0.8446]", "Reject H0")),
])
def test_t_tests(method, params, expected):
    result = run(method, **params)
    assert all(v in result for v in expected), result


def test_false_positive_not_forced_by_rounding_on_short_series():
    assert "12.7062" in run("one_sample_t", values=[0, 1], reference=1)


def test_grubbs_only_flags_one():
    values = [10, 11, 12, 9, 100]
    result = run("grubbs", values=values)
    assert "#5" in result and "1.71504" in result and "Flag for review" in result
    assert "removed" in result
    assert values == [10, 11, 12, 9, 100]
    assert "No flag" in run("grubbs", values=[1, 2, 3, 4, 5])


def test_control_limits_are_external():
    result = run("control_chart", values=[3.9, 4, 10, 16, 16.1], target=10, control_sd=2)
    assert "[4, 16]" in result
    assert "Outside limits: #1, #5" in result
    assert "Outside limits: none" in run("control_chart", values=[10], target=10, control_sd=2)


def test_budget_propagates_signed_sensitivities():
    result = run("uncertainty_budget", estimate=50, standard_uncertainties=[1, 2], sensitivities=[-3, 2],
                 coverage_factor=2)
    for expected in ("36%", "64%", "u_c = 5", "50 ± 10", "k = 2"):
        assert expected in result


@pytest.mark.parametrize("method, params", [
    ("paired_t", dict(values=[1, 2], other=[2, 3])),
    ("paired_t", dict(values=[1, 2], other=[2, 3, 4])),
    ("replicate_stats", dict(values=[1])), ("replicate_stats", dict(values=[1] * 101)),
    ("replicate_stats", dict(values=[1, float("inf")])), ("replicate_stats", dict(values=[1, True])),
    ("replicate_stats", dict(values=[1, 2], unknown=1)), ("one_sample_t", dict(values=[1, 1], reference=1)),
    ("welch_t", dict(values=[1, 1], other=[2, 2])), ("grubbs", dict(values=[1, 2])),
    ("grubbs", dict(values=[1, 1, 1])), ("control_chart", dict(values=[1], target=1, control_sd=0)),
    ("uncertainty_budget", dict(estimate=1, standard_uncertainties=[1, 2], sensitivities=[3], coverage_factor=2)),
    ("uncertainty_budget", dict(estimate=1, standard_uncertainties=[-1], sensitivities=[1], coverage_factor=2)),
    ("uncertainty_budget", dict(estimate=1, standard_uncertainties=[1], sensitivities=[0], coverage_factor=2)),
])
def test_reject_invalid_inputs(method, params):
    with pytest.raises(ValueError):
        run(method, **params)


def test_documented_examples():
    doc = (Path(__file__).parents[1] / "docs/lab-quality.md").read_text()
    examples = [json.loads(body) for body in re.findall(r"```json\n(.*?)\n```", doc, re.S)]
    assert len({q["method"] for q in examples}) == 7
    for q in examples:
        assert run(**q).startswith("# ")
