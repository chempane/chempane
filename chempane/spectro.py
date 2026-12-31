"""Erwartete Spektrenmerkmale aus der Struktur — IR-Banden und ¹H-Signale.

Bewusst deterministisch und damit ehrlich begrenzt:

* **IR-Banden** kommen aus einer kuratierten Tabelle, die über SMARTS an die
  Struktur gebunden wird. Es gibt dafür keine Bibliothek (Stand 08/2026), und
  eine Vorhersage aus erster Hand wäre Quantenchemie, nicht ein Tool.
* **¹H-Signale** zählt RDKit über die topologische Äquivalenz der Protonen.
  Das liefert Signalzahl und Integralverhältnis — genau das, was Klausuren
  fragen. Verschiebungen in ppm liefert es NICHT; die kämen nur aus einem
  ML-Modell und wären geraten.

Die Grenze der Äquivalenzzählung (diastereotope Protonen) steht in der
Rückgabe, nicht nur hier — ein Ergebnis, das genauer wirkt als es ist, ist
schlimmer als eines mit Fussnote.
"""

from __future__ import annotations

from rdkit import Chem

# Wellenzahlbereich, in dem IR-Spektren aufgenommen werden.
IR_MIN = 400
IR_MAX = 4000

# Kuratierte Bandentabelle. Sortiert wird nach Lage; die Reihenfolge entscheidet
# nur bei Gleichstand.
# Jede Zeile: SMARTS, Gruppenname, Bereich, Intensität, Bandenform, Hinweis.
# Die Bereiche folgen den gängigen Lehrbuchtabellen (Hesse/Meier/Zeeh).
# Ester: Carbonyl-C ohne Stickstoff (sonst Carbamat), Alkoxy-C kein Carbonyl
# (sonst Anhydrid) — beide meldeten vorher eine Estergruppe, die es nicht gibt.
_ESTER = "[CX3;!$(C-[#7])](=O)[OX2][#6;!$([CX3]=O)]"

# Uracil-Ring (auch in Xanthinen): RDKit nimmt ihn als aromatisch wahr, seine
# Carbonyl-C sind also `c` und treffen das aliphatische [CX3] der Amid-Zeile nie.
# Bandenlagen als Hüllkurve gemessener Werte, auf 5 cm⁻¹ gerundet:
# * Hanes et al., J. Chem. Phys. 158 (2023), doi:10.1063/5.0135412, Tabelle I,
#   in CH3CN, zugeordnet als symmetrische/asymmetrische C=O-Streckschwingung:
#   Koffein 1707/1663, Paraxanthin 1719/1672, Theophyllin 1710/1666.
# * NIST WebBook, KBr, aus den JCAMP-Daten abgelesen: Uracil (1,2 mg)
#   1714 und 1734 / 1645 und 1661, beide aufgespalten; Thymin 1729/1671.
# * Festes Koffein 1699/1659 (doi:10.3390/pharmaceutics13111836, Tabelle 6; die
#   Arbeit ordnet 1699 abweichend C=N zu, hier zählt nur die Lage).
_URACIL_RING = "O=c1[nX3]c(=O)[nX3]cc1"

