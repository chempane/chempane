"""Alle Lehrbeispiele über beide registrierten Werkzeuge ausführen."""
import asyncio
import json
import re
from pathlib import Path

import pytest

from chempane.remote import create_remote_server
from chempane.server import create_server


def examples():
    docs = Path(__file__).resolve().parents[1] / "docs"
    for path in sorted(docs.glob("lab-*.md")):
        if path.name == "lab-graphics.md":
            continue
        for match in re.finditer(r"```json\n(.*?)\n```", path.read_text(), re.S):
            yield json.loads(match[1])


EXAMPLES = list(examples())


@pytest.fixture(scope="module")
def servers():
    return create_server("pharma"), create_remote_server(("all",))


def test_every_lab_method_has_a_working_example(servers):
    from pydantic import TypeAdapter

    from chempane.calculator.lab import LabRequest

    methods = set(TypeAdapter(LabRequest).json_schema()["discriminator"]["mapping"])
    assert methods == {example["method"] for example in EXAMPLES}


@pytest.mark.parametrize("analysis", EXAMPLES, ids=lambda a: a["method"])
def test_lab_method_local_and_hosted(servers, analysis):
    outputs = []
    for server in servers:
        result = asyncio.run(server.call_tool("calculate_lab", {"analysis": analysis}))
        assert not result.is_error, result.content
        text = result.content[0].text
        assert re.search(r"\d", text) and not re.search(r"\b(nan|inf)\b", text.lower())
        assert len(text) < 30000
        outputs.append(text)
    assert outputs[0] == outputs[1]


def test_lab_rejects_mixed_inputs():
    from chempane.server import calculate_lab

    for analysis in [{"method": "fictional"}, {"method": "area_percent", "areas": [2, 3], "tablets": 2}]:
        with pytest.raises(ValueError):
            calculate_lab(analysis).text


def test_control_boundary():
    from chempane.server import calculate_lab
    q = dict(method="control_chart", target=.1, control_sd=.3)
    assert "Outside limits: none" in calculate_lab(dict(q, values=[1.0])).text
    assert "Outside limits: #3, #4" in calculate_lab(dict(q, values=[-.8, 1, -.80001, 1.00001])).text


def test_constant_pair_difference():
    from chempane.server import calculate_lab
    with pytest.raises(ValueError, match="standard error is zero"):
        calculate_lab(dict(method="paired_t", values=[1.1, 2.2, 3.3], other=[1., 2.1, 3.2])).text


def test_endpoint_at_last_reading():
    from chempane.server import calculate_lab
    result = calculate_lab(dict(
        method="titration_intersection", volumes_ml=[0,2,4,6,8,10,11,12,14,16,18,20],
        signals=[50,50.2,50.4,50.6,50.8,51,52.3,53.6,56.2,58.8,61.4,64],
        first_ml=[0,10], second_ml=[11,20])).text
    assert "**10 mL**" in result


def _example(method):
    return next(q for q in EXAMPLES if q["method"] == method)


@pytest.mark.parametrize("method, expected", [
    ("fluorimetry", "3 mg/L"), ("aas", "2 mg/L"), ("flame_photometry", "4 mg/L"),
    ("quantitative_ir", "5 mg/L"), ("uv_multicomponent", "0.001, 0.002, 0.003 mol/L"),
    ("derivative_spectroscopy", "0.2 nm⁻¹, 0.2 nm⁻²"),
    ("hplc", "6 mg/L"), ("gc", "3 mg/L"), ("kovats_index", "850"),
    ("linear_retention_index", "840"), ("system_suitability", "3 of 3 criteria met"),
])
def test_instrument_examples(method, expected):
    from chempane.server import calculate_lab
    assert expected in calculate_lab(_example(method)).text


@pytest.mark.parametrize("method, change", [
    ("aas", dict(sample_signal=2)), ("aas", dict(signals=[1, 1, 1])),
    ("uv_multicomponent", dict(epsilon_l_mol_cm=[[1, 2, 3]] * 4)),
    ("derivative_spectroscopy", dict(wavelengths_nm=[240, 240, 241])),
    ("gc", dict(is_areas=None)), ("hplc", dict(areas=[10, 20])),
    ("kovats_index", dict(dead_time_min=3)), ("linear_retention_index", dict(retention_min=9)),
    ("system_suitability", dict(symmetry_limits=[1.5, 1])),
])
def test_invalid_readings(method, change):
    from chempane.server import calculate_lab
    with pytest.raises(ValueError):
        calculate_lab(_example(method) | change).text


def test_failed_suitability():
    from chempane.server import calculate_lab
    result = calculate_lab(_example("system_suitability") | dict(min_resolution=3)).text
    assert "2 of 3 criteria met" in result and "2.95" in result and "FAIL" in result


def test_endpoint_with_small_slope_difference():
    from chempane.server import calculate_lab
    result = calculate_lab(dict(
        method="titration_intersection", volumes_ml=[0,2,4,6,8,10,11,12,14,16,18,20],
        signals=[49,49.2,49.4,49.6,49.8,50,50.2,50.4,50.8,51.2,51.6,52],
        first_ml=[0,10], second_ml=[11,20])).text
    assert "**10 mL**" in result


def test_optical_loq_before_dilution():
    from chempane.server import calculate_lab
    result = calculate_lab(_example("aas") | dict(
        signals=[.01, .22, .41], sample_signal=.02, dilution_factor=100)).text
    assert "below estimated LOQ" in result and "Original =" not in result


def test_uv_blank_noise_at_uninformative_wavelength():
    from chempane.server import calculate_lab
    q = _example("uv_multicomponent")
    result = calculate_lab(q | dict(epsilon_l_mol_cm=q["epsilon_l_mol_cm"] + [[0, 0, 0]],
                                    absorbances=q["absorbances"] + [-.002])).text
    assert "0.001, 0.002, 0.003 mol/L" in result and "residual norm = 0.002" in result


@pytest.mark.parametrize("method, change", [
    ("hplc", dict(sample_area=60)), ("hplc", dict(sample_area=5)),
    ("gc", dict(sample_area=120)), ("gc", dict(sample_area=10)),
])
def test_response_factor_outside_standards(method, change):
    from chempane.server import calculate_lab
    with pytest.raises(ValueError, match="outside the calibrated range"):
        calculate_lab(_example(method) | change).text


def test_response_factor_at_range_limits():
    from chempane.server import calculate_lab
    q = dict(method="hplc", standards_mg_l=[1, 2, 3], areas=[10, 20, 30])
    assert "**1 mg/L**" in calculate_lab(q | dict(sample_area=10)).text
    assert "**3 mg/L**" in calculate_lab(q | dict(sample_area=30)).text


def test_lab_schema_carries_no_generated_titles():
    from pydantic import TypeAdapter

    from chempane.calculator.lab import LabRequest

    def generated(node):
        if isinstance(node, dict):
            return sum(isinstance(v, str) and k == "title" or generated(v) for k, v in node.items())
        return sum(map(generated, node)) if isinstance(node, list) else 0

    schema = TypeAdapter(LabRequest).json_schema()
    assert len(schema["$defs"]) >= 49 and generated(schema) == 0
