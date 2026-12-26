"""`generate_calibration_curve`: Gerade zeichnen UND Proben zurückrechnen."""

from pathlib import Path

import pytest

from chempane.image_export import PNG_MAGIC
from chempane.payloads import PlotPayload, StandardAddition
from chempane.server import generate_calibration_curve

STANDARDS = [0.1, 0.2, 0.4, 0.6, 0.8]
SIGNALS = [0.105, 0.203, 0.402, 0.601, 0.798]


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path / "diagramme")
    return tmp_path


def test_writes_png_and_svg(_isolate):
    p = generate_calibration_curve(STANDARDS, SIGNALS, substance="Paracetamol")
    assert set(p.files) == {"png", "svg"}
    png = Path(p.files["png"])
    assert png.read_bytes()[: len(PNG_MAGIC)] == PNG_MAGIC
    assert png.parent == _isolate / "diagramme"
    assert "<svg" in Path(p.files["svg"]).read_text()


@pytest.mark.parametrize("options", [
    {},
    {"through_origin": True},
    {"standard_addition": StandardAddition(unit="mg/L", aliquot_ml=5, final_ml=25)},
])
def test_calibration_marker_for_panel(options):
    p = generate_calibration_curve([0, 2, 4], [6, 10, 14], **options)
    assert p.svg.count('id="chempane-calibration"') == 1


def test_returns_a_plot_payload_with_the_equation():
    p = generate_calibration_curve(STANDARDS, SIGNALS)
    assert isinstance(p, PlotPayload)
    assert p.type == "plot"
    assert "R²" in p.subtitle
    assert "y =" in p.subtitle


def test_unknown_signal_is_read_back_and_reported():
    p = generate_calibration_curve(STANDARDS, SIGNALS, unknown_signals=[0.5])
    joined = " ".join(p.notes)
    assert "0.5" in joined
    # Bei y ≈ x liegt die Konzentration nahe 0,5.
    assert "0.49" in joined or "0.50" in joined


def test_extrapolated_sample_is_flagged_not_hidden():
    p = generate_calibration_curve(STANDARDS, SIGNALS, unknown_signals=[2.5])
    joined = " ".join(p.notes).lower()
    assert "outside the calibrated range" in joined


def test_several_unknowns_all_appear():
    p = generate_calibration_curve(STANDARDS, SIGNALS, unknown_signals=[0.3, 0.5, 0.7])
    joined = " ".join(p.notes)
    assert joined.count("Signal") >= 3


def test_detection_limits_are_reported_for_real_data():
    p = generate_calibration_curve(STANDARDS, SIGNALS)
    assert any("detection" in n.lower() for n in p.notes)


def test_detection_limits_name_the_method_actually_computed():
    """Gerechnet wird 3,3·s(y)/a und 10·s(y)/a mit der Reststreuung der Geraden:
    die Schnellschätzung nach ICH Q2, nicht das Kalibrierverfahren nach DIN 32645
    (das braucht t-Quantile und Prognoseintervall)."""
    p = generate_calibration_curve(STANDARDS, SIGNALS)
    limit_note = next(n for n in p.notes if "detection" in n.lower())
    assert "ICH Q2" in limit_note
    doc = generate_calibration_curve.__doc__
    assert "DIN" not in doc
    assert "ICH Q2" in doc


def test_poor_linearity_is_called_out():
    p = generate_calibration_curve(
        [0.1, 0.2, 0.4, 0.6, 0.8], [0.10, 0.35, 0.30, 0.75, 0.60]
    )
    assert any("R²" in n for n in p.notes)


def test_through_origin_changes_the_equation():
    normal = generate_calibration_curve(STANDARDS, SIGNALS).subtitle
    forced = generate_calibration_curve(STANDARDS, SIGNALS, through_origin=True).subtitle
    assert normal != forced
    assert "+" not in forced.split("·")[0]


def test_two_standards_are_rejected():
    with pytest.raises(ValueError, match="three"):
        generate_calibration_curve([0.1, 0.2], [0.1, 0.2])


def test_empty_input_says_what_is_missing():
    with pytest.raises(ValueError, match="concentrations|signals"):
        generate_calibration_curve([], [])


def test_axis_labels_reach_the_figure():
    """Ohne Einheit an der Achse ist die Grafik im Protokoll wertlos."""
    p = generate_calibration_curve(
        STANDARDS, SIGNALS, x_label="c [µg/mL]", y_label="A (243 nm)"
    )
    assert "µg/mL" in p.svg