_IR_TABLE: list[dict] = [
    {
        "smarts": "[CX3](=O)[OX2H1]",
        "group": "O–H (carboxylic acid)",
        "low": 2500,
        "high": 3300,
        "intensity": "medium",
        "shape": "very broad",
        "hint": "The broadest band in the spectrum — it swallows the C–H region.",
    },
    {
        "smarts": "[CX3](=O)[OX2H1]",
        "group": "C=O (carboxylic acid)",
        "low": 1700,
        "high": 1725,
        "intensity": "strong",
        "shape": "sharp",
        "hint": "Together with the broad O–H this pair identifies the acid.",
    },
    {
        "smarts": "[OX2H][CX4]",
        "group": "O–H (alcohol)",
        "low": 3200,
        "high": 3600,
        "intensity": "strong",
        "shape": "broad",
        "hint": "Broad because of hydrogen bonding; sharp when measured dilute.",
    },
    {
        "smarts": "[OX2H]c",
        "group": "O–H (phenol)",
        "low": 3200,
        "high": 3600,
        "intensity": "strong",
        "shape": "broad",
        "hint": "",
    },
    {
        "smarts": "[NX3;H2][CX4,c]",
        "group": "N–H (primary amine)",
        "low": 3300,
        "high": 3500,
        "intensity": "medium",
        "shape": "two bands",
        "hint": "Two bands — symmetric and antisymmetric. One band means secondary.",
    },
    {
        "smarts": "[NX3;H1;!$(N[CX3]=[O,S,N]);!$(NS(=O)=O)]([#6])[#6]",
        "group": "N–H (secondary amine)",
        "low": 3300,
        "high": 3500,
        "intensity": "weak",
        "shape": "single band",
        "hint": "",
    },
    {
        "smarts": "[CX3](=[OX1])[NX3]",
        "group": "C=O (amide, band I)",
        "low": 1630,
        "high": 1690,
        "intensity": "strong",
        "shape": "sharp",
        "hint": "Lowest of all carbonyls — the nitrogen lone pair weakens the C=O.",
    },
    {
        "smarts": "[NX3;H1,H2][CX3]=[OX1]",
        "group": "N–H (amide)",
        "low": 3100,
        "high": 3500,
        "intensity": "medium",
        "shape": "broad",
        "hint": "",
    },
    {
        "smarts": "[CX3H1](=O)[#6]",
        "group": "C=O (aldehyde)",
        "low": 1720,
        "high": 1740,
        "intensity": "strong",
        "shape": "sharp",
        "hint": "Look for the two weak C–H bands near 2720 and 2820 to confirm.",
    },
    {
        "smarts": "[CX3H1](=O)[#6]",
        "group": "C–H (aldehyde)",
        "low": 2700,
        "high": 2850,
        "intensity": "weak",
        "shape": "two bands",
        "hint": "The Fermi doublet — the only proof of an aldehyde vs. a ketone.",
    },
    {
        "smarts": "[CX3](=O)([#6])[#6]",
        "group": "C=O (ketone)",
        "low": 1705,
        "high": 1725,
        "intensity": "strong",
        "shape": "sharp",
        "hint": "",
    },
    {
        "smarts": _ESTER,
        "group": "C=O (ester)",
        "low": 1735,
        "high": 1750,
        "intensity": "strong",
        "shape": "sharp",
        "hint": "Higher than a ketone — the ester oxygen pulls electron density.",
    },
    {
        "smarts": _ESTER,
        "group": "C–O (ester)",
        "low": 1000,
        "high": 1300,
        "intensity": "strong",
        "shape": "two bands",
        "hint": "",
    },
    {
        "smarts": "[CX3](=O)[Cl,Br,I,F]",
        "group": "C=O (acid halide)",
        "low": 1785,
        "high": 1815,
        "intensity": "strong",
        "shape": "sharp",
        "hint": "The highest carbonyl there is.",
    },
    {
        "smarts": "[CX3](=O)[OX2][CX3]=O",
        "group": "C=O (anhydride)",
        "low": 1740,
        "high": 1830,
        "intensity": "strong",
        "shape": "two bands",
        "hint": "Two carbonyl bands — coupling of the two C=O groups.",
    },
    {
        "smarts": "[NX1]#[CX2]",
        "group": "C≡N (nitrile)",
        "low": 2220,
        "high": 2260,
        "intensity": "medium",
        "shape": "sharp",
        "hint": "Almost nothing else absorbs here — a lonely, telling band.",
    },
    {
        "smarts": "[CX2]#[CX2]",
        "group": "C≡C (alkyne)",
        "low": 2100,
        "high": 2260,
        "intensity": "weak",
        "shape": "sharp",
        "hint": "Weak, and absent in a symmetric alkyne.",
    },
    {
        "smarts": "[CX2;H1]#[CX2]",
        "group": "C–H (terminal alkyne)",
        "low": 3260,
        "high": 3330,
        "intensity": "strong",
        "shape": "sharp",
        "hint": "Sharp — that is what separates it from a broad O–H.",
    },
    {
        "smarts": "[CX3]=[CX3]",
        "group": "C=C (alkene)",
        "low": 1620,
        "high": 1680,
        "intensity": "weak",
        "shape": "sharp",
        "hint": "",
    },
    {
        "smarts": "[CX3;H1,H2]=[CX3]",
        "group": "C–H (alkene)",
        "low": 3000,
        "high": 3100,
        "intensity": "medium",
        "shape": "sharp",
        "hint": "Above 3000 — that is the line between sp² and sp³ C–H.",
    },
    {
        "smarts": "c1ccccc1",
        "group": "C=C (aromatic ring)",
        "low": 1450,
        # NIST WebBook, Coblentz 6051 (Benzophenon, CCl₄) 1602,
        # 10194 (Zimtaldehyd, rein flüssig) 1610,9 neben 1630.
        # Auf 5 nach außen gerundet. Gekoppelte Moden sind möglich.
        "high": 1615,
        "intensity": "medium",
        "shape": "several bands",
        "hint": "Usually two to four bands. Ring and side-chain vibrations can overlap.",
    },
    {
        "smarts": "c[H]",
        "group": "C–H (aromatic)",
        "low": 3000,
        "high": 3100,
        "intensity": "medium",
        "shape": "sharp",
        "hint": "",
    },
    {
        "smarts": "[$([NX3](=O)(=O)[#6]),$([NX3+](=O)([O-])[#6])]",
        "group": "N=O (nitro, antisymmetric)",
        "low": 1500,
        "high": 1560,
        "intensity": "strong",
        "shape": "sharp",
        "hint": "Nitro always shows a pair — this one and the band near 1350.",
    },
    {
        "smarts": "[$([NX3](=O)(=O)[#6]),$([NX3+](=O)([O-])[#6])]",
        "group": "N=O (nitro, symmetric)",
        "low": 1345,
        "high": 1385,
        "intensity": "strong",
        "shape": "sharp",
        "hint": "",
    },
    {
        "smarts": "[CX4;H1,H2,H3]",
        "group": "C–H (alkane, sp³)",
        "low": 2850,
        "high": 3000,
        # Lehrbuchtabellen: „strong“ oder „medium or strong“ (UCLA WebSpectra).
        # NIST WebBook, C–H geteilt durch die stärkste Bande des Spektrums:
        # Ethylacetat (Gas, drei Spektren) 0,17–0,18, Butylacetat (Gas) 0,29–0,37,
        # Ethanol 0,65–0,92, Hexan, Decan, Cyclohexan 1,00. Die Zahl der C–H
        # allein erklärt das nicht, deshalb keine Regel je Molekül.
        "intensity": "medium to strong",
        "shape": "sharp",
        "hint": (
            "Below 3000 — present in almost every organic compound. The strongest band in "
            "alkanes, but it can be small next to polar groups, as in ethyl acetate."
        ),
    },
    {
        # Beide Nachbarn ausdrücklich keine Carbonyl-Kohlenstoffe: Ein Ester
        # enthält formal ein C–O–C, ist aber kein Ether — die Bande separat zu
        # melden würde eine Gruppe vortäuschen, die nicht da ist.
        "smarts": "[#6;!$([CX3]=[OX1])][OX2][#6;!$([CX3]=[OX1])]",
        "group": "C–O (ether)",
        "low": 1050,
        "high": 1150,
        "intensity": "strong",
        "shape": "sharp",
        "hint": "",
    },
    {
        "smarts": "[SX2H]",
        "group": "S–H (thiol)",
        "low": 2550,
        "high": 2600,
        "intensity": "weak",
        "shape": "sharp",
        "hint": "Weak, but nothing else sits there.",
    },
]

