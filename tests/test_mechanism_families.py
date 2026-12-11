"""Die Familien jenseits von SN1/SN2/Fischer: HX-Addition, E2, E1, Verseifung (11.12.2026).

Prüfungen, die vom zeichnenden Code unabhängig sind:
- Erhaltung je Schritt: Summenformel und Gesamtladung aller Spezies eines Bildes sind in jedem
  Bild gleich (die neuen Familien tragen jede Spezies durch alle Bilder, auch X⁻ und das
  Lösungsmittel) — gezählt direkt aus den Schritt-SMILES.
- Endprodukt per InChIKey gegen von Hand geschriebene Produkt-SMILES.
- Formalladungen der Zwischenstufen (Carbeniumion +1, tetraedrische Zwischenstufe mit O⁻).
- Grenzen mit Grund.
Pfeile prüft tests/test_mechanism_bookkeeping.py, Geometrie tests/test_mechanism_geometry.py —
beide laufen über tests/mechanism_matrix.py, in der die neuen Familien stehen.

Quellen der erwarteten Produkte:
- [OS-7.7]/[OS-7.8] OpenStax *Organic Chemistry* (McMurry, 2023) 7.7, 7.8: HBr + 2-Methylpropen →
  2-Brom-2-methylpropan über das tertiäre Kation; 2-Methylpropen + HCl gibt nur
  2-Chlor-2-methylpropan; gleich substituierte Enden → Gemisch.
- [OS-11.7]/[OS-11.8]/[OS-11.10] Saytzeff/Zaitsev, E2 mit OH⁻/RO⁻, E1 über das Kation;
  Worked Example 11.3: 1-Chlor-1-methylcyclohexan + KOH → 1-Methylcyclohexen.
- [GB-S05481] IUPAC Gold Book „Saytzeff rule“, [GB-M03707] „Markownikoff rule“,
  [GB-H02830] „Hofmann rule“ (alle aus PAC 1994, 66, 1077).
- [OS-21.6] Verseifung: OH⁻ addiert, Alkoxid tritt aus, Carbonsäure → Carboxylat.
"""

from __future__ import annotations

from collections import Counter

import pytest
from rdkit import Chem

from chempane.mechanism_substrate import (
    UnsupportedSubstrates,
    build_steps,
    competition_notes,
)
from tests.mechanism_matrix import MATRIX

NEUE = ("addition_hx", "e2", "e1", "ester_hydrolysis_base")


def _mol(smi: str) -> Chem.Mol:
    mol = Chem.MolFromSmiles(smi, sanitize=False)  # gezeichnete H bleiben Atome
    assert mol is not None, smi
    Chem.SanitizeMol(mol)
    return mol


def _bilanz(step) -> tuple[Counter, int]:
    """Summenformel (Elemente inkl. aller H) und Gesamtladung eines Bildes."""
    atome: Counter = Counter()
    ladung = 0
    for smi in step.molecules:
        mol = _mol(smi)
        for a in mol.GetAtoms():
            atome[a.GetSymbol()] += 1
            atome["H"] += a.GetTotalNumHs()
        ladung += Chem.GetFormalCharge(mol)
    return atome, ladung


def _keys(step) -> set[str]:
    out = set()
    for smi in step.molecules:
        mol = Chem.RWMol(_mol(smi))
        for a in mol.GetAtoms():
            a.SetAtomMapNum(0)
        plain = Chem.MolFromSmiles(Chem.MolToSmiles(Chem.RemoveHs(mol)))
        out.add(Chem.MolToInchiKey(plain))
    return out


def _key(smiles: str) -> str:
    return Chem.MolToInchiKey(Chem.MolFromSmiles(smiles))


FAELLE = [(cid, rt, subs) for cid, rt, subs, _ in MATRIX if rt in NEUE]