@pytest.mark.parametrize("direction", [1, -1])
def test_each_sample_is_checked_against_estimated_limits(direction):
    # y = ±x, Residuen (1, −2, 1, 0, 0), s(y) = √2. LOD ≈ 4,67 und LOQ ≈ 14,14.
    p = generate_calibration_curve(
        [0, 7, 14, 21, 28],
        [direction * y for y in (1, 5, 15, 21, 28)],
        unknown_signals=[direction * y for y in (2, 8, 20, -1, 50)],
    )
    low, middle, high, below, above = [n for n in p.notes if n.startswith("Signal")]
    assert "below estimated LOD" in low
    assert "below estimated LOQ" in middle
    assert "below estimated" not in high + above
    assert "below estimated LOD" in below and "outside" in below
    assert "outside" in above
    low_note, high_note = [n for n in p.notes if "lies outside" in n]
    assert "Check the blank" in low_note and "dilute" not in low_note.lower()
    assert "dilute" in high_note.lower()
    assert not any("should not anchor" in n for n in p.notes)
    assert any("R²" in n for n in p.notes)
    assert any("|a|" in n for n in p.notes)


def test_decimal_line_does_not_invent_limits_from_roundoff():
    p = generate_calibration_curve(
        [1, 2, 3, 4, 5], [0.2, 1, 1.8, 2.6, 3.4], unknown_signals=[0]
    )
    assert any("scatter" in n for n in p.notes)
    assert not any("below estimated" in n for n in p.notes)


def _assay(*samples, unit="mg/L", **kwargs):
    return generate_calibration_curve(
        [2, 4, 6, 8, 10], [0.102, 0.198, 0.303, 0.401, 0.498],
        assay={"unit": unit, "samples": list(samples)}, **kwargs,
    )


def test_tablet_powder_from_replicates_with_serial_dilution():
    # OLS: a = 199/4000, b = 19/10000. Mittel der Rückrechnungen = 20906/2985.
    p = _assay(dict(readings=[0.351, 0.348, 0.352], dilution_factors=[2, 5],
                    stock_ml=100, sample_mg=250))
    text = " ".join(p.notes)
    for expected in ("n = 3", "0.350333", "7.00369 mg/L", "SD 0.0418425 mg/L",
                     "2 × 5", "70.0369 mg/L", "7.00369 mg", "2.80147 %", "28.0147 mg/g"):
        assert expected in text
    assert "mg/tablet" not in text
    assert "mg/L" in p.svg


def test_separate_preparations_and_units():
    p = _assay(dict(readings=[0.2009], dilution_factors=[10], stock_ml=100, tablets=2),
               dict(readings=[0.3004], dilution_factors=[2]), unit="mg/mL")
    text = " ".join(p.notes)
    assert "2000 mg/tablet" in text
    assert "12 mg/mL" in text
    assert "SD " not in text
    assert "mg/mL" in p.svg


@pytest.mark.parametrize("bad", [
    {"readings": []}, {"readings": [float("nan")]}, {"readings": [0.35], "sample_mg": 1},
    {"readings": [0.35], "dilution_factors": [0.1]}, {"readings": [0.35], "stock_ml": 0},
    {"readings": [0.35], "stock_ml": 10, "tablets": 1.5},
    {"readings": [0.35], "stock_ml": 10, "sample_mg": -1},
    {"readings": [0.35], "dilution_factor": 10},
    {"readings": [0.35], "dilution_factors": [1e200, 1e200]},
])
def test_bad_preparation_is_rejected(bad):
    with pytest.raises(ValueError):
        _assay(bad)


def test_no_mixed_modes_or_ambiguous_units():
    for kwargs in ({"unknown_signals": [1]}, {"unit": "mol/L"}, {"x_label": "mg/mL"}):
        with pytest.raises(ValueError):
            _assay(dict(readings=[0.35]), **kwargs)


@pytest.mark.parametrize("readings, reason", [([8], "LOQ"), ([2, 28], "LOD"), ([12, 30], "outside")])
def test_dilution_and_averaging_cannot_hide_bad_readings(readings, reason):
    p = generate_calibration_curve(
        [0, 7, 14, 21, 28], [1, 5, 15, 21, 28],
        assay={"unit": "mg/L", "samples": [dict(readings=readings, dilution_factors=[10],
                                                stock_ml=100, tablets=1)]},
    )
    text = " ".join(p.notes)
    assert "Content withheld" in text and reason in text.split("Content withheld")[1]
    assert "mg/tablet" not in text