# H1 zählt auch gebundenes Deuterium und Tritium. Deren Streckschwingung
# gehört nicht in den Bereich für N–H.
_RING_NH = "[nH+0;!$(n[2#1,3#1])]"

# C6–N1–C2–N3–C4–C5. Nummerierung und Methylierung von 1X, 7X und PX:
# Mol. Biol. Evol. 38 (2021), Abb. 1, PMC8233510. Nur Strukturbeleg,
# keine Zuordnung einer gemessenen IR-Lage. C8-Oxo (Harnsäure) ausnehmen.
_XANTHINE_N3H = Chem.MolFromSmarts(f"O=c1[nX3]c(=O){_RING_NH}c2n[c;!$(c=O)]nc12")

# Ohne Struktur kommen spezifische Ringgerüste erst nach allgemeinen Gruppen.
_RING_BANDS = [
    {
        "smarts": _URACIL_RING,
        "group": "C=O (uracil / xanthine ring, upper band)",
        "low": 1695,
        "high": 1735,
        "intensity": "strong",
        "shape": "sharp",
        "hint": (
            "The two ring C=O groups couple and give a pair — this one and the band near 1660. "
            "Both ranges already include conjugation. Do not shift them again."
        ),
    },
    {
        "smarts": _URACIL_RING,
        "group": "C=O (uracil / xanthine ring, lower band)",
        "low": 1645,
        "high": 1675,
        "intensity": "strong",
        "shape": "sharp",
        "hint": "",
    },
    # Imidazol, fest: breite NH···N-Absorption mit Feinstruktur
    # (doi:10.1016/0022-2860(80)85114-3). NIST WebBook, Coblentz 06436,
    # Split Mull: Transmissionsminima u. a. 2616, 2707, 2788 und 3020.
    # Theophyllin N7–H 3120 (El-Habeeb & Refat, Bull. Chem. Soc. Ethiop.,
    # 2024, S. 728, AJOL 266835). Gemeinsamer Bereich nach außen gerundet.
    {
        "smarts": _RING_NH + "1c[nX2+0]cc1",
        "group": "N–H (imidazole ring)",
        "low": 2600, "high": 3150, "intensity": "variable", "shape": "broad",
        "hint": (
            "Hydrogen bonding in solids can broaden this stretch across the C–H region. "
            "For example, theophylline shows an N7–H band near 3120 cm⁻¹."
        ),
    },
    # Theobromin: NH zwischen beiden Carbonylgruppen des Xanthins.
    # FTIR-ATR 3114 und 3150 (PMC8401494, Abb. 2 und Begleittext).
    {
        "smarts": f"O=c1{_RING_NH}c(=O)[nX3]c2n[c;!$(c=O)]nc12",
        "group": "N–H (xanthine imide)",
        "low": 3110, "high": 3150, "intensity": "variable", "shape": "variable",
        "hint": "This N–H lies between the two carbonyl groups. Its stretch may split.",
    },
    # Pyrrol flüssig 3400 (JACS 64, 1942, S. 1544), Indol 3401
    # (PMC8246705, Abb. 8), verdünnt in CCl4 3491 (S1386142503002063).
    {
        # Kein makrocyclisches N (Porphin) oder α-Acylpyrrol.
        "smarts": f"[$({_RING_NH});R1;!$(ncC=O)]1cccc1",
        "group": "N–H (pyrrole ring)",
        "low": 3400, "high": 3500, "intensity": "variable", "shape": "variable",
        "hint": "Hydrogen bonding shifts this band lower and can broaden it.",
    },
    # Uracil N1H/N3H 3106/3000 (10 K), Thymin 3024 (300 K, überlagert).
    # Kristalline Proben, doi:10.1016/j.saa.2003.12.006, Abb. 2, 3 und 5.
    # Keine Übertragung auf die anellierten Xanthine.
    {
        "smarts": f"O=c1{_RING_NH}c(=O){_RING_NH}[cR1][cR1]1",
        "group": "N–H (uracil / thymine ring)",
        "low": 3000, "high": 3110, "intensity": "variable", "shape": "broad",
        "hint": "In crystals the two hydrogen-bonded N–H stretches can overlap.",
    },
    # Pyrazol, NIST WebBook Coblentz 06435, 5 % in CCl4. Eigene Zuordnung:
    # assoziiert u. a. 2908/3002/3180 (C–H überlagert), frei 3488.
    # Indazol 3410 in KBr, Bull. Chem. Technol. Bosnia Herzegovina 43 (2014), S. 17.
    {
        "smarts": _RING_NH + "1[nX2+0]ccc1",
        "group": "N–H (pyrazole ring)",
        "low": 2900, "high": 3490, "intensity": "variable", "shape": "variable",
        "hint": "The range spans free and hydrogen-bonded N–H. The latter can overlap C–H.",
    },
    # 1H-1,2,4-Triazol, ATR, assoziiertes NH, doi:10.1039/C0JM04306K, Tab. 3.
    {
        "smarts": _RING_NH + "1[nX2+0]c[nX2+0]c1",
        "group": "N–H (1H-1,2,4-triazole)",
        "low": 2400, "high": 3200, "intensity": "variable", "shape": "broad",
        "hint": "Hydrogen-bonded N–H in the solid overlaps C–H stretching.",
    },
    # Brostoff, Diss. Amsterdam (2003), Kap. 6, Tab. I, S. 144, KBr.
    # Vorläufige Zuordnung: NH···N 2400–2850 und 2908/2958/2991, frei 3146.
    {
        "smarts": _RING_NH + "1[nX2+0][nX2+0]c2ccccc12",
        "group": "N–H (1H-benzotriazole)",
        "low": 2400, "high": 3150, "intensity": "variable", "shape": "variable",
        "hint": "Tentative assignment spanning free and hydrogen-bonded N–H in the solid.",
    },
    # Kristallines 1H-Tetrazol, KBr, doi:10.1039/B103344C, Abb. 4 und Text.
    {
        "smarts": _RING_NH + "1[nX2+0][nX2+0][nX2+0]c1",
        "group": "N–H (1H-tetrazole)",
        "low": 2300, "high": 3500, "intensity": "strong", "shape": "very broad",
        "hint": "A complex band envelope in the crystal, not a single peak.",
    },
    # 2-Benzimidazolon, doi:10.14233/ajchem.2013.13372, Tab. 2, Nr. 6–7.
    {
        "smarts": f"O=c1{_RING_NH}c2ccccc2{_RING_NH}1",
        "group": "N–H (2-benzimidazolone)",
        "low": 3250, "high": 3400, "intensity": "variable", "shape": "variable",
        "hint": "The free N–H stretch can overlap a carbonyl overtone.",
    },
    # Harnsäure: NIST WebBook Coblentz 9737, KBr, Minimum bei 3006.
    # Zuordnung nach doi:10.1049/iet-nbt.2014.0017, Abb. 1b/e, NH 3018.
    {
        "smarts": f"O=c1{_RING_NH}c(=O){_RING_NH}c2{_RING_NH}c(=O){_RING_NH}c12",
        "group": "N–H (uric acid)",
        "low": 3000, "high": 3020, "intensity": "variable", "shape": "variable",
        "hint": "Reported solid-state maxima do not resolve individual N–H sites.",
    },
]

