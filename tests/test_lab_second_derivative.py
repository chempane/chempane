"""E21: Endpunkt aus dem Nulldurchgang der zweiten Ableitung (Messreihe, synthetische Daten).

Sollwerte unabhängig: Fall A/B von Hand (gleiche Schritte 0,1 mL), Fall C Wendepunkt per Konstruktion
(E = 300·tanh((V − 12,34)/0,15)), ungleiche Schritte und fallende Kurve gegen denselben Wert."""

import math
import re

import pytest
from pydantic import TypeAdapter, ValidationError

from chempane.calculator.series import SeriesRequest, evaluate

REQUEST = TypeAdapter(SeriesRequest)
X6 = [23.8, 23.9, 24.0, 24.1, 24.2, 24.3]


def run(method, **kw):
    return evaluate(REQUEST.validate_python({"method": method, **kw})).text


def endpoint(text):
    return float(re.search(r"\*\*([-\d.]+) mL\*\*", text).group(1))


def curve(volumes, sign=1, ep=12.34):
    return [sign * 300 * math.tanh((v - ep) / 0.15) for v in volumes]


def test_symmetric_example_by_hand():
    # D = 100, 300, 900, 300, 100 mV/mL; S = 2000, 6000, −6000, −2000 → 24,0 + 0,1·6000/12000
    result = run("titration_second_derivative", volumes_ml=X6, signals=[200, 210, 240, 330, 360, 370])
    assert "**24.05 mL**" in result


def test_asymmetric_example_by_hand():
    # S(24,0) = 8000, S(24,1) = −9000 → 24,0 + 0,1·8000/17000 = 24,0470588…
    result = run("titration_second_derivative", volumes_ml=X6, signals=[200, 210, 240, 350, 370, 375])
    assert endpoint(result) == pytest.approx(24.0 + 0.1 * 8000 / 17000, abs=5e-5)
    assert "8000" in result and "-9000" in result


def test_smooth_curve_beats_first_derivative_midpoint():
    v = [round(11.5 + 0.1 * i, 10) for i in range(18)]
    second = endpoint(run("titration_second_derivative", volumes_ml=v, signals=curve(v)))
    first = float(re.search(r"\*\*([-\d.]+) mL\*\*", run("titration_derivative", volumes_ml=v, signals=curve(v))).group(1))
    assert abs(second - 12.34) < 0.01
    assert abs(second - 12.34) < abs(first - 12.34)


def test_uneven_volume_steps():
    v = [11.5, 11.8, 12.0, 12.1, 12.2, 12.25, 12.3, 12.35, 12.4, 12.45, 12.5, 12.6, 12.8, 13.1]
    assert endpoint(run("titration_second_derivative", volumes_ml=v, signals=curve(v))) == pytest.approx(12.34, abs=0.01)


def test_falling_curve_gives_same_endpoint():
    v = [round(11.5 + 0.1 * i, 10) for i in range(18)]
    up = endpoint(run("titration_second_derivative", volumes_ml=v, signals=curve(v)))
    down = endpoint(run("titration_second_derivative", volumes_ml=v, signals=curve(v, sign=-1)))
    assert up == pytest.approx(down, abs=1e-9)


def test_window_selects_second_endpoint():
    v = [round(0.5 * i, 10) for i in range(29)]
    s = [100 * math.tanh((x - 4.2) / 0.4) + 100 * math.tanh((x - 10.7) / 0.4) for x in v]
    with pytest.raises(ValueError):
        run("titration_second_derivative", volumes_ml=v, signals=s)
    assert endpoint(run("titration_second_derivative", volumes_ml=v, signals=s, window_ml=[8, 14])) == pytest.approx(10.7, abs=0.05)


@pytest.mark.parametrize(
    "signals",
    [
        [5, 5, 5, 5, 5, 5],          # kein Sprung
        [0, 9, 10, 11, 12, 13],      # steilster Schritt am Rand
        [0, 1, 4, 9, 16, 25],        # konvex, steilster Schritt am Rand
        [0, 1, 9, 2, 10, 11],        # Signal kehrt am Sprung um
        [0, 1, 9, 17, 18, 19],       # zwei gleich steile Schritte
    ],
)
def test_rejects_without_isolated_inflection(signals):
    with pytest.raises(ValueError):
        run("titration_second_derivative", volumes_ml=list(range(6)), signals=signals)


def test_needs_five_points_and_increasing_volumes():
    with pytest.raises(ValidationError):
        run("titration_second_derivative", volumes_ml=[0, 1, 2, 3], signals=[0, 1, 9, 10])
    with pytest.raises(ValueError):
        run("titration_second_derivative", volumes_ml=[0, 1, 1, 2, 3], signals=[0, 1, 5, 9, 10])


def test_zero_at_sample_with_two_confirmed_shoulders():
    result = run("titration_second_derivative", volumes_ml=list(range(9)),
                 signals=[2, 2.1, 2.3, 3, 6, 9, 9.7, 9.9, 10])
    assert endpoint(result) == 4.0