@pytest.mark.parametrize(("cid", "rt", "subs"), FAELLE, ids=[c[0] for c in FAELLE])
def test_summenformel_und_ladung_bleiben_in_jedem_bild(cid, rt, subs):
    steps = build_steps(rt, subs)
    soll = _bilanz(steps[0])
    for step in steps[1:]:
        assert _bilanz(step) == soll, f"{cid}: {steps[0].label} {soll} → {step.label} {_bilanz(step)}"


def test_erhaltungspruefung_wird_rot_wenn_eine_spezies_fehlt():
    """Der Prüfer selbst (einmal rot gesehen): fehlt X⁻ im Produktbild, stimmt die Bilanz nicht."""
    import copy

    steps = copy.deepcopy(build_steps("addition_hx", ["CC=C", "Br"]))
    steps[1].molecules = [m for m in steps[1].molecules if "Br" not in m]
    with pytest.raises(AssertionError):
        soll = _bilanz(steps[0])
        for step in steps[1:]:
            assert _bilanz(step) == soll


@pytest.mark.parametrize(("cid", "rt", "subs"), [c for c in FAELLE if c[1] in ("addition_hx", "e1")],
                         ids=[c[0] for c in FAELLE if c[1] in ("addition_hx", "e1")])
def test_carbeniumion_traegt_plus_eins(cid, rt, subs):
    from chempane.mechanism_substrate import C

    steps = build_steps(rt, subs)
    kation = [s for s in steps if s.label.startswith("Carbocation")]
    assert kation, [s.label for s in steps]
    for smi in kation[0].molecules:
        for a in _mol(smi).GetAtoms():
            if a.GetAtomMapNum() == C:
                assert a.GetFormalCharge() == 1 and a.GetNumRadicalElectrons() == 0, smi
                return
    raise AssertionError("Kation-C fehlt")


# --- Addition von HX an Alkene ------------------------------------------------------


@pytest.mark.parametrize("subs, produkt, nicht", [
    (["CC=C", "Br"], "CC(C)Br", "CCCBr"),                       # [OS-7.8] / [GB-M03707]
    (["CC(C)=C", "Cl"], "CC(C)(C)Cl", "CC(C)CCl"),             # [OS-7.8]
    (["CC(C)=C", "Br"], "CC(C)(C)Br", "CC(C)CBr"),             # [OS-7.7] Abb. 7.8
    (["C=Cc1ccccc1", "Br"], "CC(Br)c1ccccc1", "BrCCc1ccccc1"),  # benzylisches Kation
    (["CC1=CCCCC1", "Cl"], "CC1(Cl)CCCCC1", "CC1CCCCC1Cl"),    # [OS-7.8] 1-Methylcyclohexen
])
def test_hx_addition_folgt_markownikoff(subs, produkt, nicht):
    keys = _keys(build_steps("addition_hx", subs)[-1])
    assert _key(produkt) in keys, keys
    assert _key(nicht) not in keys


def test_hx_addition_zwischenstufe_und_pfeile():
    from chempane.mechanism import CurvedArrow
    from chempane.mechanism_substrate import CB, HB, C, X

    steps = build_steps("addition_hx", ["CC=C", "Br"])
    assert [s.label for s in steps] == [
        "Reactants: the π bond attacks H–X",
        "Carbocation (intermediate): the halide attacks",
        "Product (Markovnikov orientation)",
    ]
    # π-Bindung → H: das H landet am weniger substituierten C (CB), das Kation am anderen (C)
    assert steps[0].arrows == [
        CurvedArrow(source=(CB, "bond_to", C), target=(HB, "atom"), style="full"),
        CurvedArrow(source=(HB, "bond_to", X), target=(X, "atom"), style="full"),
    ]
    assert steps[1].arrows == [CurvedArrow(source=(X, "lone_pair"), target=(C, "atom"), style="full")]
    assert _key("[Br-]") in _keys(steps[1])


def test_hx_addition_neues_stereozentrum_heisst_racemisch():
    assert "racemic" in build_steps("addition_hx", ["CCC=C", "Br"])[-1].label
    assert "racemic" not in build_steps("addition_hx", ["CC=C", "Br"])[-1].label


