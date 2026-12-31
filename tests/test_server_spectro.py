"""`predict_spectrum`: was im Spektrum zu erwarten ist, als Text."""

import pytest

from chempane.server import predict_spectrum


def test_ir_bands_come_as_a_readable_table():
    out = predict_spectrum("ir_bands", structure="CC(=O)Oc1ccccc1C(=O)O").text
    assert out.startswith("#")
    assert "cm⁻¹" in out
    assert "C=O (ester)" in out
    assert "C=O (carboxylic acid)" in out


def test_ir_bands_explain_what_distinguishes_them():
    out = predict_spectrum("ir_bands", structure="CC=O").text
    assert "Fermi" in out or "aldehyde" in out.lower()


def test_ir_bands_mention_that_ranges_shift():
    """Konjugation verschiebt die Carbonylbande — ohne den Hinweis wirkt die
    Tabelle absoluter, als sie ist."""
    out = predict_spectrum("ir_bands", structure="CC(=O)C").text
    assert "conjugation" in out.lower()


def test_assign_wavenumber_lists_the_candidates():
    out = predict_spectrum("assign_wavenumber", wavenumber=1715).text
    assert "C=O" in out


def test_assign_wavenumber_outside_the_range_explains_itself():
    out = predict_spectrum("assign_wavenumber", wavenumber=120).text
    assert "fingerprint" in out.lower() or "400" in out


def test_nmr_signals_reports_count_and_ratio():
    out = predict_spectrum("nmr_signals", structure="CCO").text
    assert "3 signal" in out
    assert "3:2:1" in out


def test_nmr_output_carries_the_diastereotopic_limitation():
    """Die Grenze muss beim Nutzer ankommen, nicht nur im Docstring stehen."""
    out = predict_spectrum("nmr_signals", structure="CC(O)CC").text
    assert "Diastereotope" in out or "diastereotope" in out.lower()


def test_nmr_output_says_it_gives_no_shifts():
    out = predict_spectrum("nmr_signals", structure="CCO").text
    assert "ppm" in out


def test_missing_structure_says_so():
    with pytest.raises(ValueError, match="structure"):
        predict_spectrum("ir_bands").text


def test_missing_wavenumber_says_so():
    with pytest.raises(ValueError, match="wavenumber"):
        predict_spectrum("assign_wavenumber").text


def test_unknown_topic_fails_audibly():
    with pytest.raises(ValueError, match="topic"):
        predict_spectrum("hellsehen", structure="CCO").text


def test_unparseable_structure_is_rejected():
    """Kaputtes SMILES scheitert offline mit eigener Diagnose.

    Früher „Q%%%": seit Namen über resolve() laufen (Befund 30.10.2026), ginge
    das in die Namenskaskade und damit ins Netz. Ein offenes Ringzeichen ist
    eindeutig SMILES und bleibt die Prüfung, ohne Netz.
    """
    with pytest.raises(ValueError, match="SMILES"):
        predict_spectrum("nmr_signals", structure="C1CC(").text


def test_a_compound_name_is_resolved_instead_of_rejected(monkeypatch):
    """Befund 30.10.2026: „Aspirin" scheiterte mit „could not be parsed".

    Jedes andere Tool nimmt Namen; hier musste das Modell SMILES aus dem
    Gedächtnis tippen — genau die Stelle, an der Stereochemie still kippt.
    """
    from chempane import server

    seen = []

    def fake_resolve(text):
        seen.append(text)
        from rdkit import Chem
        smiles = "CC(=O)Oc1ccccc1C(=O)O"
        return smiles, Chem.MolFromSmiles(smiles)

    monkeypatch.setattr(server, "resolve", fake_resolve)
    out = predict_spectrum("ir_bands", structure="aspirin").text
    assert seen == ["aspirin"]
    assert "aspirin" in out.splitlines()[0]
    assert "C=O (carboxylic acid)" in out

    nmr = predict_spectrum("nmr_signals", structure="aspirin").text
    assert "aspirin" in nmr.splitlines()[0]


@pytest.mark.parametrize("smiles", [
    "Cn1c(=O)c2[nH]cnc2n(C)c1=O", "Cn1cnc2c1c(=O)[nH]c(=O)n2C",
    "O=c1cc[nH]c(=O)[nH]1", "O=c1cccc[nH]1",
])
def test_ring_carbonyl_ranges_do_not_invite_a_second_shift(smiles):
    out = predict_spectrum("ir_bands", structure=smiles).text
    assert "20–30" not in out
    assert out.count("already include") == 1
    assert "conjugation" in out
    assert "Do not shift" in out


def test_mixed_carbonyl_hints_stay_with_their_own_group():
    from chempane.remote import remote_predict_spectrum

    # Das zusätzliche CH₂ isoliert das Keton vom konjugierten Ring.
    smiles = "CC(=O)Cc1ccc(=O)[nH]c1"
    out = predict_spectrum("ir_bands", structure=smiles).text
    hints = [line for line in out.splitlines() if line.startswith("- **C=O")]
    ketone = next(line for line in hints if "(ketone)" in line)
    lactam = next(line for line in hints if "ring lactam" in line)
    assert "Conjugation can lower" in ketone and "Do not shift" not in ketone
    assert "Do not shift" in lactam and "can lower" not in lactam
    assert remote_predict_spectrum("ir_bands", structure=smiles).text == out


@pytest.mark.parametrize("smiles,other_nh", [
    ("Cn1c(=O)[nH]c2nc[nH]c2c1=O", ["imidazole ring"]),
    ("Cn1cnc2[nH]c(=O)[nH]c(=O)c21", ["xanthine imide"]),
    ("Cn1cnc2c1c(=O)n(C)c(=O)[nH]2", []),
])
def test_xanthine_n3h_is_identified_without_inventing_an_ir_range(smiles, other_nh):
    from chempane.remote import remote_predict_spectrum

    out = predict_spectrum("ir_bands", structure=smiles).text
    assert "N3–H is present" in out and "no separate range" in out
    rows = [line.split("|")[2].strip() for line in out.splitlines() if "| N–H" in line]
    assert rows == [f"N–H ({group})" for group in other_nh]
    assert remote_predict_spectrum("ir_bands", structure=smiles).text == out
    for control in ("Cn1c(=O)c2[nH]cnc2n(C)c1=O", "Cn1cnc2c1c(=O)[nH]c(=O)n2C",
                    "O=c1cc[nH]c(=O)[nH]1", "Cn1cnc2n([2H])c(=O)[nH]c(=O)c21"):
        assert "N3–H" not in predict_spectrum("ir_bands", structure=control).text


def test_n3h_limitation_is_separate_from_the_carbonyl_assignment():
    out = predict_spectrum("ir_bands", structure="Cn1cnc2c1c(=O)n(C)c(=O)[nH]2").text
    note, = [line for line in out.splitlines() if "N3–H" in line]
    assert "C=O" not in note
    assert not note.startswith("|")


def test_directly_attached_ketone_and_lactam_both_include_conjugation():
    from chempane.remote import remote_predict_spectrum

    smiles = "CC(=O)c1ccc(=O)[nH]c1"
    out = predict_spectrum("ir_bands", structure=smiles).text
    hints = [line for line in out.splitlines() if line.startswith("- **C=O")]
    assert len(hints) == 2 and all("Do not shift" in line for line in hints)
    assert "Conjugation can lower" not in out
    assert remote_predict_spectrum("ir_bands", structure=smiles).text == out