def test_remote_assay_matches_local_without_files():
    from chempane.remote import remote_generate_calibration_curve

    sample = dict(readings=[0.2009], stock_ml=100, tablets=2)
    remote = remote_generate_calibration_curve(
        [2, 4, 6, 8, 10], [0.102, 0.198, 0.303, 0.401, 0.498],
        assay={"unit": "µg/mL", "samples": [sample]},
    )
    assert remote.notes == _assay(sample, unit="µg/mL").notes
    assert "0.2 mg/tablet" in " ".join(remote.notes)
    assert not remote.files


def test_endpoint_roundoff_does_not_block_content_but_real_extrapolation_does():
    p = generate_calibration_curve(
        [1, 2, 3], [0.3, 0.5, 0.7],
        assay={"unit": "mg/L", "samples": [
            {"readings": [0.3], "stock_ml": 100, "tablets": 1},
            {"readings": [0.29999], "stock_ml": 100, "tablets": 1},
        ]},
    )
    assert "0.1 mg/tablet" in " ".join(p.notes)
    assert sum("Content withheld" in n for n in p.notes) == 1


def test_assay_export_uses_same_safe_name_from_mcp_and_python(_isolate):
    from chempane.payloads import CalibrationAssay

    args = dict(concentrations=[1, 2, 3], signals=[1, 2, 3], substance="A / B")
    data = {"unit": "mg/L", "samples": [{"readings": [2]}]}
    direct = generate_calibration_curve(**args, assay=data)
    mcp = generate_calibration_curve(**args, assay=CalibrationAssay.model_validate(data))
    assert Path(direct.files["png"]).parent == _isolate / "diagramme"
    assert direct.files == mcp.files


def test_withheld_preparation_skips_back_calculation_for_otherwise_valid_batch():
    p = _assay(dict(readings=[0.6], dilution_factors=[1e200, 1e200]),
               dict(readings=[0.2009], stock_ml=100, tablets=2))
    text = " ".join(p.notes)
    assert "Content withheld" in text and "0.2 mg/tablet" in text


def test_each_stock_and_content_line_identifies_its_sample():
    p = _assay(dict(readings=[0.2009], stock_ml=100, tablets=2, sample_mg=250),
               dict(readings=[0.3004], dilution_factors=[2]))
    # Kurze Zeilen der Form "Label = Wert" zieht PlotView vor alle anderen
    # Zeilen. Die Probennummer in Klammern hält jeden Rechenweg zusammen.
    assert "Stock (sample 1)" in p.notes[1]
    assert "Mass fraction (sample 1)" in p.notes[2]
    assert "Per tablet (sample 1)" in p.notes[3]
    assert "Stock (sample 2)" in p.notes[5]


def test_inverse_calibration_interval_and_propagation():
    # Unabhängig: s_c = 0,037504696, t(3) = 3,182446, x = 20906/2985.
    p = _assay(dict(readings=[.351, .348, .352], dilution_factors=[10],
                    stock_ml=100, sample_mg=250), diagnostics=True)
    text = " ".join(p.notes)
    for expected in ("SD 0.04184 mg/L", "RSD 0.5974 %", "0.350333 − 0.0019",
                     "SE 0.0375 mg/L", "95% CI", "6.88433", "7.12304", "2.75373", "2.84922",
                     "df = 3", "calibration only"):
        assert expected in text
    assert "Residuals" in p.svg
    assert "Residuals" not in _assay(dict(readings=[.351])).svg


def test_recovery_is_on_measured_basis_for_reference_and_spike():
    text = " ".join(_assay(
        dict(readings=[.2009], reference=5, dilution_factors=[10]),
        dict(readings=[.3004], spike_added=5, unspiked=1.5),
    ).notes)
    assert "Reference recovery (sample 1)" in text and "80 %" in text
    assert "Spike recovery (sample 2)" in text and "90 %" in text


@pytest.mark.parametrize("data", [
    {"reference": 0}, {"spike_added": 2}, {"unspiked": 0},
    {"spike_added": 0, "unspiked": 0}, {"spike_added": 2, "unspiked": -1},
    {"reference": 1, "spike_added": 2, "unspiked": 0},
])
def test_recovery_rejects_missing_or_conflicting_input(data):
    with pytest.raises(ValueError):
        _assay(dict(readings=[.3], **data))