def test_hx_addition_symmetrisches_alken_ist_erlaubt():
    keys = _keys(build_steps("addition_hx", ["C/C=C/C", "Br"])[-1])
    assert _key("CCC(C)Br") in keys


@pytest.mark.parametrize("subs, grund", [
    (["CCC=CC", "Br"], "mixture"),            # gleich substituiert, verschieden → Gemisch [OS-7.8]
    (["CC(C)C=C", "Br"], "rearrangement"),    # sek. Kation neben tert. C-H → 1,2-H-Verschiebung
    (["CC(C)(C)C=C", "Cl"], "rearrangement"),  # Methylverschiebung
    (["C=CC=C", "Br"], "conjugated"),         # Dien: Allylkation, 1,2/1,4
    (["C=C", "Br"], "primary"),               # Ethen: primäres Kation
    (["CC#C", "Br"], "alkene"),               # Alkin
    (["CC=C", "O"], "hydrogen halide"),       # kein HX
    (["CC=C", "F"], "hydrogen halide"),       # HF nicht
    (["CC=C", "Br", "Cl"], "one hydrogen halide"),
])
def test_hx_addition_grenze_mit_grund(subs, grund):
    with pytest.raises(UnsupportedSubstrates, match=grund):
        build_steps("addition_hx", subs)


def test_hx_addition_hinweise():
    notes = competition_notes("addition_hx", ["CC=C", "Br"])
    assert any("Markovnikov" in n for n in notes), notes
    assert any("peroxide" in n for n in notes), notes  # nur HBr (radikalischer Weg)
    assert not any("peroxide" in n for n in competition_notes("addition_hx", ["CC=C", "Cl"]))


# --- E2 ----------------------------------------------------------------------------


@pytest.mark.parametrize("subs, produkt, nicht", [
    (["CC(Br)CC", "CC[O-]"], "CC=CC", "C=CCC"),                       # Saytzeff [GB-S05481]
    (["CCC(C)(C)Br", "[OH-]"], "CC=C(C)C", "C=C(C)CC"),               # [OS-11.7]
    (["CC1(Cl)CCCCC1", "[K+].[OH-]"], "CC1=CCCCC1", "C=C1CCCCC1"),   # [OS-11.7] Worked Example 11.3
    (["CC(Br)c1ccccc1", "CC[O-]"], "C=Cc1ccccc1", "CCc1ccccc1"),
    (["CC(C)(C)Br", "CC[O-].[Na+]"], "C=C(C)C", "CC(C)(C)OCC"),
])
def test_e2_gibt_das_saytzeff_alken(subs, produkt, nicht):
    keys = _keys(build_steps("e2", subs)[-1])
    assert _key(produkt) in keys, keys
    assert _key(nicht) not in keys


def test_e2_mit_tert_butoxid_nennt_hofmann():
    """Sperrige Base: das weniger substituierte Alken (Hofmann, [GB-H02830]) ist das Hauptprodukt
    und wird gezeichnet; der Hinweis nennt es und das Saytzeff-Alken der kleinen Base."""
    steps = build_steps("e2", ["CC(Br)CC", "CC(C)(C)[O-].[K+]"])
    assert _key("C=CCC") in _keys(steps[-1])
    assert "Hofmann" in steps[-1].label
    notes = competition_notes("e2", ["CC(Br)CC", "CC(C)(C)[O-].[K+]"])
    assert any("Hofmann" in n for n in notes), notes


def test_e2_ein_konzertierter_schritt_mit_drei_pfeilen():
    from chempane.mechanism import CurvedArrow
    from chempane.mechanism_substrate import CB, HB, NU, C, X

    steps = build_steps("e2", ["CC(Br)CC", "CC[O-]"])
    assert len(steps) == 2 and not any(s.is_transition_state for s in steps)
    assert steps[0].arrows == [
        CurvedArrow(source=(NU, "lone_pair"), target=(HB, "atom"), style="full"),
        CurvedArrow(source=(CB, "bond_to", HB), target=(C, "bond_to", CB), style="full"),
        CurvedArrow(source=(C, "bond_to", X), target=(X, "atom"), style="full"),
    ]