# Konjugierte Monooxo-Sechsringe einschließlich des vinylogen 4-Chinolons.
# Klassenbereiche aus beobachteten Lagen in kondensierter Phase (cm⁻¹), nach
# außen gerundet. Matrixwerte liegen höher und bleiben draußen, sonst nennt
# assign_wavenumber die Klasse bei 1715 und 3300 vor Keton und freiem N–H.
# 2-Pyridon: C=O 1643 in D₂O (doi:10.1021/jz301706a, Abb. 1A, A1),
# NH-Maxima 2840/2960/3065 fest (doi:10.1248/cpb.7.407, Tab. I, Nr. 1).
# Cytosin isoliert in Ar-Matrix: C=O-Multiplett um 1720, N1H 3471
# (doi:10.1021/ja00233a006, Abb. 1 und Tab. III); nur als obere Vergleichslage.
# Guanin: C=O mit NH₂-Deformation 1672/1697, N1H 2846, wasserfrei
# (doi:10.1155/2012/168286, Tab. 2). Nicht das NH des Fünfrings.
# Eigene Zuordnung C=O / NH aus den IR-Peaklisten:
# Chinazolin-4(3H)-on 1664/3202 in CHCl₃ (doi:10.3390/molecules23112925, 6e),
# 4-Chinolon 1640/3240 in KBr (doi:10.1016/j.tetlet.2011.12.024, 5a).
# Kein zweites Carbonyl am Ring zulassen (gekoppelte Uracil-Banden oben).
for _ring in ("Ncccc", "Ncccn", "Ncncc", "ccNcc"):
    _monooxo = "O=c1" + _ring.replace("c", "[c;!$(c=O)]") + "1"
    _RING_BANDS.extend([
        {
            "smarts": _monooxo.replace("N", "[nX3]"),
            "group": "C=O (conjugated ring lactam)",
            "low": 1640, "high": 1700, "intensity": "strong", "shape": "variable",
            "hint": (
                "This range already includes conjugation. Do not shift it again. "
                "Ring modes can mix with the carbonyl stretch."
            ),
        },
        {
            "smarts": _monooxo.replace("N", _RING_NH),
            "group": "N–H (ring lactam)",
            "low": 2840, "high": 3250, "intensity": "variable", "shape": "variable",
            "hint": "Hydrogen bonding lowers and broadens this stretch. An isolated molecule absorbs higher, near 3470.",
        },
    ])


# Exocyclische Acylgruppen an einem Pyrrol-N, einschließlich Indolen.
# N-Aroyl: doi:10.18154/RWTH-2018-01315, 83a/c/d (ATR, 1680/1673/1694),
# doi:10.3390/molecules23092136 Abb. 3g (Indometacin, KBr, 1691,5),
# doi:10.1055/s-2004-829182, 2l (N-Benzoylpyrrol, KBr, 1698).
# N-Acetyl: doi:10.1021/ja308742x.s001, 3a/3b (Öl pur 1704, CH₂Cl₂ 1703),
# NIST WebBook 576-15-8, Index 0, N-Acetylindol (EPA, Gas, 1728,4).
# Messhüllen nach außen auf 5 gerundet, keine Übertragung auf Lactame.
_RING_BANDS.extend([
    {
        "smarts": "c-C(=O)!@n1cccc1",
        "group": "C=O (N-aroyl pyrrole or indole)",
        "low": 1670, "high": 1700, "intensity": "strong", "shape": "sharp",
        "hint": "Includes fused pyrroles. The range already includes conjugation.",
    },
    {
        "smarts": "[CH3]C(=O)!@n1cccc1",
        "group": "C=O (N-acetyl pyrrole or indole)",
        "low": 1700, "high": 1730, "intensity": "strong", "shape": "sharp",
        "hint": "Based on indoles. The upper end includes gas-phase data. Conjugation is already included.",
    },
])


