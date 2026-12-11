"""Newman-Projektion: Chemie gegen ein unabhängiges Orakel.

Die Reihenfolge der Substituenten kommt im Code aus dem Chiralitätstag. Geprüft
wird sie hier nicht mit diesem Code, sondern gegen eine 3D-Einbettung (RDKit
ETKDG): Der Konformer wird um die Bindung auf den gezeichneten Bezugswinkel
gedreht, dann muss jeder Diederwinkel zwischen einem vorderen und einem
hinteren Substituenten zu dem passen, den die Zeichnung zeigt — gelesen aus
den Endpunkten der gezeichneten Bindungen (`drawn_positions`, dieselbe
Geometrie wie das SVG). Ein Spiegelbild im Zeichner fällt so auf.

Gleiche Etiketten (H/H an einer CH2-Gruppe) sind in der Zeichnung nicht zu
unterscheiden; verglichen werden deshalb je Etikettenpaar die Winkelmengen.
"""

from __future__ import annotations

import math
from collections import defaultdict
from itertools import permutations

import pytest
from rdkit import Chem
from rdkit.Chem import AllChem, rdCIPLabeler
from rdkit.Chem import rdMolTransforms as T

from chempane.newman import (
    drawn_positions,
    label_boxes,
    main_chain,
    newman_bonds,
    newman_note,
    newman_projection,
    newman_svg,
)

MESO_DIBROMO = "C[C@@H](Br)[C@H](C)Br"  # (2R,3S) = meso
RR_DIBROMO = "C[C@@H](Br)[C@@H](C)Br"
SS_DIBROMO = "C[C@H](Br)[C@H](C)Br"
BROMOBUTANOL_2R3S = "C[C@@H](O)[C@H](C)Br"
L_ISOLEUCINE = "CC[C@H](C)[C@H](N)C(=O)O"  # (2S,3S)
R_2_CHLOROBUTANE = "CC[C@@H](C)Cl"

# Toleranz: ETKDG + Kraftfeld-freie Einbettung weicht von 120° ab; das
# Versatzmaß der verdeckten Stellung (16°) liegt darunter.
TOL = 30.0


def _cip(smiles: str) -> dict[int, str]:
    m = Chem.MolFromSmiles(smiles)
    rdCIPLabeler.AssignCIPLabels(m)
    return {a.GetIdx(): a.GetProp("_CIPCode") for a in m.GetAtoms() if a.HasProp("_CIPCode")}


def test_testmolekuele_tragen_die_genannte_konfiguration():
    assert sorted(_cip(MESO_DIBROMO).values()) == ["R", "S"]
    assert set(_cip(RR_DIBROMO).values()) == {"R"}
    assert set(_cip(SS_DIBROMO).values()) == {"S"}
    assert _cip(BROMOBUTANOL_2R3S) == {1: "R", 3: "S"}  # Atom 1 trägt OH
    assert set(_cip(L_ISOLEUCINE).values()) == {"S"}


def _drawn_angle(x: float, y: float) -> float:
    return math.degrees(math.atan2(x, -y))  # im Uhrzeigersinn von oben