def test_e2_h_und_abgangsgruppe_stehen_antiperiplanar():
    """H–Cβ–Cα–X in einer Ebene, H und X auf verschiedenen Seiten der Cβ–Cα-Achse [OS-11.8]."""
    from chempane.mechanism_substrate import CB, HB, C, X

    anker = build_steps("e2", ["CC(Br)CC", "CC[O-]"])[0].anchors[0]
    (cx, cy), (bx, by), (hx, hy), (xx, xy) = anker[C], anker[CB], anker[HB], anker[X]
    seite = lambda px, py: (bx - cx) * (py - cy) - (by - cy) * (px - cx)  # noqa: E731
    assert seite(hx, hy) * seite(xx, xy) < 0


@pytest.mark.parametrize("subs, wort", [
    (["CC(Br)CC", "CC[O-]"], "SN2"),         # sekundär: E2 überwiegt, SN2 konkurriert [OS-11.12]
    (["CCCBr", "CC[O-]"], "SN2"),            # primär + kleine Base: SN2 meist Hauptweg
])
def test_e2_nennt_die_sn2_konkurrenz(subs, wort):
    assert any(wort in n for n in competition_notes("e2", subs))


def test_e2_tertiaer_ohne_sn2_hinweis():
    assert not any("SN2" in n for n in competition_notes("e2", ["CC(C)(C)Br", "CC[O-]"]))


@pytest.mark.parametrize("subs, grund", [
    (["CBr", "[OH-]"], "β-hydrogen"),
    (["CC(C)(C)CBr", "CC[O-]"], "β-hydrogen"),        # Neopentyl: β-C ohne H
    (["CC(Br)CC", "[C-]#N"], "strong base"),
    (["CC(Br)CC", "O"], "strong base"),
    (["CCC(Br)CC", "CC[O-]", "CO"], "no role"),
    (["CCCC(Br)CC", "CC[O-]"], "mixture"),            # Hex-2-en und Hex-3-en, beide disubstituiert
    (["Brc1ccccc1", "[OH-]"], "alkyl halide"),
    (["C[C@@H](Br)[C@@H](C)CC", "CC[O-]"], "E/Z"),    # zwei Stereozentren: E/Z aus anti-Eliminierung
])
def test_e2_grenze_mit_grund(subs, grund):
    with pytest.raises(UnsupportedSubstrates, match=grund):
        build_steps("e2", subs)


# --- E1 ----------------------------------------------------------------------------


@pytest.mark.parametrize("subs, produkt, nicht", [
    (["CCC(C)(C)Br", "O"], "CC=C(C)C", "C=C(C)CC"),                # Saytzeff [OS-11.10]
    (["CCC(C)(C)Br", "CCO"], "CC=C(C)C", "CCOC(C)(C)CC"),
    (["CC(C)(C)Cl", "O"], "C=C(C)C", "CC(C)(C)O"),                  # [OS-11.10] Abb. 11.22
    (["CC1(Br)CCCCC1", "O"], "CC1=CCCCC1", "C=C1CCCCC1"),
    (["CC(Br)c1ccccc1", "O"], "C=Cc1ccccc1", "CC(O)c1ccccc1"),     # sekundär benzylisch [OS-11.12]
])
def test_e1_gibt_das_saytzeff_alken(subs, produkt, nicht):
    keys = _keys(build_steps("e1", subs)[-1])
    assert _key(produkt) in keys, keys
    assert _key(nicht) not in keys


def test_e1_ohne_loesungsmittel_nimmt_wasser():
    steps = build_steps("e1", ["CCC(C)(C)Br"])
    assert _key("[OH3+]") in _keys(steps[-1])


