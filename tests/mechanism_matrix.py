"""Substrat-Matrix für generate_mechanism (Etappe E, 05.11.2026).

≥ 10 Fälle je Familie, nur SMILES (kein Netz im Gate). Randfälle: Stereozentrum, Aromat am
Zentrum, lange Kette, Salz mit Gegenion, Grenzfall sekundär/tertiär, Ringe.
Jeder Fall muss mit substrates_drawn=True ohne fallback_reason rendern
(tests/test_mechanism_geometry.py) und die Pfeil-Geometrie bestehen.
"""

from __future__ import annotations

# (id, reaction_type, substrates, CIP-Deskriptor des Produktzentrums oder "" / "racemic")
MATRIX: list[tuple[str, str, list[str], str]] = [
    # --- SN2: Methyl, primär, sekundär; Stereozentrum wird invertiert -----------------
    ("sn2-R-2-brombutan-cyanid", "sn2", ["C[C@@H](Br)CC", "[C-]#N"], "S"),
    ("sn2-S-2-brombutan-cyanid", "sn2", ["C[C@H](Br)CC", "[C-]#N"], "R"),
    ("sn2-methyliodid-hydroxid", "sn2", ["CI", "[OH-]"], ""),
    ("sn2-ethylbromid-natriumethanolat", "sn2", ["CCBr", "CC[O-].[Na+]"], ""),
    ("sn2-1-chlorbutan-azid", "sn2", ["CCCCCl", "[N-]=[N+]=[N-]"], ""),
    ("sn2-benzylbromid-cyanid-salz", "sn2", ["BrCc1ccccc1", "[K+].[C-]#N"], ""),
    ("sn2-1-bromoctan-iodid", "sn2", ["CCCCCCCCBr", "[I-]"], ""),
    ("sn2-R-2-chlorpentan-thiolat", "sn2", ["CCC[C@@H](C)Cl", "C[S-]"], "S"),
    ("sn2-isobutylbromid-hydrosulfid", "sn2", ["CC(C)CBr", "[SH-]"], ""),
    ("sn2-cyclohexylbromid-iodid", "sn2", ["BrC1CCCCC1", "[I-]"], ""),
    ("sn2-2-iodpropan-hydroxid", "sn2", ["CC(C)I", "[Na+].[OH-]"], ""),
    # --- SN1: tertiär, benzylisch (allylisch abgelehnt); Stereozentrum → racemic ----
    ("sn1-tbucl-wasser", "sn1", ["CC(C)(C)Cl", "O"], ""),
    ("sn1-tbubr-methanol", "sn1", ["CC(C)(C)Br", "CO"], ""),
    ("sn1-2-chlor-2-methylbutan-ethanol", "sn1", ["CCC(C)(C)Cl", "CCO"], ""),
    ("sn1-3-brom-3-methylhexan-wasser", "sn1", ["CCCC(C)(Br)CC", "O"], "racemic"),
    ("sn1-1-phenylethylbromid-wasser", "sn1", ["C[C@@H](Br)c1ccccc1", "O"], "racemic"),
    ("sn1-benzhydrylchlorid-methanol", "sn1", ["ClC(c1ccccc1)c1ccccc1", "CO"], ""),
    ("sn1-tritylchlorid-wasser", "sn1", ["ClC(c1ccccc1)(c1ccccc1)c1ccccc1", "O"], ""),
    ("sn1-1-methylcyclohexylbromid-wasser", "sn1", ["CC1(Br)CCCCC1", "O"], ""),
    ("sn1-2-brom-2-methylpentan-wasser", "sn1", ["CCCC(C)(C)Br", "O"], ""),
    # tert-Halogenid + Cyanid ist kein Lehrbuch-SN1 (E2 überwiegt, am Kation eher Isonitril,
    # Kornblum) — Sichtung 05.11.2026; der Azid-Abfang des Kations ist der klassische Fall
    ("sn1-tbucl-azid-salz", "sn1", ["CC(C)(C)Cl", "[Na+].[N-]=[N+]=[N-]"], ""),
    ("sn1-tbui-isopropanol", "sn1", ["CC(C)(C)I", "CC(C)O"], ""),
    # --- Fischer: eine COOH + primärer/sekundärer Alkohol -----------------------------
    ("fischer-essigsaeure-ethanol", "fischer_ester", ["CC(=O)O", "CCO"], ""),
    ("fischer-propionsaeure-ethanol", "fischer_ester", ["CCC(=O)O", "CCO"], ""),
    ("fischer-ameisensaeure-methanol", "fischer_ester", ["O=CO", "CO"], ""),
    ("fischer-benzoesaeure-methanol", "fischer_ester", ["OC(=O)c1ccccc1", "CO"], ""),
    ("fischer-essigsaeure-isopropanol", "fischer_ester", ["CC(=O)O", "CC(C)O"], ""),
    ("fischer-buttersaeure-1-butanol", "fischer_ester", ["CCCC(=O)O", "CCCCO"], ""),
    ("fischer-salicylsaeure-methanol", "fischer_ester", ["OC(=O)c1ccccc1O", "CO"], ""),
    ("fischer-essigsaeure-isoamylalkohol", "fischer_ester", ["CC(=O)O", "CC(C)CCO"], ""),
    ("fischer-stearinsaeure-methanol", "fischer_ester", ["CCCCCCCCCCCCCCCCCC(=O)O", "CO"], ""),
    ("fischer-essigsaeure-benzylalkohol", "fischer_ester", ["CC(=O)O", "OCc1ccccc1"], ""),
    ("fischer-essigsaeure-cyclohexanol", "fischer_ester", ["CC(=O)O", "OC1CCCCC1"], ""),
    # --- HX-Addition: Markownikoff, Kation am höher substituierten/benzylischen C (11.12.2026) ---
    ("addhx-propen-hbr", "addition_hx", ["CC=C", "Br"], ""),
    ("addhx-2-methylpropen-hcl", "addition_hx", ["CC(C)=C", "Cl"], ""),
    ("addhx-but-1-en-hbr", "addition_hx", ["CCC=C", "Br"], "racemic"),
    ("addhx-styrol-hbr", "addition_hx", ["C=Cc1ccccc1", "Br"], "racemic"),
    ("addhx-cyclohexen-hi", "addition_hx", ["C1=CCCCC1", "I"], ""),
    ("addhx-1-methylcyclohexen-hcl", "addition_hx", ["CC1=CCCCC1", "Cl"], ""),
    ("addhx-2-methylbut-2-en-hbr", "addition_hx", ["CC=C(C)C", "Br"], ""),
    ("addhx-trans-but-2-en-hbr", "addition_hx", ["C/C=C/C", "Br"], "racemic"),
    # --- E2: Saytzeff, sperrige Base → Hofmann; H und X antiperiplanar (11.12.2026) ----------
    ("e2-2-brombutan-ethanolat", "e2", ["CC(Br)CC", "CC[O-]"], ""),
    ("e2-tbubr-ethanolat-salz", "e2", ["CC(C)(C)Br", "CC[O-].[Na+]"], ""),
    ("e2-2-brom-2-methylbutan-hydroxid", "e2", ["CCC(C)(C)Br", "[OH-]"], ""),
    ("e2-2-brombutan-tert-butanolat", "e2", ["CC(Br)CC", "CC(C)(C)[O-].[K+]"], ""),
    ("e2-cyclohexylbromid-ethanolat", "e2", ["BrC1CCCCC1", "CC[O-]"], ""),
    ("e2-1-brompropan-ethanolat", "e2", ["CCCBr", "CC[O-]"], ""),
    ("e2-1-phenylethylbromid-ethanolat", "e2", ["CC(Br)c1ccccc1", "CC[O-]"], ""),
    ("e2-1-chlor-1-methylcyclohexan-koh", "e2", ["CC1(Cl)CCCCC1", "[K+].[OH-]"], ""),
    # --- E1: tertiär oder sekundär benzylisch, Wasser/Alkohol als schwache Base (11.12.2026) ---
    ("e1-tbucl-wasser", "e1", ["CC(C)(C)Cl", "O"], ""),
    ("e1-2-brom-2-methylbutan-ethanol", "e1", ["CCC(C)(C)Br", "CCO"], ""),
    ("e1-2-brom-2-methylbutan-allein", "e1", ["CCC(C)(C)Br"], ""),
    ("e1-1-methylcyclohexylbromid-wasser", "e1", ["CC1(Br)CCCCC1", "O"], ""),
    ("e1-1-phenylethylbromid-wasser", "e1", ["CC(Br)c1ccccc1", "O"], ""),
    ("e1-3-brom-3-methylpentan-methanol", "e1", ["CCC(C)(Br)CC", "CO"], ""),
    # --- Basische Esterhydrolyse (Verseifung, B_AC2), 11.12.2026 -------------------------------
    ("verseifung-ethylacetat", "ester_hydrolysis_base", ["CC(=O)OCC", "[OH-]"], ""),
    ("verseifung-methylbenzoat-naoh", "ester_hydrolysis_base", ["COC(=O)c1ccccc1", "[Na+].[OH-]"], ""),
    ("verseifung-methylformiat", "ester_hydrolysis_base", ["O=COC", "[OH-]"], ""),
    ("verseifung-isopropylacetat", "ester_hydrolysis_base", ["CC(=O)OC(C)C", "[K+].[OH-]"], ""),
    ("verseifung-ethylbutanoat", "ester_hydrolysis_base", ["CCCC(=O)OCC", "[OH-]"], ""),
    ("verseifung-methylstearat", "ester_hydrolysis_base", ["CCCCCCCCCCCCCCCCCC(=O)OC", "[OH-]"], ""),
]
