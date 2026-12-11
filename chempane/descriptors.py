"""Strukturdeskriptoren, die ohne Netz aus dem Molekül folgen.

* Drehbare Bindungen nach Veber et al. (J. Med. Chem. 2002, 45, 2615,
  doi:10.1021/jm020017n): Einfachbindung außerhalb eines Rings zwischen zwei
  nicht endständigen Schweratomen; RDKits Zählweise „NonStrict“, dieselbe
  Zahl, die PubChem für Aspirin nennt (3).
* Fsp³ nach Lovering et al. (J. Med. Chem. 2009, 52, 6752,
  doi:10.1021/jm901241e): sp³-C geteilt durch alle C; ohne C kein Wert.
* Stereozentren: tetraedrische Zentren, festgelegt oder offen.
"""

from __future__ import annotations

from rdkit import Chem
from rdkit.Chem import rdMolDescriptors as rd


def local_descriptors(mol: Chem.Mol) -> dict:
    has_carbon = any(a.GetAtomicNum() == 6 for a in mol.GetAtoms())
    centers = Chem.FindMolChiralCenters(
        mol, includeUnassigned=True, useLegacyImplementation=False
    )
    return {
        "rotatableBonds": rd.CalcNumRotatableBonds(
            mol, rd.NumRotatableBondsOptions.NonStrict
        ),
        "fractionSp3": round(rd.CalcFractionCSP3(mol), 2) if has_carbon else None,
        "rings": rd.CalcNumRings(mol),
        "aromaticRings": rd.CalcNumAromaticRings(mol),
        "stereocenters": len(centers),
    }
