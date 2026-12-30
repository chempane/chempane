"""Benannte Unterschiede im Strukturvergleich (W25): Name, Ort und Datenblock.

Der Ort wird gegen die gezeichneten Markierungen gemessen, nicht gegen die eigene Rechnung. Die erwarteten
Namen stehen von Hand in der Tabelle.
"""

import html
import json
import math
import re

import pytest
from rdkit import Chem

from chempane import image_export, plot_points, remote, server
from chempane.generator import generate_2d

ARYL, CHAIN = "on an aromatic carbon", "on a chain carbon"
SALICYLIC, ASPIRIN = "Oc1ccccc1C(=O)O", "CC(=O)Oc1ccccc1C(=O)O"
MORPHINE = "CN1CC[C@]23c4c5ccc({})c4O[C@H]2[C@@H](O)C=C[C@H]3[C@H]1C5"
NAMED = {
    "salicylic acid, aspirin": (SALICYLIC, ASPIRIN, [("OH → OCOCH₃", ARYL)]),
    "ethanol, ethylamine": ("CCO", "CCN", [("OH → NH₂", CHAIN)]),
    "caffeine, theophylline": ("Cn1cnc2c1c(=O)n(C)c(=O)n2C", "Cn1c2nc[nH]c2c(=O)n(C)c1=O", [("NCH₃ → NH", "on an aromatic nitrogen")]),
    "o-xylene, p-xylene": ("Cc1ccccc1C", "Cc1ccc(C)cc1", [("CH₃ → H", ARYL), ("H → CH₃", ARYL)]),
    "morphine, codeine": (MORPHINE.format("O"), MORPHINE.format("OC"), [("OH → OCH₃", ARYL)]),
    "acetic acid, methyl acetate": ("CC(=O)O", "CC(=O)OC", [("OH → OCH₃", "on a C=O carbon")]),
    "aniline, dimethylaniline": ("Nc1ccccc1", "CN(C)c1ccccc1", [("NH₂ → N(CH₃)₂", ARYL)]),
    "phenol, isopropoxybenzene": ("Oc1ccccc1", "CC(C)Oc1ccccc1", [("OH → OCH(CH₃)₂", ARYL)]),
    "ethanol, octanol": ("CCO", "CCCCCCCCO", [("H → (CH₂)₅CH₃", CHAIN)]),
    "chloromethane, chloroform": ("CCl", "ClC(Cl)Cl", [("2 H → 2 Cl", CHAIN)]),
    "phenol, nitrophenol": ("Oc1ccccc1", "Oc1ccc([N+](=O)[O-])cc1", [("H → NO₂", ARYL)]),
    "mesitylene, toluene": ("Cc1cc(C)cc(C)c1", "Cc1ccccc1", [("CH₃ → H (1)", ARYL), ("CH₃ → H (2)", ARYL)]),
    "cyclohexanone, cyclohexanol": ("O=C1CCCCC1", "OC1CCCCC1", [("C=O → C–OH", "one bond")]),
    "butene, butane": ("CC=CC", "CCCC", [("C=C → C–C", "one bond")]),
    # Zwei verschiedene Reste am selben N: in Klammern, sonst liest es sich als eine Kette, und nie nach Eingabefolge
    "ethylamine, ethylmethylaminoethane": ("CCN", "CCN(C)CC", [("NH₂ → N(CH₂CH₃)(CH₃)", CHAIN)]),
    "the same, written the other way round": ("CCN", "CCN(CC)C", [("NH₂ → N(CH₂CH₃)(CH₃)", CHAIN)]),
    "iminium, ammonium": ("CC=[NH2+]", "CC[NH3+]", [("C=NH₂⁺ → C–NH₃⁺", "one bond")]),
    "acetic acid, acetate": ("CC(=O)O", "CC(=O)[O-]", [("OH → O⁻", "different charge")]),
    "alanine, protonated": ("CC(N)C(=O)O", "CC([NH3+])C(=O)O", [("NH₂ → NH₃⁺", "different charge")]),
    "ethanol, 13C": ("CCO", "[13CH3]CO", [("CH₃ → ¹³CH₃", "different isotope")]),
}
UNNAMED = {
    "ring becomes aromatic": ("C1CCCCC1", "c1ccccc1", "marked: 6 bonds left, 6 bonds right"),
    "several changes in one place": ("CC12CCC3C(CCC4=CC(=O)CCC34C)C1CCC2O", "CC12CCC3c4ccc(O)cc4CCC3C1CCC2O", "marked: 1 atom left, 7 bonds right"),
    "ring atom": ("c1ccncc1", "c1ccccc1", "marked: 1 atom left, 1 atom right"),
    "ring size": ("C1CCCC1", "C1CCCCC1", "marked: 1 bond left, 1 atom right"),
    "ring closure": ("C1CCCCC1", "CCCCCC", "marked: 1 bond left, nothing right"),
    "group outside the table": ("NC(CS)C(=O)O", "NC(CSSCC(N)C(=O)O)C(=O)O", "marked: nothing left, 7 atoms right"),
    "charge and group": ("CN(C)C", "C[N+](C)(C)C", "marked: 1 atom left, 2 atoms right"),
}
NOTHING = {
    "identical": ("CCO", "OCC"), "enantiomers": ("C[C@H](N)C(=O)O", "C[C@@H](N)C(=O)O"), "E/Z": ("C/C=C/C", "C/C=C\\C"),
    "epimers": ("OC[C@H]1OC(O)[C@H](O)[C@@H](O)[C@@H]1O", "OC[C@H]1OC(O)[C@H](O)[C@@H](O)[C@H]1O"),
    "nothing in common": ("CC", "O"), "salt and water": ("[Na+].[Cl-]", "O"),
}


