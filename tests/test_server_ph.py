"""`calculate_ph`: die Zahl zu den pH-Diagrammen, die der Server längst zeichnet."""

import pytest

from chempane.server import calculate_ph


def test_weak_acid_gives_the_ph_and_both_routes():
    out = calculate_ph("weak_acid", concentration=0.1, pka=4.76).text
    assert "2.88" in out
    assert "pKa" in out
    # Näherung und exakter Wert nebeneinander — das ist der Lerninhalt.
    assert "approx" in out.lower() or "½" in out


def test_weak_acid_flags_a_broken_approximation():
    out = calculate_ph("weak_acid", concentration=0.001, pka=2.86).text
    assert "no longer holds" in out or "approximation" in out.lower()


def test_polyprotic_acid_takes_a_list():
    out = calculate_ph("weak_acid", concentration=0.1, pka_values=[2.15, 7.20, 12.35]).text
    assert "1.6" in out


def test_weak_base_from_pkb():
    out = calculate_ph("weak_base", concentration=0.1, pkb=4.75).text
    assert "11.1" in out


def test_buffer_reports_ph_ratio_and_capacity():
    out = calculate_ph(
        "buffer", acid_concentration=0.1, base_concentration=0.1, pka=4.76
    ).text
    assert "4.76" in out
    assert "capacity" in out.lower()


def test_buffer_recipe_gives_something_you_can_weigh():
    out = calculate_ph(
        "buffer_recipe",
        target_ph=4.76,
        pka=4.76,
        total_concentration=0.1,
        volume_ml=500,
        acid_molar_mass=60.05,
        base_molar_mass=82.03,
    ).text
    assert "1.50" in out
    assert "2.05" in out
    assert "g" in out


def test_buffer_recipe_without_molar_masses_still_gives_moles():
    out = calculate_ph(
        "buffer_recipe", target_ph=7.2, pka=7.2, total_concentration=0.1, volume_ml=1000
    ).text
    assert "mol" in out


def test_strong_acid_dilute_case_carries_the_warning():
    out = calculate_ph("strong_acid", concentration=1e-8).text
    assert "6.9" in out
    assert "water" in out.lower()


def test_strong_base_works():
    out = calculate_ph("strong_base", concentration=0.01).text
    assert "12" in out


def test_missing_pka_says_so():
    with pytest.raises(ValueError, match="pka|pKa"):
        calculate_ph("weak_acid", concentration=0.1).text


def test_unknown_topic_fails_audibly():
    with pytest.raises(ValueError, match="topic"):
        calculate_ph("saurewerden", concentration=0.1).text


def test_output_is_markdown_with_a_heading():
    out = calculate_ph("weak_acid", concentration=0.1, pka=4.76).text
    assert out.startswith("#")


def test_ionisation_gibt_anteile_und_henderson_hasselbalch():
    out = calculate_ph("ionisation", pka=3.5, target_ph=1.5, drug_type="acid").text
    assert "99.01 %" in out  # ungeladen, resorbierbar
    assert "0.99 %" in out  # geladen
    assert "10^(pH − pKa)" in out


def test_zero_pkb_is_distinct_from_an_omitted_constant_in_both_profiles():
    from chempane.remote import remote_calculate_ph

    for fn in (calculate_ph, remote_calculate_ph):
        assert "12.96" in fn(topic="weak_base", concentration=0.1, pkb=0).text
        assert "11.12" in fn(topic="weak_base", concentration=0.1, pka=9.25).text
        with pytest.raises(ValueError, match="needs either"):
            fn(topic="weak_base", concentration=0.1)