_RING_GROUPS = {band["group"] for band in _RING_BANDS}
_IR_TABLE.extend(_RING_BANDS)

# Ergänzung 06.11.2026: nur mit abgerufener Lehrbuch-Bandentabelle.
# LibreTexts/York: Halogene, Azid und Sulfonamid; NIU: Imin/Oxim;
# Reusch (MSU/ACS): Sulfon, Sulfoxid, Thiocarbonyl und Phosphor-Funktionen.
# Für jede dieser Zeilen ist die kompakte Darstellung dieselbe Tabelle wie oben.
for _smarts, _group, _low, _high, _intensity, _hint in [
    ("[#6]F", "C–F (fluoro compound)", 1000, 1400, "strong",
     "Fingerprint-region assignment; substitution and coupling shift the band."),
    ("[#6]Cl", "C–Cl (chloro compound)", 550, 850, "strong", ""),
    ("[#6]Br", "C–Br (bromo compound)", 515, 690, "strong", ""),
    ("[#6]I", "C–I (iodo compound)", 500, 600, "strong", ""),
    ("[#6][SX4](=O)(=O)[NX3]", "S=O (sulfonamide, antisymmetric)",
     1335, 1370, "strong", "Paired with the symmetric S=O stretch."),
    ("[#6][SX4](=O)(=O)[NX3]", "S=O (sulfonamide, symmetric)",
     1155, 1170, "strong", ""),
    ("[#6][SX4](=O)(=O)[#6]", "S=O (sulfone, antisymmetric)",
     1300, 1350, "strong", "Paired with the symmetric S=O stretch."),
    ("[#6][SX4](=O)(=O)[#6]", "S=O (sulfone, symmetric)",
     1120, 1160, "strong", ""),
    ("[#6][SX3](=O)[#6]", "S=O (sulfoxide)", 1030, 1060, "strong", ""),
    ("[CX3]=[SX1]", "C=S (thiocarbonyl)", 1050, 1200, "strong",
     "Coupling, especially in thioamides, can shift and mix this vibration."),
    ("[$(N=[N+]=[N-]),$(N=N#N)]", "N₃ (azide)", 2120, 2160, "strong", ""),
    # Amidine/Guanidine sind mesomere Sonderfälle; keine Imin-Regel vortäuschen.
    ("[CX3;!$([CX3]([NX3])=[NX2])]=[NX2;!a]", "C=N (imine / oxime)",
     1640, 1690, "medium", "This rule excludes amidines and guanidines."),
    # Die P=O-Lage unterscheidet sich nach Substituenten; daher getrennte Regeln
    # statt einer unzutreffenden gemeinsamen Bande für alle P(V)-Verbindungen.
    ("[PX4](=O)([OX2])([OX2])[OX2]", "P=O (phosphate)", 1100, 1200, "strong", ""),
    ("[#6][PX4](=O)([OX2])[OX2]", "P=O (phosphonate)", 1230, 1260, "strong", ""),
    ("[NX3][PX4](=O)([OX2])[OX2]", "P=O (phosphoramide)", 1200, 1275, "strong", ""),
    ("[PX4](=O)[OX2][#6]", "P–O (phosphorus ester)", 900, 1050, "strong", ""),
]:
    _IR_TABLE.append({
        "smarts": _smarts, "group": _group, "low": _low, "high": _high,
        "intensity": _intensity, "shape": "sharp", "hint": _hint,
    })


# Acylseite: Nur C(=O)–Ar bzw. C(=O)–C=C, nicht C(=O)–O–Ar oder
# C(=O)–CH₂–Ar. Der erste Treffer je Carbonyl-C entscheidet, nicht je Molekül.
# Ketone: UCSC, IR Table, S. 1, Ketones (conj.)
# https://cpb-us-e1.wpmucdn.com/sites.ucsc.edu/dist/9/291/files/2015/11/IR-Table.pdf
# Aldehyde: LibreTexts, Infrared Spectroscopy Absorption Table, conjugated aldehyde.
# Weitere Bereiche: Pretsch/Bühlmann/Badertscher, Structure Determination of
# Organic Compounds, 4. Aufl., doi:10.1007/978-3-540-93810-1, §7.11.1 S. 310
# (Ar–C=C–CHO), §7.11.3 S. 315 (H-verbrückte Säuren), §7.11.4 S. 317 (Ester).
# §7.11.5 S. 320 trennt Amide nach H-Brücken und Substitution, nicht nach
# Arylrest. Bei ihnen bleibt deshalb das vorhandene Amid-I-Fenster bestehen.
_CONJUGATED = [
    ("aldehyde", "C(=O)-C=C-c", "aryl enal", 1660, 1695),
    ("carboxylic acid", "C(=O)-c", "aryl", 1680, 1700),
    ("carboxylic acid", "C(=O)-C=C", "α,β-unsaturated", 1690, 1715),
    ("ester", "C(=O)-c", "aryl on the acyl side", 1715, 1730),
    ("ester", "C(=O)-C=C", "α,β-unsaturated", 1710, 1730),
    ("aldehyde", "C(=O)-[c,$(C=C)]", "", 1685, 1710),
    ("ketone", "C(=O)-[c,$(C=C)]", "", 1665, 1700),
    ("amide, band I", "C(=O)-[c,$(C=C)]", "", 1630, 1690),
]