def _wrap(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


def _oracle_mismatches(smiles: str, bond: str, dihedral: int, seed: int) -> list[str]:
    mol = Chem.MolFromSmiles(smiles)
    p = newman_projection(mol, bond, dihedral)
    mh = Chem.AddHs(mol)  # gleiche Atomindizes wie im Projektionscode
    assert AllChem.EmbedMolecule(mh, randomSeed=seed) == 0
    conf = mh.GetConformer()
    T.SetDihedralDeg(conf, p.front[0][0], p.front_index, p.rear_index, p.rear[0][0], p.dihedral)
    pos = drawn_positions(p)
    drawn, real = defaultdict(list), defaultdict(list)
    for a, la, _ in p.front:
        for b, lb, _ in p.rear:
            d2 = _wrap(_drawn_angle(*pos[b]) - _drawn_angle(*pos[a]))
            d3 = T.GetDihedralDeg(conf, a, p.front_index, p.rear_index, b)
            drawn[la, lb].append(d2)
            real[la, lb].append(d3)
    bad = []
    for key in drawn:
        # Gleiche Etiketten sind vertauschbar: irgendeine Zuordnung muss passen.
        if not any(
            all(_agree(d2, d3) for d2, d3 in zip(drawn[key], perm))
            for perm in permutations(real[key])
        ):
            bad.append(f"{key}: drawn {drawn[key]}, 3D {[round(d) for d in real[key]]}")
    return bad


def _agree(d2: float, d3: float) -> bool:
    """Gleiche Größe (Toleranz) und, wo es eins gibt, gleiches Vorzeichen."""
    if abs(_wrap(d2 - d3)) > TOL:
        return False
    signed = TOL < abs(d3) < 180 - TOL
    return not signed or math.copysign(1, d2) == math.copysign(1, d3)


@pytest.mark.parametrize(
    "smiles,bond",
    [
        (MESO_DIBROMO, "C2-C3"),
        (RR_DIBROMO, "C2-C3"),
        (SS_DIBROMO, "C2-C3"),
        (BROMOBUTANOL_2R3S, "C2-C3"),
        (L_ISOLEUCINE, "C2-C3"),
        (L_ISOLEUCINE, "C3-C4"),
        (R_2_CHLOROBUTANE, "C2-C3"),
        (R_2_CHLOROBUTANE, "C1-C2"),
    ],
)
@pytest.mark.parametrize("dihedral", [40, -100, 170])
def test_reihenfolge_stimmt_mit_der_3d_einbettung(smiles, bond, dihedral):
    """Vorzeichen und Größe jedes gezeichneten Diederwinkels wie im ETKDG-Konformer."""
    for seed in (7, 42):
        assert _oracle_mismatches(smiles, bond, dihedral, seed) == [], (smiles, bond, dihedral, seed)


def _eclipsed_pairs(smiles: str, dihedral: int) -> set[frozenset]:
    """Etikettenpaare, die bei `dihedral` genau hintereinander stehen."""
    p = newman_projection(Chem.MolFromSmiles(smiles), "C2-C3", dihedral)
    pairs = set()
    for _, lf, af in p.front:
        for _, lr, ar in p.rear:
            if abs(_wrap(af - ar)) < 1e-6:
                pairs.add((lf, lr))
    return pairs


def test_meso_hat_eine_verdeckte_stellung_mit_gleichen_paaren():
    hits = [d for d in (0, 120, -120) if _eclipsed_pairs(MESO_DIBROMO, d) == {("Br", "Br"), ("CH3", "CH3"), ("H", "H")}]
    assert hits == [0]


def test_rr_hat_keine_verdeckte_stellung_mit_gleichen_paaren():
    for d in (0, 120, -120):
        assert _eclipsed_pairs(RR_DIBROMO, d) != {("Br", "Br"), ("CH3", "CH3"), ("H", "H")}, d


@pytest.mark.parametrize(
    "dihedral,name,staggered,eclipsed",
    [
        (180, "antiperiplanar (anti)", True, False),
        (60, "synclinal (gauche)", True, False),
        (-60, "synclinal (gauche)", True, False),
        (120, "anticlinal (eclipsed)", False, True),
        (0, "synperiplanar (eclipsed)", False, True),
        (45, "", False, False),
    ],
)
def test_butan_konformationsnamen(dihedral, name, staggered, eclipsed):
    p = newman_projection(Chem.MolFromSmiles("CCCC"), "C2-C3", dihedral)
    assert (p.conformation, p.staggered, p.eclipsed) == (name, staggered, eclipsed)
    assert p.dihedral == dihedral
    assert p.front[0][1] == p.rear[0][1] == "CH3"


def test_butan_bezugsmethyle_stehen_wie_der_winkel():
    for dihedral, expected in ((180, 180), (60, 60), (0, 0)):
        p = newman_projection(Chem.MolFromSmiles("CCCC"), "C2-C3", dihedral)
        pos = drawn_positions(p)
        front = _drawn_angle(*pos[p.front[0][0]])
        rear = _drawn_angle(*pos[p.rear[0][0]])
        # 0° zeichnet die hintere Bindung leicht versetzt — nur die Zeichnung.
        assert abs(_wrap(rear - front - expected)) <= 18


def test_standardwinkel_und_standardbindung():
    butane = newman_projection(Chem.MolFromSmiles("CCCC"))
    assert (butane.bond, butane.dihedral, butane.conformation) == ("C2-C3", 180, "antiperiplanar (anti)")
    ethane = newman_projection(Chem.MolFromSmiles("CC"))
    assert (ethane.bond, ethane.dihedral, ethane.conformation, ethane.staggered) == ("C1-C2", 60, "", True)
    assert newman_projection(Chem.MolFromSmiles("CC(C)CC")).bond == "C2-C3"
    assert newman_projection(Chem.MolFromSmiles("CCCCCC")).bond == "C3-C4"


def test_lokanten_nach_der_kleinsten_regel():
    # 3-Brombutan-2-ol: C2 trägt die OH-Gruppe (Hauptgruppe zuerst).
    p = newman_projection(Chem.MolFromSmiles(BROMOBUTANOL_2R3S))
    assert p.front_locant == 2 and "OH" in [lab for _, lab, _ in p.front]
    assert "Br" in [lab for _, lab, _ in p.rear]
    # 2-Methylbutan: C2 trägt die Methylgruppe, nicht C3.
    mol = Chem.AddHs(Chem.MolFromSmiles("CCC(C)C"))
    chain = main_chain(mol)
    assert mol.GetAtomWithIdx(chain[1]).GetDegree() == 4
    assert sum(n.GetAtomicNum() == 6 for n in mol.GetAtomWithIdx(chain[1]).GetNeighbors()) == 3


def test_bindungen_und_fehlertext():
    assert newman_bonds(Chem.MolFromSmiles("CCCC")) == ["C1-C2", "C2-C3", "C3-C4"]
    assert newman_bonds(Chem.MolFromSmiles("c1ccccc1")) == []
    assert newman_bonds(Chem.MolFromSmiles("C=CC=C")) == []
    assert newman_bonds(Chem.MolFromSmiles("CO")) == []  # C–O bewusst nicht
    for spelled in ("2-3", "C2-C3", "c3–c2", " 2 - 3 "):
        assert newman_projection(Chem.MolFromSmiles("CCCC"), spelled).bond == "C2-C3"
    with pytest.raises(ValueError, match=r"Available bonds: C1-C2, C2-C3, C3-C4"):
        newman_projection(Chem.MolFromSmiles("CCCC"), "C1-C3")


def test_offene_konfiguration_wird_gemeldet():
    p = newman_projection(Chem.MolFromSmiles("CC(Br)C(C)Br"))
    assert p.front_unspecified and p.rear_unspecified
    assert "configuration at C2 open" in newman_note(p)
    q = newman_projection(Chem.MolFromSmiles(RR_DIBROMO))
    assert not q.front_unspecified and not q.rear_unspecified
    # CH2 und CH3 sind keine offenen Zentren.
    assert not newman_projection(Chem.MolFromSmiles("CCCC")).front_unspecified


def test_svg_kreis_etiketten_strichstaerke():
    from chempane.svg_renderer import BOND_LINE_WIDTH

    svg = newman_svg(newman_projection(Chem.MolFromSmiles("CCC(C)C")))
    assert svg.count(" A ") == 2  # Kreis aus zwei Bögen, als path (Dunkelmodus)
    assert svg.count(f"stroke-width:{BOND_LINE_WIDTH}px") == 7  # Kreis + sechs Bindungen
    assert "font-size='11'>3</tspan>" in svg  # CH₃ mit tiefgestellter 3
    assert "view along C2–C3" in svg
    # Sechs Bindungen: drei vorn, drei hinten.
    assert svg.count("<path d='M ") - 1 == 6


def test_etiketten_fallback_verliert_keinen_substituenten():
    p = newman_projection(Chem.MolFromSmiles("CCCC(C)(c1ccccc1)C(C)CCCCC"), "")
    labels = [lab for _, lab, _ in p.front + p.rear]
    assert all(labels)
    assert len(labels) == 6


def test_verdeckt_hintere_bindungen_sichtbar_versetzt():
    """Bei 0° liegen die hinteren Bindungen neben den vorderen, der Winkel bleibt exakt."""
    p = newman_projection(Chem.MolFromSmiles("CCCC"), "C2-C3", 0)
    pos = drawn_positions(p)
    assert p.dihedral == 0
    for idx, _, _ in p.rear:
        gaps = [abs(_wrap(_drawn_angle(*pos[idx]) - _drawn_angle(*pos[f]))) for f, _, _ in p.front]
        assert 8 <= min(gaps) <= 20


@pytest.mark.parametrize(
    "smiles", ["CCCC", MESO_DIBROMO, RR_DIBROMO, BROMOBUTANOL_2R3S, "CC(C)CC", L_ISOLEUCINE]
)
@pytest.mark.parametrize("dihedral", [0, 120, 240, 60, 180])
def test_etiketten_ueberdecken_sich_nicht(smiles, dihedral):
    """Auch verdeckt stehen vorderes und hinteres Etikett lesbar nebeneinander."""
    boxes = label_boxes(newman_projection(Chem.MolFromSmiles(smiles), "C2-C3", dihedral))
    assert len(boxes) == 6
    for i, (la, ax0, ay0, ax1, ay1) in enumerate(boxes):
        for lb, bx0, by0, bx1, by1 in boxes[i + 1 :]:
            overlap = min(ax1, bx1) > max(ax0, bx0) and min(ay1, by1) > max(ay0, by0)
            assert not overlap, (smiles, dihedral, la, lb)


# --- Bezug nach CIP, Hauptgruppe, Serverweg -----------------------------------


@pytest.mark.parametrize(
    "smiles,bond,front,rear",
    [
        ("ClCCCl", "", "Cl", "Cl"),
        ("BrCCC", "1-2", "Br", "CH3"),
        ("OCCBr", "", "OH", "Br"),
    ],
)
def test_ohne_weiterlaufende_kette_bezieht_sich_der_winkel_auf_cip(smiles, bond, front, rear):
    """Kein Kettenrest am Atom: Bezug ist der Substituent höchster CIP-Priorität."""
    p = newman_projection(Chem.MolFromSmiles(smiles), bond)
    assert (p.front[0][1], p.rear[0][1]) == (front, rear)
    assert (p.dihedral, p.conformation) == (180, "antiperiplanar (anti)")


def test_hauptgruppe_alkohol_vor_amin():
    # 3-Aminobutan-2-ol: das Suffix (-ol) bekommt den kleinsten Lokanten, nicht das Präfix amino.
    p = newman_projection(Chem.MolFromSmiles("CC(N)C(C)O"))
    assert "OH" in [lab for _, lab, _ in p.front]
    assert "NH2" in [lab for _, lab, _ in p.rear]


@pytest.fixture
def server():
    from chempane import server as srv

    return srv


def test_server_meso_und_rr_ueber_generate_molecule(server):
    def pairs(smiles):
        n = server.generate_molecule(smiles, view="newman", newman_dihedral=0).newman
        return {
            (f.label, r.label)
            for f in n.front.substituents
            for r in n.rear.substituents
            if abs(_wrap(f.angle - r.angle)) < 1e-6
        }

    assert pairs(MESO_DIBROMO) == {("Br", "Br"), ("CH3", "CH3"), ("H", "H")}
    assert pairs(RR_DIBROMO) != {("Br", "Br"), ("CH3", "CH3"), ("H", "H")}


def test_server_bindung_allein_meint_newman(server):
    payload = server.generate_molecule("CCCC", newman_bond="C1-C2")
    assert payload.initialView == "newman"
    assert payload.newman.bond == "C1-C2"
    assert "<svg" in payload.viewSvg
    assert payload.files == {}  # Zusatzansicht: keine Dateien


def test_server_fehler(server):
    with pytest.raises(ValueError, match="belong to view='newman'"):
        server.generate_molecule("CCCC", view="all_h", newman_dihedral=60)
    with pytest.raises(ValueError, match="Available bonds: C1-C2, C2-C3, C3-C4"):
        server.generate_molecule("CCCC", view="newman", newman_bond="2-4")
    with pytest.raises(ValueError, match="no bond for a Newman projection"):
        server.generate_molecule("c1ccccc1", view="newman")


def test_server_bietet_newman_nur_wo_es_passt(server):
    assert "newman" in server.generate_molecule("CCCC", view="all_h").views
    assert "newman" not in server.generate_molecule("c1ccccc1", view="all_h").views


def test_kaputtes_newman_kostet_nur_den_newman_knopf(server, monkeypatch):
    def boom(_mol):
        raise RuntimeError("kaputt")

    monkeypatch.setattr("chempane.newman.newman_bonds", boom)
    payload = server.generate_molecule("OC[C@H]1O[C@@H](O)[C@H](O)[C@@H](O)[C@@H]1O", view="all_h")
    assert "haworth" in payload.views and "chair" in payload.views
    assert "newman" not in payload.views
