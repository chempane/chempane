"""Pfeile in Worten im Schritt-SVG (W24): der Datenblock `chempane-arrows` je Familie.

Start und Ziel werden hier noch einmal aus der Schrittdefinition und den Atomen gelesen, nicht aus dem Modul,
das den Text schreibt.
"""

import json
import re

import pytest

from chempane import (
    mechanism_arrows,
    mechanism_coords,
    mechanism_renderer,
    remote,
    server,
)
from chempane.mechanism_substrate import build_steps
from tests.mechanism_matrix import MATRIX

FAMILIES = {"sn2", "sn1", "e2", "e1", "addition_hx", "fischer_ester", "ester_hydrolysis_base"}


def arrows_of(svg):
    found = re.findall(r'<desc id="chempane-arrows">(.*?)</desc>', svg, re.S)
    assert len(found) <= 1
    return json.loads(found[0])["arrows"] if found else []


def drawn(family, substrates):
    steps = build_steps(family, substrates)
    for step, mols in zip(steps, mechanism_coords.layout_anchored(steps)):
        yield step, mols, mechanism_renderer.render_step_svg(step, mols)


def symbols(mols):
    return {a.GetAtomMapNum(): a.GetSymbol() for m in mols for a in m.GetAtoms() if a.GetAtomMapNum()}


def elements(text):
    """Die Elementsymbole im kurzen Text: „lone pair on O⁻“ → [O], „C–Br bond“ → [C, Br]."""
    return re.findall(r"Cl|Br|[CHNOSI]", text.replace("lone pair on", "").replace("bond", ""))


def test_matrix_covers_every_family():
    assert {family for _, family, *_ in MATRIX} == FAMILIES


@pytest.mark.parametrize("name, family, substrates, _cip", MATRIX, ids=[m[0] for m in MATRIX])
def test_every_arrow_names_where_it_starts_and_ends(name, family, substrates, _cip):
    total = 0
    for step, mols, svg in drawn(family, substrates):
        named, symbol = arrows_of(svg), symbols(mols)
        assert len(named) == len(step.arrows) == svg.count('class="arrow"') == len(mechanism_renderer.geometry_of(svg)["arrows"])
        total += len(named)
        for i, (arrow, entry) in enumerate(zip(step.arrows, named), start=1):
            assert set(entry) == {"id", "from", "to", "detail", "electrons"}
            assert (entry["id"], entry["electrons"]) == (f"arrow{i}", 2)
            source, target = arrow.source, arrow.target
            if source[1] == "lone_pair":
                assert entry["from"].startswith("lone pair on ")
                assert elements(entry["from"]) == [symbol[source[0]]]
            else:
                assert entry["from"].endswith(" bond")
                assert sorted(elements(entry["from"])) == sorted([symbol[source[0]], symbol[source[2]]])
            if target[1] == "bond_to":
                assert entry["to"].endswith(" bond")
                assert sorted(elements(entry["to"])) == sorted([symbol[target[0]], symbol[target[2]]])
                assert "which becomes" in entry["detail"]
            else:
                assert elements(entry["to"]) == [symbol[target[0]]]
            assert entry["detail"].startswith("from ") and " to " in entry["detail"]
            assert entry["from"] in entry["detail"] and entry["to"] in entry["detail"]
    assert total > 0


@pytest.mark.parametrize("family, substrates, step, expected", [
    ("sn2", ["CCBr", "[OH-]"], 0, [
        ("lone pair on O⁻", "C", "from a lone pair on O⁻ (HO⁻) to C (CH₂, bonded to CH₃ and Br)"),
        ("C–Br bond", "Br", "from the C–Br bond (CH₂–Br) to Br (bonded to CH₂)")]),
    ("sn2", ["CI", "[C-]#N"], 0, [
        ("lone pair on C⁻", "C", "from a lone pair on C⁻ (bonded to N) to C (CH₃, bonded to I)"),
        ("C–I bond", "I", "from the C–I bond (CH₃–I) to I (bonded to CH₃)")]),
    ("addition_hx", ["CC=C", "Br"], 0, [
        ("C=C bond", "H", "from the C=C bond (CH₂=CH) to H (bonded to Br)"),
        ("H–Br bond", "Br", "from the H–Br bond to Br (bonded to H)")]),
    ("ester_hydrolysis_base", ["CC(=O)OC", "[OH-]"], 1, [
        ("lone pair on O⁻", "C–O bond", None), ("C–O bond", "O", None)]),
])
def test_wording(family, substrates, step, expected):
    entries = arrows_of(list(drawn(family, substrates))[step][2])
    assert [(e["from"], e["to"]) for e in entries] == [(a, b) for a, b, _ in expected]
    for entry, (_, _, detail) in zip(entries, expected):
        assert detail is None or entry["detail"] == detail


def test_new_double_bond_is_named():
    (step,) = [s for s in drawn("e2", ["CC(C)(C)Br", "CC[O-]"]) if s[0].arrows]
    base, new, leaving = arrows_of(step[2])
    assert (base["from"], base["to"]) == ("lone pair on O⁻", "H")
    assert (new["from"], new["to"]) == ("C–H bond", "C–C bond")
    assert new["detail"].endswith("which becomes C=C")
    assert (leaving["from"], leaving["to"]) == ("C–Br bond", "Br")


def test_a_moving_proton_is_counted_once():
    """„OH₂⁺–H“ läse sich wie drei H am Sauerstoff."""
    steps = list(drawn("sn1", ["CC(C)(C)Cl", "O"]))
    lone, bond = arrows_of(steps[4][2])
    assert lone["detail"] == "from a lone pair on O (H₂O) to H (in OH₂⁺)"
    assert bond["detail"] == "from the O–H bond (in OH₂⁺) to O⁺ (OH₂⁺, bonded to C)"


def test_only_the_block_is_new(monkeypatch):
    with_block = [svg for *_, svg in drawn("fischer_ester", ["CC(=O)O", "CCO"])]
    monkeypatch.setattr(mechanism_arrows, "embed", lambda svg, entries: svg)
    without = [svg for *_, svg in drawn("fischer_ester", ["CC(=O)O", "CCO"])]
    assert [mechanism_arrows.strip(s) for s in with_block] == without
    assert with_block != without
    assert all(s.isascii() for s in with_block), "RDKit deklariert iso-8859-1"


def test_payload_and_hosted_result_keep_the_block():
    local = server.generate_mechanism("sn2", ["CCBr", "[OH-]"])
    hosted = remote.remote_generate_mechanism("sn2", ["CCBr", "[OH-]"])
    for payload in (local, hosted):
        assert [len(arrows_of(s.svg)) for s in payload.steps] == [2, 0, 0]


def test_too_large_a_result_loses_the_block_before_it_is_refused():
    tools = ("generate_mechanism",)
    full = remote._panel_result(remote.remote_generate_mechanism, tools)("fischer_ester", ["CC(=O)O", "CCO"])
    size = remote.result_size(full)
    tight = remote._panel_result(remote.remote_generate_mechanism, tools, max_chars=size - 1)("fischer_ester", ["CC(=O)O", "CCO"])
    assert remote.result_size(tight) < size
    assert "chempane-arrows" not in tight.content[0].text
    assert [s["label"] for s in tight.structured_content["steps"]] == [s["label"] for s in full.structured_content["steps"]]