def _conjugated_band(kind, detail, low, high, hint=""):
    if kind == "amide, band I":
        hint = "General amide I range. Hydrogen bonding and N-substitution affect the position."
    elif kind == "carboxylic acid":
        hint = "For hydrogen-bonded acids. Check for the broad O–H band."
    elif kind == "aldehyde" and not hint:
        hint = "Check for the aldehyde C–H doublet."
    return {
        "group": f"C=O ({kind}) — conjugated" + (f", {detail}" if detail else ""),
        "low": low, "high": high, "intensity": "strong", "shape": "sharp",
        "hint": (hint + " Do not shift this range again for conjugation.").strip(),
    }


_ACYL_RULES: dict[str, list] = {}
_ASSIGNMENT_BANDS = _IR_TABLE.copy()
for _kind, _pattern, _detail, _low, _high in _CONJUGATED:
    _band = _conjugated_band(_kind, _detail, _low, _high)
    _ACYL_RULES.setdefault(f"C=O ({_kind})", []).append((Chem.MolFromSmarts(_pattern), _band))
    # Ohne Struktur bleiben die Klassen allgemeine Treffer. Amid I mit
    # identischem Fenster nur einmal anbieten, keine einzelnen Stoffe.
    if _kind != "amide, band I":
        _ASSIGNMENT_BANDS.append(_band)


# NIST WebBook, eigene Ablesung der JCAMP-Spektren, cm⁻¹. Hüllkurven
# nach außen auf 5 gerundet, keine additiven Verschiebungen je Substituent.
# Aldehyde: 4-Hydroxybenzaldehyd 1662,6 (Coblentz 4315, fest), Vanillin
# 1665/1669 (2529/2530, fest), p-Anisaldehyd 1684/1697 (CAS 123-11-5,
# Index 3, PNNL, flüssig, Absorptionsindex). Ortho-OH separat nach
# Pretsch §7.11.1 S. 310, vgl. Salicylaldehyd 1645/1670 (9875, CCl₄).
# Ketone: 2-Hydroxyacetophenon 1646 (9868, CCl₄), 4-Aminoacetophenon
# 1650/1653 (6190 fest, 5259 CHCl₃), 4-Methoxyacetophenon 1681 (8647, CCl₄).
# Ester: Benzocain 1678,41 (doi:10.3390/polym18091082 Tab. 4), 1686
# (5151, KBr), 1708/1711 (1491/7393, CCl₄). Methylparaben 1682–1690
# (vier Kristallformen, doi:10.1021/cg301639r Tab. 3).
# Nur neutrale Phenol-, Alkoxy- und Aminogruppen, keine Acyl- oder
# Nitrogruppen. Die beiden Ringpfade müssen am selben Acyl-C beginnen.
_DONOR = "[$([OH1+0]),$([OX2+0]-[CX4]),$([NX3+0;!$(N-[!#6]);!$(N-C=*)])]"
_DONOR_ARYL = f"C(=O)-[$(c1c({_DONOR})cccc1),$(c1ccc({_DONOR})cc1)]"
_DONOR_HINT = (
    "Approximate envelope. Hydrogen bonding in a solid can lower the band "
    "relative to a liquid or solution. Substituent and solvent matter."
)
_DONOR_RANGES = {
    "aldehyde": (1660, 1700),
    "ketone": (1645, 1685),
    "ester": (1675, 1715),
}


def _prioritize(kind, smarts, band, *, reverse=True):
    _ACYL_RULES[f"C=O ({kind})"].insert(0, (Chem.MolFromSmarts(smarts), band))
    if reverse:
        _ASSIGNMENT_BANDS.append(band)


# Engere Strukturklassen in der Rückwärtssuche nach allgemeinen Gruppen.
# Die allgemeine Obergrenze bleibt für konjugierte Ketone erhalten.
# NIST WebBook 6051 (Benzophenon, CCl₄) 1662 und 5134 (Norethisteron,
# KBr) 1660. Progesteron: C3/C20 1683/1710 in CS₂ (5045), 1662/1700
# bzw. nach Behandlung 1658/1700 im Pressling, doi:10.1208/s12249-010-9508-7
# Tab. II. Keine Absenkung für offenkettige Enone oder einfache Acetone.
for _pattern, _detail, _low in [
    ("C(=O)(-c)-c", "diaryl", 1660),
    ("C1(=O)C=C[#6][#6][#6]1", "six-membered cyclic enone", 1655),
]:
    _specific = _conjugated_band("ketone", _detail, _low, 1700, "Solid forms can absorb below solution values.")
    _prioritize("ketone", _pattern, _specific)
    _RING_GROUPS.add(_specific["group"])

_methyl_ketone = {
    "group": "C=O (methyl ketone on a cyclopentane ring)",
    "low": 1700, "high": 1725, "intensity": "strong", "shape": "sharp",
    "hint": "Exocyclic carbonyl. The lower limit includes solid steroid data. Crystal form matters.",
}
_prioritize("ketone", "C(=O)([CH3])-[CH;r5]", _methyl_ketone)
_RING_GROUPS.add(_methyl_ketone["group"])

for _kind, (_low, _high) in _DONOR_RANGES.items():
    _prioritize(_kind, _DONOR_ARYL, _conjugated_band(
        _kind, "ortho/para donor", _low, _high, _DONOR_HINT
    ))