def drawn(left, right, labels=("A", "B")):
    return image_export.render_comparison_svg([generate_2d(Chem.MolFromSmiles(s)) for s in (left, right)], list(labels))


def block(svg):
    found = re.findall(r'<desc id="chempane-points">(.*?)</desc>', svg, re.S)
    assert len(found) <= 1
    return json.loads(html.unescape(found[0])) if found else None


def on_a_mark(svg, at):
    """Liegt der Punkt in einer der roten Flächen, die RDKit gezeichnet hat?"""
    for x, y, r in re.findall(r"<ellipse cx='([\d.]+)' cy='([\d.]+)' rx='([\d.]+)'", svg):
        if math.dist(at, (float(x), float(y))) < float(r):
            return True
    for d in re.findall(r"<path class='bond-\d+ atom-\d+ atom-\d+' d='([^']*)' style='fill:#FF7F7F", svg):
        corners = [tuple(map(float, p.split(","))) for p in re.findall(r"-?[\d.]+,-?[\d.]+", d)]
        inside = False
        for (x1, y1), (x2, y2) in zip(corners, corners[1:] + corners[:1]):
            if (y1 > at[1]) != (y2 > at[1]) and at[0] < (x2 - x1) * (at[1] - y1) / (y2 - y1) + x1:
                inside = not inside
        if inside:
            return True
    return False


@pytest.mark.parametrize("case", NAMED)
def test_names_follow_from_the_structures(case):
    left, right, expected = NAMED[case]
    points = block(drawn(left, right))["points"]
    assert sorted((p["label"], p["text"]) for p in points) == sorted(expected)


@pytest.mark.parametrize("case", [k for k in NAMED if "(1)" not in str(NAMED[k])])
def test_swapped_structures_swap_the_name(case):
    left, right, expected = NAMED[case]
    labels = {p["label"] for p in block(drawn(right, left))["points"]}
    assert labels == {" → ".join(reversed(label.split(" → "))) for label, _ in expected}


@pytest.mark.parametrize("case", UNNAMED)
def test_anything_unsure_gets_a_number_not_a_name(case):
    left, right, text = UNNAMED[case]
    (point,) = block(drawn(left, right))["points"]
    assert (point["label"], point["text"]) == ("difference 1", text)