def test_e1_schritte_und_pfeile():
    from chempane.mechanism import CurvedArrow
    from chempane.mechanism_substrate import BASE, CB, HB, C, X

    steps = build_steps("e1", ["CC(C)(C)Cl", "O"])
    assert [s.label for s in steps] == [
        "Reactants: the leaving group departs",
        "Carbocation (intermediate): the solvent removes a β-H",
        "Products",
    ]
    assert steps[0].arrows == [CurvedArrow(source=(C, "bond_to", X), target=(X, "atom"), style="full")]
    assert steps[1].arrows == [
        CurvedArrow(source=(BASE, "lone_pair"), target=(HB, "atom"), style="full"),
        CurvedArrow(source=(CB, "bond_to", HB), target=(C, "bond_to", CB), style="full"),
    ]


def test_e1_nennt_die_sn1_konkurrenz():
    assert any("SN1" in n for n in competition_notes("e1", ["CC(C)(C)Cl", "O"]))


@pytest.mark.parametrize("subs, grund", [
    (["CCCCBr", "O"], "tertiary"),                 # primär
    (["CC(C)Br", "O"], "tertiary"),                # sekundär, nicht benzylisch → e2
    (["C=CC(C)(C)Br", "O"], "allylic"),
    (["CC(C)(C)Br", "[OH-]"], "e2"),               # starke Base → E2
    (["ClC(c1ccccc1)(c1ccccc1)c1ccccc1", "O"], "β-hydrogen"),  # Trityl
    (["CCCC(C)(Br)CC", "O"], "mixture"),           # 3-Methylhex-2-en vs. 3-Methylhex-3-en
])
def test_e1_grenze_mit_grund(subs, grund):
    with pytest.raises(UnsupportedSubstrates, match=grund):
        build_steps("e1", subs)


# --- Basische Esterhydrolyse (Verseifung, B_AC2) ------------------------------------


@pytest.mark.parametrize("subs, produkte", [
    (["CC(=O)OCC", "[OH-]"], ["CC(=O)[O-]", "CCO"]),                         # [OS-21.6]
    (["COC(=O)c1ccccc1", "[Na+].[OH-]"], ["[O-]C(=O)c1ccccc1", "CO"]),
    (["O=COC", "[OH-]"], ["O=C[O-]", "CO"]),
    (["CC(=O)OC(C)C", "[K+].[OH-]"], ["CC(=O)[O-]", "CC(C)O"]),
])
def test_verseifung_gibt_carboxylat_und_alkohol(subs, produkte):
    keys = _keys(build_steps("ester_hydrolysis_base", subs)[-1])
    for p in produkte:
        assert _key(p) in keys, (p, keys)
    assert _key(subs[0]) not in keys


def test_verseifung_schritte_pfeile_und_ladungen():
    from chempane.mechanism import CurvedArrow
    from chempane.mechanism_substrate import (
        C_ACID,
        H_MOVING,
        O_ALCOHOL,
        O_CARBONYL,
        O_HYDROXY,
    )

    steps = build_steps("ester_hydrolysis_base", ["CC(=O)OCC", "[OH-]"])
    assert [s.label for s in steps] == [
        "Reactants: hydroxide adds to the C=O",
        "Tetrahedral intermediate: the alkoxide leaves",
        "Carboxylic acid + alkoxide: proton transfer",
        "Products: carboxylate + alcohol (irreversible)",
    ]
    assert steps[0].arrows == [
        CurvedArrow(source=(O_HYDROXY, "lone_pair"), target=(C_ACID, "atom"), style="full"),
        CurvedArrow(source=(C_ACID, "bond_to", O_CARBONYL), target=(O_CARBONYL, "atom"), style="full"),
    ]
    assert steps[1].arrows == [
        CurvedArrow(source=(O_CARBONYL, "lone_pair"), target=(C_ACID, "bond_to", O_CARBONYL), style="full"),
        CurvedArrow(source=(C_ACID, "bond_to", O_ALCOHOL), target=(O_ALCOHOL, "atom"), style="full"),
    ]
    assert steps[2].arrows == [
        CurvedArrow(source=(O_ALCOHOL, "lone_pair"), target=(H_MOVING, "atom"), style="full"),
        CurvedArrow(source=(H_MOVING, "bond_to", O_HYDROXY), target=(O_HYDROXY, "atom"), style="full"),
    ]
    # Tetraedrisches Intermediat: O⁻ am früheren Carbonyl-O, Kohlenstoff sp³ mit vier Nachbarn
    tetra = Chem.MolFromSmiles(steps[1].molecules[0])
    o2 = next(a for a in tetra.GetAtoms() if a.GetAtomMapNum() == O_CARBONYL)
    c1 = next(a for a in tetra.GetAtoms() if a.GetAtomMapNum() == C_ACID)
    assert o2.GetFormalCharge() == -1 and c1.GetDegree() == 4
    assert all(b.GetBondType() == Chem.BondType.SINGLE for b in c1.GetBonds())