# Für Säuren keine eigene Hüllkurve aus nur einem sicher zugeordneten
# Feststoffspektrum (4-Aminobenzoesäure 1662, Coblentz 5714).
_acid = _conjugated_band("carboxylic acid", "aryl with ortho/para donor", 1680, 1700)
_acid["hint"] = (
    "General aryl acid range only. A donor and solid-state hydrogen bonding may lower "
    "the band further. No separate donor range is assigned."
)
_prioritize("carboxylic acid", _DONOR_ARYL, _acid, reverse=False)

# NIST Coblentz: Phenylacetat 1766 (5703), Vinylacetat 1766–1769 (10171),
# beide in CCl₄. Acetylsalicylsäure 1751–1754 (5063, KBr).
_O_UNSATURATED = "O-[c,$(C=C)]"
_oxygen_ester = {
    "group": "C=O (ester) — O-aryl or O-vinyl", "low": 1750, "high": 1770,
    "intensity": "strong", "shape": "sharp",
    "hint": "An aryl or vinyl group on oxygen raises the band. This range includes that effect. "
            "Do not raise this range again. Solid and solution values can differ.",
}
_prioritize("ester", f"C(=O)!@{_O_UNSATURATED}", _oxygen_ester)
# Gegenläufige Effekte nicht addieren. Pretsch §7.11.4 S. 317 nennt
# für Phenolester aromatischer Säuren ca. 1735. Nur das Grundfenster zeigen.
_mixed_ester = {
    **_oxygen_ester, "group": "C=O (ester) — conjugated acyl and O-aryl or O-vinyl",
    "low": 1735, "high": 1750,
    "hint": "General ester range only. Both sides compete: acyl conjugation lowers the band, "
            "while an aryl or vinyl group on oxygen raises it. No combined correction is assigned.",
}
_prioritize("ester", f"C(=O)(-[c,$(C=C)])!@{_O_UNSATURATED}", _mixed_ester, reverse=False)

# Benzofuran-3-on vor der Donorregel. Griseofulvin: NIST WebBook
# 5182 (KBr) 1708 neben 1660, doi:10.1248/cpb.35.769 Abb. 3 (Nujol)
# ordnet 1715 ausdrücklich dem Fünfring zu.
_furanone = _conjugated_band("ketone", "benzofuran-3-one", 1705, 1715,
                            "Five-membered ring strain is already included. Based on spiro derivatives.")
_prioritize("ketone", "C1(=O)c2ccccc2O[CX4]1", _furanone)
_RING_GROUPS.add(_furanone["group"])

# Freie Fenamate: doi:10.14201/gredos.22605 §III.2.4 (KBr, 1650),
# doi:10.1371/journal.pone.0182011 Abb. 5–6 (KBr, 1654 bei zwei
# Derivaten), doi:10.1155/2013/178973 Abb. 4a (reine kristalline
# Tolfenaminsäure, 1661). Nur ortho-Ar–NH–Ar, kein allgemeiner Amin-Effekt.
_fenamate = _conjugated_band("carboxylic acid", "fenamate", 1650, 1665)
_fenamate["hint"] = (
    "Solid-state examples with a possible internal N–H···O bond. Crystal form matters. "
    "Do not shift this range again for conjugation."
)
_prioritize("carboxylic acid", "C(=O)-c1c([NH]-c2ccccc2)cccc1", _fenamate)
_RING_GROUPS.add(_fenamate["group"])

# Naproxen, KBr: doi:10.14201/gredos.22605 §III.2.4 und
# doi:10.1590/S0100-40422014000100015 Abb. 1(i) (1684/1725).
# Keine durchgehende Hüllkurve und keine pauschale Dimer-Zuordnung.
_arylpropionic = {
    "group": "C=O (carboxylic acid) — 2-arylpropionic acid",
    "low": 1700, "high": 1725, "intensity": "strong", "shape": "sharp",
    "hint": "Typical acid range. Different hydrogen bonding in a solid can give two bands "
            "outside it (naproxen in KBr: 1686 and 1729 cm⁻¹).",
}
_prioritize("carboxylic acid", "C(=O)[CH]([CH3])-c", _arylpropionic, reverse=False)

# In der Rückwärtssuche nur die beiden beobachteten Teilbereiche der
# KBr-Messungen oben anbieten. Keine dritte Vorhersage für eine Struktur.
for _low, _high in [(1684, 1686), (1725, 1729)]:
    _pair = {
        **_arylpropionic, "low": _low, "high": _high,
        "group": "C=O (2-arylpropionic acid, solid-state pair)",
        "hint": "Measured example only. Check for both bands in a solid (naproxen in KBr).",
    }
    _ASSIGNMENT_BANDS.append(_pair)
    _RING_GROUPS.add(_pair["group"])

# Salicylsäure, NIST WebBook 5154 (KBr 0,5 mg/200 mg) 1671.
# Nur die Obergrenze des bisherigen Fensters auf die nächsten 5 erweitern.
# Eine mögliche intramolekulare H-Brücke hat vor der Donorregel Vorrang.
for _kind, _low, _high in [
    ("aldehyde", 1645, 1670), ("carboxylic acid", 1650, 1675), ("ester", 1670, 1690),
]:
    _prioritize(_kind, "C(=O)-c1c([OX2H])cccc1", _conjugated_band(
        _kind, "possible internal H bond", _low, _high
    ))


def _acyl_bands(mol, entry, pattern):
    """Jeweils am Carbonyl-C (erstes Atom der fünf Grundmuster) ersetzen."""
    remaining = {match[0] for match in mol.GetSubstructMatches(pattern)}
    for query, band in _ACYL_RULES[entry["group"]]:
        sites = remaining.intersection(match[0] for match in mol.GetSubstructMatches(query))
        if sites:
            yield band
            remaining -= sites
            if not remaining:
                return
    yield entry