@pytest.mark.parametrize("case", NOTHING)
def test_no_difference_no_block(case):
    assert block(drawn(*NOTHING[case])) is None


@pytest.mark.parametrize("case", [*NAMED, *UNNAMED])
def test_points_sit_on_the_drawn_marks_in_both_halves(case):
    svg = drawn(*{**NAMED, **UNNAMED}[case][:2])
    for p in block(svg)["points"]:
        assert on_a_mark(svg, p["at"]), p
        assert (p["at"][0] < 500) != (p["also"][0] < 500), "je einer links und rechts"
        half = "left" if p["also"][0] < 500 else "right"
        if p["text"].startswith("marked") and f"nothing {half}" not in p["text"]:
            assert on_a_mark(svg, p["also"]), p


def test_the_partner_without_a_mark_is_the_matching_atom():
    """Salicylsäure trägt keine Markierung: `also` liegt dort auf dem O der phenolischen OH-Gruppe."""
    svg = drawn(SALICYLIC, ASPIRIN)
    (point,) = block(svg)["points"]
    mol = generate_2d(Chem.MolFromSmiles(SALICYLIC))
    ((oxygen, ring),) = mol.GetSubstructMatches(Chem.MolFromSmarts("[OH]c"))
    ends = [tuple(map(float, v)) for v in re.findall(
        rf"class='bond-\d+ atom-(?:{oxygen} atom-{ring}|{ring} atom-{oxygen})' d='M ([\d.]+),([\d.]+) L", svg)]
    assert min(math.dist(point["also"], e) for e in ends) < 60
    assert not on_a_mark(svg, point["also"])


def test_free_ion_has_no_partner():
    points = block(drawn("CC(=O)[O-].[Na+]", "CC(=O)O"))["points"]
    alone = [p for p in points if "also" not in p]
    assert [p["label"].startswith("difference") for p in alone] == [True]


def test_only_the_block_is_new(monkeypatch):
    for left, right, *_ in (*NAMED.values(), *UNNAMED.values()):
        svg = drawn(left, right)
        with monkeypatch.context() as m:
            m.setattr(image_export, "_name_differences", lambda svg, *_: svg)
            assert plot_points.strip(svg) == drawn(left, right) != svg


def test_block_carries_both_names_as_text():
    svg = drawn("CCO", "CCN", ["<b>Äther</b> & Co", "Amin"])
    assert "<b>" not in svg
    data = block(svg)
    assert (data["v"], data["plot"], data["scale"], data["between"]) == (1, "comparison", 2, ["<b>Äther</b> & Co", "Amin"])
    assert "delta" not in data, "zwei Unterschiede ergeben keine Differenz"


def test_unfinished_search_names_nothing(monkeypatch):
    find = image_export._comparison_matches
    monkeypatch.setattr(image_export, "_comparison_matches", lambda mols, t: image_export._Incomplete(find(mols, t)))
    svg = drawn("CCO", "CCN")
    assert "FF7F7F" in svg and block(svg) is None


def test_more_than_two_structures_stay_as_they_were():
    mols = [generate_2d(Chem.MolFromSmiles(s)) for s in ("CCO", "CCN", "CCS")]
    assert block(image_export.render_comparison_svg(mols, ["a", "b", "c"])) is None


def test_payloads_keep_the_block_and_a_tight_limit_drops_it():
    pair = {"structures": [SALICYLIC, ASPIRIN], "labels": ["salicylic acid", "aspirin"]}
    for payload in (server._comparison_figure(pair["structures"], pair["labels"], "")[0], remote.remote_compare_molecules(**pair)):
        assert block(payload.svg)["points"][0]["label"] == "OH → OCOCH₃"
    tools = ("compare_molecules",)
    full = remote._panel_result(remote.remote_compare_molecules, tools)(**pair)
    size = remote.result_size(full)
    tight = remote._panel_result(remote.remote_compare_molecules, tools, max_chars=size - 1)(**pair)
    assert remote.result_size(tight) < size and block(tight.structured_content["svg"]) is None