def test_extrapolation_blocks_recovery_and_interval_even_if_mean_is_inside():
    p = _assay(dict(readings=[.2, .55], reference=5), diagnostics=True)
    assert "Content withheld" in " ".join(p.notes)
    assert not any("recovery" in n or "95% CI" in n for n in p.notes)


def test_diagnostics_without_residual_scatter():
    p = generate_calibration_curve([1, 2, 3], [2, 4, 6], unknown_signals=[3], diagnostics=True)
    assert "Residuals" in p.svg
    assert "interval unavailable" in " ".join(p.notes)
    assert "95% CI" not in " ".join(p.notes)


def test_remote_diagnostics_with_reference():
    from chempane.remote import remote_generate_calibration_curve

    p = remote_generate_calibration_curve(
        [2, 4, 6, 8, 10], [.102, .198, .303, .401, .498], diagnostics=True,
        assay={"unit": "mg/L", "samples": [{"readings": [.2009], "reference": 5}]},
    )
    assert "Residuals" in p.svg and not p.files
    assert "95% CI" in " ".join(p.notes) and "80 %" in " ".join(p.notes)


def test_low_reading_blocks_recovery_and_interval_before_dilution():
    p = generate_calibration_curve(
        [0, 7, 14, 21, 28], [1, 5, 15, 21, 28], diagnostics=True,
        assay={"unit": "mg/L", "samples": [
            {"readings": [8, 24], "reference": 16, "dilution_factors": [10]},
        ]},
    )
    text = " ".join(p.notes)
    assert "below estimated LOQ" in text
    assert "recovery" not in text and "95% CI" not in text


def test_fixed_volume_standard_addition_blank_and_dilution():
    # y = 2(x+3), 5 mL auf 25 mL nach vorheriger Verdünnung 1:2.
    p = generate_calibration_curve(
        [0, 2, 4], [6.5, 10.5, 14.5], blank_signal=.5, diagnostics=True,
        standard_addition=dict(unit="mg/L", aliquot_ml=5, final_ml=25, dilution_factor=2),
    )
    text = " ".join(p.notes)
    for expected in ("−3 mg/L", "15 mg/L", "30 mg/L", "Blank"):
        assert expected in text
    assert "x-intercept" in p.svg and "Residuals" in p.svg
    assert "LOD" not in text and "outside the calibrated" not in text


def test_variable_volume_standard_addition_and_remote_parity():
    from chempane.remote import remote_generate_calibration_curve
    # 10 mL einer 2 mg/L Probe, Zusatz von 0, 2, 5 mL mit 10 mg/L.
    kwargs = dict(concentrations=[0, 20/12, 50/15], signals=[2, 40/12, 70/15],
                  standard_addition=dict(unit="mg/L", aliquot_ml=10, final_ml=[10, 12, 15]))
    p = generate_calibration_curve(**kwargs)
    assert "2 mg/L" in " ".join(p.notes)
    assert p.notes == remote_generate_calibration_curve(**kwargs).notes


@pytest.mark.parametrize("change", [
    {"concentrations": [1, 2, 3]}, {"through_origin": True}, {"unknown_signals": [1]},
    {"concentrations": [0, 0, 1]}, {"signals": [3, 3, 3]},
    {"standard_addition": dict(unit="mg/L", aliquot_ml=5, final_ml=4)},
    {"standard_addition": dict(unit="mg/L", aliquot_ml=5, final_ml=[5, 10])},
])
def test_bad_addition_is_rejected(change):
    args = dict(concentrations=[0, 2, 4], signals=[4, 8, 12],
                standard_addition=dict(unit="mg/L", aliquot_ml=5, final_ml=25))
    with pytest.raises(ValueError):
        generate_calibration_curve(**(args | change))


def test_blank_is_applied_to_standards_and_both_sample_modes():
    args = dict(concentrations=[1, 2, 3], signals=[3, 5, 7], through_origin=True, blank_signal=1)
    result = generate_calibration_curve(**args, unknown_signals=[6])
    assert "y = 2 · x" in result.subtitle and "**2.5**" in " ".join(result.notes)
    p = generate_calibration_curve(**args, assay={"unit": "mg/L", "samples": [{"readings": [6]}]})
    assert "2.5 mg/L" in " ".join(p.notes)