def _parse(structure: str) -> Chem.Mol:
    mol = Chem.MolFromSmiles(structure)
    if mol is None:
        raise ValueError(
            f"'{structure}' could not be parsed as a structure. Pass a SMILES "
            "string; a compound name has to be resolved before it gets here."
        )
    return mol


def expected_ir_bands(structure: str) -> list[dict]:
    """IR-Banden, die diese Struktur zeigen sollte — hohe Wellenzahl zuerst."""
    return ir_prediction(structure)[0]


def ir_prediction(structure: str) -> tuple[list[dict], str]:
    """Erwartete Banden und ggf. ein Hinweis auf eine nicht zugeordnete Gruppe."""
    mol = _parse(structure)
    mol_h = Chem.AddHs(mol)

    seen: set[str] = set()
    bands: list[dict] = []
    for entry in _IR_TABLE:
        pattern = Chem.MolFromSmarts(entry["smarts"])
        if pattern is None:
            continue
        # Aromatische C–H brauchen explizite Wasserstoffe, alles andere nicht.
        target = mol_h if "[H]" in entry["smarts"] else mol
        if not target.HasSubstructMatch(pattern):
            continue
        carbonyl = entry["group"].startswith("C=O") and entry["group"] not in _RING_GROUPS
        variants = _acyl_bands(mol, entry, pattern) if entry["group"] in _ACYL_RULES else (entry,)
        for variant in variants:
            if variant["group"] in seen:
                continue
            seen.add(variant["group"])
            band = {k: v for k, v in variant.items() if k != "smarts"}
            # Vgl. OpenStax, Organic Chemistry, 19.14 (Konjugation und Ringspannung).
            if carbonyl and variant is entry:
                band["hint"] = (
                    band["hint"] + " Conjugation can lower this band and ring strain can raise it."
                ).strip()
            bands.append(band)

    bands.sort(key=lambda b: b["high"], reverse=True)
    note = ""
    if mol.HasSubstructMatch(_XANTHINE_N3H):
        note = "N3–H is present in this structure, but no separate range is assigned to it."
    return bands, note


def assign_wavenumber(wavenumber: float, tolerance: float = 0.0) -> list[dict]:
    """Gemessene Wellenzahl → Gruppen, die dort absorbieren.

    Zuerst allgemeine Gruppen, dann konkrete Ringgerüste. Innerhalb jeder
    Stufe zählt die relative Nähe zur Bereichsmitte, keine Wahrscheinlichkeit.
    """
    if not (IR_MIN <= wavenumber <= IR_MAX):
        return []

    hits = []
    for entry in _ASSIGNMENT_BANDS:
        low = entry["low"] - tolerance
        high = entry["high"] + tolerance
        if not (low <= wavenumber <= high):
            continue
        centre = (entry["low"] + entry["high"]) / 2.0
        half_width = max((entry["high"] - entry["low"]) / 2.0, 1.0)
        # 0 = genau in der Mitte, 1 = am Rand des Bereichs.
        offset = abs(wavenumber - centre) / half_width
        hit = {k: v for k, v in entry.items() if k != "smarts"}
        hit["offset"] = offset
        hits.append(hit)

    # Doppelte Gruppennamen (mehrere SMARTS je Gruppe) zusammenfassen.
    best: dict[str, dict] = {}
    for hit in hits:
        current = best.get(hit["group"])
        if current is None or hit["offset"] < current["offset"]:
            best[hit["group"]] = hit

    return sorted(best.values(), key=lambda h: (h["group"] in _RING_GROUPS, h["offset"]))


def proton_signals(structure: str) -> dict:
    """Anzahl der ¹H-Signale und ihr Integralverhältnis.

    Zählt topologisch äquivalente Protonen zusammen — das ist die Zählweise,
    die Klausuren meinen.
    """
    mol = _parse(structure)
    mol_h = Chem.AddHs(mol)

    # breakTies=False: symmetrieäquivalente Atome behalten denselben Rang.
    ranks = list(Chem.CanonicalRankAtoms(mol_h, breakTies=False))

    groups: dict[int, int] = {}
    for atom in mol_h.GetAtoms():
        if atom.GetAtomicNum() != 1:
            continue
        rank = ranks[atom.GetIdx()]
        groups[rank] = groups.get(rank, 0) + 1

    integrals = sorted(groups.values(), reverse=True)
    total = sum(integrals)

    if not integrals:
        explanation = (
            "This molecule has no hydrogen atoms, so there is no ¹H spectrum "
            "to expect."
        )
    else:
        ratio = ":".join(str(i) for i in integrals)
        explanation = (
            f"{len(integrals)} signal(s) for {total} hydrogens, integral ratio "
            f"{ratio}. Equivalent protons — same chemical environment by "
            "symmetry — give one signal together."
        )

    return {
        "count": len(integrals),
        "integrals": integrals,
        "total_hydrogens": total,
        "explanation": explanation,
        "limitation": (
            "Counted by topological equivalence. Diastereotope protons — for "
            "example the two hydrogens of a CH₂ next to a stereocentre — are "
            "counted as one signal here, although they do split in reality. "
            "The same holds for the two =CH₂ protons of a terminal alkene "
            "(propene: counted as 3 signals, a real spectrum resolves 4). "
            "For exam-level molecules the count is right; check it by hand "
            "whenever a stereocentre sits next to a CH₂ or the molecule has a "
            "terminal =CH₂."
        ),
    }
