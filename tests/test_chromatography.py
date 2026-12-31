"""Rechenproben für HPLC und GC mit Flächen, Zeiten und Rohsignal."""

import json
import re
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from chempane.calculator.chromatography import ChromatographyRequest, evaluate

REQUEST = TypeAdapter(ChromatographyRequest)


def run(method, **params):
    return evaluate(REQUEST.validate_python({"method": method, **params})).text


def test_two_peaks_with_rising_baseline_and_irregular_time_steps():
    # Gerade y=2t+1. Dreiecke mit Höhe 4 bzw. 3 und Basis 3 bzw. 2.
    text = run("peak_integration", times_min=[0, 1, 3, 4, 5], signals=[1, 7, 7, 12, 11],
               windows_min=[[0, 3], [3, 5]])
    assert "6 signal·min" in text and "3 signal·min" in text
    assert "1 min" in text and "4 min" in text


def test_window_boundaries_interpolated_and_negative_signal_retained():
    text = run("peak_integration", times_min=[0, 1, 2], signals=[0, -4, 0],
               windows_min=[[0.5, 1.5]])
    assert "-1 signal·min" in text and "negative" in text.lower()


def test_area_normalization():
    text = run("area_percent", areas=[30, 70], response_factors=[1, 2])
    assert text.startswith("# Area normalization")
    assert "46.1538 %" in text and "53.8462 %" in text
    assert "30 %" in run("area_percent", areas=[30, 70])
    assert "0 %" in run("area_percent", areas=[0, 1])


BASE = dict(standard_area=400, standard_mg_l=8, sample_area=200, dilution_factor=5)
IS = dict(standard_is_area=100, sample_is_area=50, standard_is_mg_l=4, sample_is_mg_l=6)


def test_external_calibration():
    text = run("external_standard", **BASE)
    assert "4 mg/L" in text and "20 mg/L" in text


def test_internal_standard_changes_concentration_across_vials():
    # A/Ais = 4 in beiden Lösungen. c/cis = 8/4 = 2, also c = 2·6 = 12.
    text = run("internal_standard", **BASE, **IS)
    assert "12 mg/L" in text and "60 mg/L" in text


def test_system_metrics_with_dead_time():
    text = run("chromatography_metrics", retention_min=[3, 5], widths_min=[0.6, 1],
               width_at="base", dead_time_min=1, column_mm=200)
    for expected in ("k = 2", "k = 4", "Rs = 2.5", "α = 2", "N = 400", "H = 0.5 mm"):
        assert expected in text


def test_half_height_and_no_dead_time():
    text = run("chromatography_metrics", retention_min=[2, 3, 5], widths_min=[.5, .5, .5],
               width_at="half_height")
    assert "Rs = 1.18" in text and "Rs = 2.36" in text and "N = 88.64" in text
    assert "k =" not in text and "α =" not in text


def test_tailing_at_five_percent():
    assert "T = 1.5" in run("peak_tailing", width_5_min=.6, front_5_min=.2)


@pytest.mark.parametrize("method, params", [
    ("peak_integration", dict(times_min=[0, 1, 1], signals=[0, 2, 3], windows_min=[[0, 1]])),
    ("peak_integration", dict(times_min=[0, 1, 2], signals=[0, 2], windows_min=[[0, 2]])),
    ("peak_integration", dict(times_min=list(range(501)), signals=[0]*501, windows_min=[[0, 2]])),
    ("area_percent", dict(areas=[1, 2], response_factors=[1])),
    ("area_percent", dict(areas=[1, 2], response_factors=[1, 0])),
    ("area_percent", dict(areas=[0, 0])),
    ("area_percent", dict(areas=[1]*21)),
    ("area_percent", dict(areas=[True, 1])),
    ("area_percent", dict(areas=[float("nan"), 1])),
    ("area_percent", dict(areas=[float("inf"), 1])),
    ("area_percent", dict(areas=[1, 2], correction_factor=1)),
    ("external_standard", {**BASE, "standard_area": 0}),
    ("external_standard", {**BASE, "dilution_factor": 0.9}),
    ("internal_standard", {**BASE, **IS, "sample_is_area": 0}),
    ("internal_standard", {**BASE, **IS, "standard_is_mg_l": -1}),
    ("chromatography_metrics", dict(retention_min=[1, 3], widths_min=[.1], width_at="base")),
    ("chromatography_metrics", dict(retention_min=[1, 3], widths_min=[.1, .2], width_at="base", dead_time_min=1)),
    ("chromatography_metrics", dict(retention_min=[3, 1], widths_min=[.1, .2], width_at="base")),
    ("peak_tailing", dict(width_5_min=.6, front_5_min=.6)),
])
def test_bad_input(method, params):
    with pytest.raises(ValueError):
        run(method, **params)


@pytest.mark.parametrize("windows", [
    [[0, 3], [2, 4]], [[1, 1]], [[0, 1]], [[2, 1]], [[1, 4.1]], [[0]], [],
])
def test_invalid_or_undersampled_windows(windows):
    with pytest.raises(ValueError):
        run("peak_integration", times_min=[0, 1, 2, 3, 4], signals=[0, 1, 0, 1, 0], windows_min=windows)


def test_examples_cover_all_methods():
    doc = (Path(__file__).parents[1] / "docs" / "lab-chromatography.md").read_text()
    examples = [json.loads(body) for body in re.findall(r"```json\n(.*?)\n```", doc, re.S)]
    assert {e["method"] for e in examples} == {
        "peak_integration", "area_percent", "external_standard", "internal_standard",
        "chromatography_metrics", "peak_tailing",
        "hplc", "gc", "kovats_index", "linear_retention_index", "system_suitability",
    }
    for example in examples:
        assert run(**example).startswith("# ")