def _ratio(**changes):
    # Standards: x = 1, 2, 3 und y = 2, 4, 6. Probe: y = 5, x = 2,5.
    args = dict(concentrations=[1, 4, 9], signals=[21, 81, 61], blank_signal=1,
                assay={"unit": "mg/L", "internal_standard": {
                    "concentrations": [1, 2, 3], "signals": [12, 22, 12], "blank": 2},
                    "samples": [{"readings": [51, 101], "is_readings": [12, 22],
                                 "is_concentration": 4, "dilution_factors": [3]}]})
    args["assay"]["samples"][0].update(changes)
    return generate_calibration_curve(**args)


def test_internal_standard_uses_paired_ratios_and_real_units():
    p = _ratio()
    assert "y = 2 · x" in p.subtitle
    assert "10 mg/L" in " ".join(p.notes) and "30 mg/L" in " ".join(p.notes)
    assert "ratio" in p.svg
    assert "Content withheld" in " ".join(_ratio(is_readings=[12, 4]).notes)


@pytest.mark.parametrize("changes", [dict(is_concentration=0), dict(is_readings=[12]),
                                      dict(is_readings=[12, 2]), dict(is_readings=None)])
def test_bad_internal_standard_pairs_are_rejected(changes):
    with pytest.raises(ValueError):
        _ratio(**changes)


def test_weak_addition_no_intercept():
    p = generate_calibration_curve(
        [0, 1, 2, 3], [5, 5.2, 4.9, 5.1],
        standard_addition=dict(unit="mg/L", aliquot_ml=5, final_ml=25),
    )
    assert "Content withheld" in " ".join(p.notes)
    assert "x-intercept" not in p.svg + " ".join(p.notes)


@pytest.mark.parametrize("axis,unit", [
    ("Concentration (mg/L)", "mg/L"), ("c [mmol/L]", "mmol/L"), ("mg/L", "mg/L"),
])
def test_sample_and_limits_use_standard_unit_and_residual_precision(axis, unit):
    p = generate_calibration_curve(
        [2, 4, 6, 8, 10], [.101, .198, .305, .399, .502], unknown_signals=[.250], x_label=axis,
    )
    notes = " ".join(p.notes)
    assert f"**4.98 {unit}**" in notes
    assert f"4.98 {unit}" in p.svg
    assert f"≈ 0.20 {unit}" in notes and f"≈ 0.62 {unit}" in notes
    assert "4.98305" not in notes


def test_sample_precision_scales_with_the_standards():
    p = generate_calibration_curve(
        [2000, 4000, 6000, 8000, 10000], [.101, .198, .305, .399, .502],
        unknown_signals=[.250], x_label="Concentration [ng/mL]",
    )
    assert "**4980 ng/mL**" in " ".join(p.notes)


def test_bradford_extrapolation_repeats_displayed_value_and_unit():
    p = generate_calibration_curve(
        [.125, .25, .5, .75, 1], [.155, .21, .435, .66, .55],
        unknown_signals=[.179, 1.147], x_label="Concentration (mg/mL)",
    )
    for result in ("0.1 mg/mL", "1.9 mg/mL"):
        assert any(f"**{result}**" in n for n in p.notes)
        assert any(f"{result} lies outside" in n for n in p.notes)


def test_limits_stay_plain_numbers_for_large_standards():
    p = generate_calibration_curve(
        [2000, 4000, 6000, 8000, 10000], [.101, .198, .305, .399, .502], x_label="Concentration [ng/mL]",
    )
    notes = " ".join(p.notes)
    assert "≈ 200 ng/mL" in notes and "≈ 620 ng/mL" in notes
    assert "e+" not in notes


def test_limits_keep_the_assay_unit_without_an_axis_unit():
    p = generate_calibration_curve(
        [2, 4, 6, 8, 10], [.101, .198, .305, .399, .502],
        assay={"unit": "mg/L", "samples": [{"readings": [.25]}]},
    )
    assert "≈ 0.20 mg/L" in " ".join(p.notes)


def test_low_extrapolation_advice_names_an_action():
    p = generate_calibration_curve(
        [2, 4, 6, 8, 10], [.101, .198, .305, .399, .502], unknown_signals=[.02], x_label="Concentration (mg/L)",
    )
    assert any("Check the blank or add lower standards." in n for n in p.notes)