def test_verseifung_hinweise():
    notes = " ".join(competition_notes("ester_hydrolysis_base", ["CC(=O)OCC", "[OH-]"]))
    for wort in ("saponification", "BAC2", "irreversible"):
        assert wort in notes, notes


@pytest.mark.parametrize("subs, grund", [
    (["CC(=O)O", "[OH-]"], "ester"),                    # Säure, kein Ester
    (["O=C1CCCO1", "[OH-]"], "lactone"),
    (["CC(=O)OCC", "CC[O-]"], "hydroxide"),             # Umesterung, nicht gezeichnet
    (["CC(=O)OCC", "O"], "hydroxide"),                  # neutrales Wasser
    (["CC(=O)OCC", "CCOC(C)=O", "[OH-]"], "one ester"),
    (["CCOC(=O)CC(=O)OCC", "[OH-]"], "one ester"),
    (["CC(=O)Oc1ccccc1", "[OH-]"], "alkyl ester"),      # Phenylester
    (["OC(=O)CC(=O)OC", "[OH-]"], "carboxylic acid"),   # freie Säure im Substrat
    (["CC(=O)OCC", "[OH-]", "CO"], "no role"),
])
def test_verseifung_grenze_mit_grund(subs, grund):
    with pytest.raises(UnsupportedSubstrates, match=grund):
        build_steps("ester_hydrolysis_base", subs)


# ── Bredt-Regel: keine Doppelbindung am Brückenkopf kleiner verbrückter Ringe ──


@pytest.mark.parametrize("rt, subs", [
    ("e2", ["BrC12CC3CC(CC(C3)C1)C2", "[OH-]"]),   # 1-Bromadamantan: jedes β-C liegt im Käfig
    ("e1", ["BrC12CC3CC(CC(C3)C1)C2", "O"]),
])
def test_eliminierung_am_brueckenkopf_wird_mit_grund_abgelehnt(rt, subs):
    with pytest.raises(UnsupportedSubstrates, match="bridgehead"):
        build_steps(rt, subs)


def test_e2_neben_dem_brueckenkopf_nimmt_das_erlaubte_alken():
    """2-Brom-2-methylnorbornan: der Brückenkopf scheidet als β-C aus, CH₂ und CH₃ bleiben."""
    steps = build_steps("e2", ["BrC1(C)CC2CCC1C2", "[OH-]"])
    produkte = {Chem.MolToSmiles(Chem.MolFromSmiles(_ohne_maps(s))) for s in steps[-1].molecules}
    assert Chem.MolToSmiles(Chem.MolFromSmiles("CC1=CC2CCC1C2")) in produkte


def _ohne_maps(smiles: str) -> str:
    mol = Chem.MolFromSmiles(smiles)
    for atom in mol.GetAtoms():
        atom.SetAtomMapNum(0)
    return Chem.MolToSmiles(Chem.RemoveHs(mol))
