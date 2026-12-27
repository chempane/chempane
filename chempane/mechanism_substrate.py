"""Mechanismus-Schritte aus den Molekülen des Nutzers.

Ablauf je Familie:
1. Eingaben in Fragmente zerlegen, Gegenionen und Katalysatoren verwerfen.
2. Rollen per SMARTS finden; das Reaktionszentrum bekommt die Map-IDs der Vorlagen (1–9),
   alle anderen Atome Map-IDs ab 100 — so bleibt jedes Atom über alle Schritte identifizierbar;
   das Layout (mechanism_coords.layout_anchored) setzt das Reaktionszentrum je Schritt fest.
3. Grenze prüfen (UnsupportedSubstrates mit Grund im Klartext).
4. Zwischenstufen/Produkte: gültige Moleküle per Reaktions-SMARTS (rdChemReactions),
   Bruchstücke (Übergangszustand, Carbokation) per RWMol.

Ergebnis ist eine Liste MechanismStep mit gemappten SMILES — dieselbe Schnittstelle wie die
festen Vorlagen in chempane/templates/.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from rdkit import Chem
from rdkit.Chem import rdChemReactions, rdCIPLabeler

from chempane.mechanism import CurvedArrow, MechanismStep

FAMILIES = ("sn2", "sn1", "fischer_ester", "addition_hx", "e2", "e1", "ester_hydrolysis_base")

# Unterstützungsgrenze je Familie, ein Satz — steht wörtlich in Fehlermeldungen.
SUPPORT = {
    "sn2": ("SN2 draws a methyl, primary or secondary alkyl chloride, bromide or iodide with one "
            "anionic nucleophile: OH⁻, CN⁻, I⁻, Br⁻, RO⁻, phenoxide, N₃⁻ or RS⁻/HS⁻."),
    "sn1": ("SN1 draws a tertiary or benzylic alkyl chloride, bromide or iodide with water, "
            "an alcohol or one of the SN2 anions except phenoxide; allylic halides are not drawn."),
    "fischer_ester": ("Fischer esterification draws one carboxylic acid (a single COOH) with one "
                      "primary or secondary alcohol."),
    "addition_hx": ("HX addition draws one alkene with a single, unconjugated C=C and HCl, HBr or HI; "
                    "the carbocation must be secondary, tertiary or benzylic and must not rearrange."),
    "e2": ("E2 draws one alkyl chloride, bromide or iodide with a β-hydrogen and one strong base, "
           "hydroxide or an alkoxide (RO⁻)."),
    "e1": ("E1 draws one tertiary or secondary benzylic alkyl chloride, bromide or iodide with a β-hydrogen "
           "in water or one alcohol (water if no solvent is given); allylic halides are not drawn."),
    "ester_hydrolysis_base": ("Basic ester hydrolysis draws one alkyl ester R–CO–O–R′ (not a lactone) "
                              "with hydroxide (OH⁻, NaOH or KOH)."),
}

# Map-IDs des Reaktionszentrums — identisch mit den Vorlagen, damit die Pfeile gleich bleiben.
C, X, NU = 1, 2, 3
C_ACID, O_CARBONYL, O_HYDROXY, O_ALCOHOL, H_PLUS = 1, 2, 3, 4, 7
FIRST_FREE_MAP = 100


class UnsupportedSubstrates(ValueError):
    """Die Eingaben liegen außerhalb der Unterstützungsgrenze der Familie (Grund im Text)."""


class MechanismBuildError(RuntimeError):
    """Die Eingaben passen, aber die Ableitung der Schritte ist gescheitert (→ Vorlage)."""


# --- Rollen ---------------------------------------------------------------------

# Anionische Nucleophile (SN2 und SN1). Das angreifende Atom trägt :3.
ANIONIC_NUCLEOPHILES: list[tuple[str, str]] = [
    ("hydroxide (OH⁻)", "[OX1H1-:3]"),
    ("cyanide (CN⁻)", "[CX1-:3]#[NX1]"),
    ("iodide (I⁻)", "[I-:3]"),
    ("bromide (Br⁻)", "[Br-:3]"),
    ("alkoxide (RO⁻)", "[OX1-:3][CX4]"),
    ("azide (N₃⁻)", "[NX1-:3]=[NX2+]=[NX1-]"),
    ("thiolate (RS⁻)", "[SX1-:3][#6]"),
    ("hydrosulfide (HS⁻)", "[SX1H1-:3]"),
]
# Neutrale Nucleophile, nur SN1 (Solvolyse).
NEUTRAL_NUCLEOPHILES: list[tuple[str, str]] = [
    ("water", "[OX2H2:3]"),
    ("alcohol (ROH)", "[OX2H1:3][CX4]"),
]

_ANION_LIST = "OH⁻, CN⁻, I⁻, Br⁻, RO⁻, N₃⁻, RS⁻/HS⁻"

_HALIDE = Chem.MolFromSmarts("[CX4:1]-[Cl,Br,I:2]")
_ANY_C_HALOGEN = Chem.MolFromSmarts("[#6]-[F,Cl,Br,I]")
_C_F = Chem.MolFromSmarts("[CX4]-F")
_ACID = Chem.MolFromSmarts("[CX3;$([CX3][#6]),$([CX3H1]):1](=[OX1:2])[OX2H1:3]")
_ALCOHOL = Chem.MolFromSmarts("[OX2H1:4][CX4]")
_PHENOL = Chem.MolFromSmarts("[OX2H1]c")

# Säurekatalysatoren der Fischer-Veresterung: werden als H⁺ gezeichnet, nicht als Rolle gelesen.
_CATALYSTS = {
    Chem.CanonSmiles(s)
    for s in ("OS(=O)(=O)O", "Cl", "Cc1ccc(S(=O)(=O)O)cc1", "OP(=O)(O)O", "[OH3+]")
} | {"[H+]"}  # [H+] nicht kanonisieren: RDKit warnt beim Parsen eines nackten H


def _is_spectator(frag: Chem.Mol) -> bool:
    """Gegenion: einatomiges Kation (Na⁺, K⁺ …) oder Ammonium."""
    if frag.GetNumAtoms() == 1:
        atom = frag.GetAtomWithIdx(0)
        return atom.GetFormalCharge() > 0 and atom.GetSymbol() != "H"
    return Chem.MolToSmiles(frag) == "[NH4+]"


@dataclass
class _Frag:
    label: str  # Eingabe des Nutzers, aus der das Fragment stammt
    mol: Chem.Mol


def _fragments(smiles_list: list[str]) -> list[_Frag]:
    frags: list[_Frag] = []
    for smi in smiles_list:
        mol = Chem.MolFromSmiles(smi)
        if mol is None:
            raise UnsupportedSubstrates(f"'{smi}' could not be read as a structure")
        for frag in Chem.GetMolFrags(mol, asMols=True, sanitizeFrags=True):
            if not _is_spectator(frag):
                frags.append(_Frag(smi, frag))
    return frags


def _match_nucleophile(frag: Chem.Mol, table: list[tuple[str, str]]) -> tuple[str, int] | None:
    """(Name, Atomindex des angreifenden Atoms), wenn das GANZE Fragment ein Nucleophil der Tabelle ist."""
    for name, smarts in table:
        patt = Chem.MolFromSmarts(smarts)
        mapped = [a.GetIdx() for a in patt.GetAtoms() if a.GetAtomMapNum() == NU][0]
        for match in frag.GetSubstructMatches(patt):
            # Nur kleine Ionen/Moleküle, keine Gruppe in einem größeren Stoff mit weiteren Ladungen
            if name.startswith(("hydroxide", "cyanide", "iodide", "bromide", "azide", "hydrosulfide", "water")):
                if frag.GetNumAtoms() != patt.GetNumAtoms():
                    continue
            return name, match[mapped]
    return None


# --- Atom-Maps --------------------------------------------------------------------


def _assign_maps(mols_with_centre: list[tuple[Chem.Mol, dict[int, int]]]) -> list[Chem.Mol]:
    """Zentrum: feste Map-IDs (Atomindex → Map), Rest fortlaufend ab FIRST_FREE_MAP."""
    nxt = FIRST_FREE_MAP
    out = []
    for mol, centre in mols_with_centre:
        rw = Chem.RWMol(mol)
        for atom in rw.GetAtoms():
            if atom.GetIdx() in centre:
                atom.SetAtomMapNum(centre[atom.GetIdx()])
            else:
                atom.SetAtomMapNum(nxt)
                nxt += 1
        out.append(rw.GetMol())
    return out


def _idx(mol: Chem.Mol, map_id: int) -> int:
    for atom in mol.GetAtoms():
        if atom.GetAtomMapNum() == map_id:
            return atom.GetIdx()
    raise MechanismBuildError(f"atom map {map_id} missing")


def unmapped(mol: Chem.Mol) -> Chem.Mol:
    """Kopie ohne Atom-Maps, Atomindizes unverändert.

    Für CIP immer diese Kopie nehmen: Map-Nummern fließen in die Ränge ein, kippen R/S und
    machen zwei gleiche Substituenten scheinbar verschieden (falsches Stereozentrum).
    """
    plain = Chem.Mol(mol)
    for atom in plain.GetAtoms():
        atom.SetAtomMapNum(0)
    return plain


def cip_labels(mol: Chem.Mol) -> dict[int, str]:
    """{Atomindex: "R"/"S"} nach dem neuen CIP-Labeler (rdCIPLabeler), Maps vorher entfernt."""
    plain = unmapped(mol)
    rdCIPLabeler.AssignCIPLabels(plain)
    return {a.GetIdx(): a.GetProp("_CIPCode") for a in plain.GetAtoms() if a.HasProp("_CIPCode")}


def _smi(mol: Chem.Mol) -> str:
    return Chem.MolToSmiles(mol)


# --- Reaktions-SMARTS --------------------------------------------------------------


def _react(rxn_smarts: str, reactants: list[Chem.Mol]) -> list[Chem.Mol]:
    """Reaktions-SMARTS anwenden, die Treffer auf das gemappte Zentrum festlegen, Maps zurückschreiben.

    Die Map-IDs im Reaktions-SMARTS sind dieselben wie die des Zentrums im Nutzer-Molekül; ein
    Produktsatz zählt nur, wenn jedes Template-Atom aus dem Reaktanten-Atom mit genau dieser Map
    stammt (sonst hätte die Reaktion an einer anderen Stelle angegriffen).
    """
    rxn = rdChemReactions.ReactionFromSmarts(rxn_smarts)
    rxn.Initialize()
    for products in rxn.RunReactants(tuple(reactants)):
        fixed: list[Chem.Mol] = []
        ok = True
        for prod in products:
            rw = Chem.RWMol(prod)
            for atom in rw.GetAtoms():
                src = reactants[atom.GetIntProp("react_idx")].GetAtomWithIdx(atom.GetIntProp("react_atom_idx"))
                if atom.HasProp("old_mapno"):
                    if src.GetAtomMapNum() != atom.GetIntProp("old_mapno"):
                        ok = False
                    # Heteroatom im Template: Wasserstoffe aus der Valenz neu bestimmen
                    # (Protonierung/Deprotonierung). Kohlenstoff behält seine H-Zahl — in diesen
                    # Mechanismen ändert sie sich nie, und ein Neusetzen am Stereozentrum ließ
                    # MolToSmiles die Konfiguration verkehrt herum schreiben (gemessen 04.11.).
                    if atom.GetAtomicNum() != 6:
                        atom.SetNoImplicit(False)
                        atom.SetNumExplicitHs(0)
                atom.SetAtomMapNum(src.GetAtomMapNum())
            if not ok:
                break
            try:
                Chem.SanitizeMol(rw)
            except Exception as exc:  # noqa: BLE001 — jeder RDKit-Fehler heißt: Vorlage zeichnen
                raise MechanismBuildError(f"product failed sanitization: {exc}") from exc
            fixed.append(rw.GetMol())
        if ok:
            return fixed
    raise MechanismBuildError(f"reaction SMARTS produced no product at the mapped centre: {rxn_smarts}")


def _cut(mol: Chem.Mol, a_map: int, b_map: int, charges: dict[int, int],
         keep_h: tuple[int, ...] = ()) -> list[Chem.Mol]:
    """Bindung a–b lösen (Bruchstücke für Übergangszustand/Carbokation), Ladungen setzen.

    keep_h: Atome, deren Wasserstoffzahl fest bleibt (der Kohlenstoff im Übergangszustand ist
    weder Radikal noch Kation — RDKit würde ihm sonst ein H ergänzen).
    """
    rw = Chem.RWMol(mol)
    for map_id in keep_h:
        atom = rw.GetAtomWithIdx(_idx(rw, map_id))
        atom.SetNumExplicitHs(atom.GetTotalNumHs())
        atom.SetNoImplicit(True)
    rw.RemoveBond(_idx(rw, a_map), _idx(rw, b_map))
    for map_id, charge in charges.items():
        atom = rw.GetAtomWithIdx(_idx(rw, map_id))
        atom.SetFormalCharge(charge)
        atom.SetChiralTag(Chem.ChiralType.CHI_UNSPECIFIED)
        if map_id not in keep_h:
            atom.SetNoImplicit(False)
            atom.SetNumExplicitHs(0)
    rw.UpdatePropertyCache(strict=False)
    frags = Chem.GetMolFrags(rw.GetMol(), asMols=True, sanitizeFrags=False)
    for frag in frags:
        frag.UpdatePropertyCache(strict=False)
        for atom in frag.GetAtoms():
            atom.SetNumRadicalElectrons(0)
    return list(frags)


def _frag_with(frags: list[Chem.Mol], map_id: int) -> Chem.Mol:
    for frag in frags:
        if any(a.GetAtomMapNum() == map_id for a in frag.GetAtoms()):
            return frag
    raise MechanismBuildError(f"fragment with map {map_id} missing")


# --- SN2 / SN1 ----------------------------------------------------------------------


def _halide_and_nucleophile(frags: list[_Frag], family: str):
    """Substrat (Mol, Index C, Index X) und Nucleophil (Name, Mol, Index Nu) mit Grund-Prüfung."""
    halides = [f for f in frags if f.mol.HasSubstructMatch(_HALIDE)]
    if not halides:
        if any(f.mol.HasSubstructMatch(_C_F) for f in frags):
            raise UnsupportedSubstrates(
                "fluoride is not a leaving group here; use an alkyl chloride, bromide or iodide")
        if any(f.mol.HasSubstructMatch(_ANY_C_HALOGEN) for f in frags):
            raise UnsupportedSubstrates(
                "needs an alkyl halide (Cl, Br or I on an sp3 carbon); aryl and vinyl halides "
                "do not undergo SN1/SN2")
        raise UnsupportedSubstrates("no alkyl halide (Cl, Br or I on an sp3 carbon) among the substrates")
    if len(halides) > 1:
        raise UnsupportedSubstrates("more than one alkyl halide among the substrates; pass exactly one")
    substrate = halides[0]
    matches = substrate.mol.GetSubstructMatches(_HALIDE)
    if len(matches) > 1:
        raise UnsupportedSubstrates(
            "the substrate has more than one leaving group; pass a halide with exactly one")
    c_idx, x_idx = matches[0]

    # Williamson-Ethersynthese mit Phenolat (OpenStax Organic Chemistry,
    # §18.2 Preparing Ethers). Nur SN2, keine Erweiterung der E2-Basen.
    table = ANIONIC_NUCLEOPHILES + (
        NEUTRAL_NUCLEOPHILES if family == "sn1" else [("phenoxide", "[OX1-:3]c1ccccc1")]
    )
    others = [f for f in frags if f is not substrate]
    found = [(f, hit) for f in others if (hit := _match_nucleophile(f.mol, table))]
    if family == "sn2" and not found and any(_match_nucleophile(f.mol, NEUTRAL_NUCLEOPHILES)
                                             or f.mol.HasSubstructMatch(Chem.MolFromSmarts("[NX3,SX2]"))
                                             for f in others):
        raise UnsupportedSubstrates(
            f"SN2 here needs an anionic nucleophile from the list {_ANION_LIST}, phenoxide; "
            "a neutral nucleophile (water, alcohol, amine) is not drawn")
    if not found:
        allowed = _ANION_LIST + (", water, alcohol" if family == "sn1" else ", phenoxide")
        raise UnsupportedSubstrates(f"no supported nucleophile among the substrates (supported: {allowed})")
    if len(found) > 1:
        raise UnsupportedSubstrates("more than one nucleophile among the substrates; pass exactly one")
    unused = [f.label for f in others if f is not found[0][0]]
    if unused:
        raise UnsupportedSubstrates(f"'{unused[0]}' has no role in this mechanism")
    nuc_frag, (nuc_name, nu_idx) = found[0]
    return substrate, c_idx, x_idx, nuc_frag, nuc_name, nu_idx


def _neutral(mol: Chem.Mol, map_id: int) -> Chem.Mol:
    """Kopie mit neutralem Atom map_id, Wasserstoffzahl unverändert (kein Radikal, kein neues H)."""
    rw = Chem.RWMol(mol)
    atom = rw.GetAtomWithIdx(_idx(rw, map_id))
    atom.SetNumExplicitHs(atom.GetTotalNumHs())
    atom.SetNoImplicit(True)
    atom.SetFormalCharge(0)
    atom.SetNumRadicalElectrons(0)
    rw.UpdatePropertyCache(strict=False)
    return rw.GetMol()


def _carbon_class(mol: Chem.Mol, c_idx: int, x_idx: int) -> tuple[int, bool, bool]:
    """(Zahl der C-Nachbarn, benzylisch, allylisch) am Halogen-Kohlenstoff."""
    atom = mol.GetAtomWithIdx(c_idx)
    carbons = [n for n in atom.GetNeighbors() if n.GetSymbol() == "C" and n.GetIdx() != x_idx]
    benzylic = any(n.GetIsAromatic() for n in carbons)
    allylic = any(
        not n.GetIsAromatic() and any(
            b.GetBondType() == Chem.BondType.DOUBLE and b.GetOtherAtom(n).GetSymbol() == "C"
            for b in n.GetBonds())
        for n in carbons)
    return len(carbons), benzylic, allylic


# --- Anker (Lage des Reaktionszentrums je Schritt, in Bindungslängen) -----------------


def _ray(deg: float, r: float = 1.0) -> tuple[float, float]:
    return (round(r * math.cos(math.radians(deg)), 4), round(r * math.sin(math.radians(deg)), 4))


def _neighbours(mol: Chem.Mol, map_id: int, exclude: tuple[int, ...] = ()) -> list[int]:
    """Map-IDs der Schweratom-Nachbarn eines gemappten Atoms (sortiert, deterministisch)."""
    atom = mol.GetAtomWithIdx(_idx(mol, map_id))
    return sorted(n.GetAtomMapNum() for n in atom.GetNeighbors() if n.GetAtomMapNum() not in exclude)


def _fan(maps: list[int], angles: list[float]) -> dict[int, tuple[float, float]]:
    return {m: _ray(a) for m, a in zip(maps, angles)}


def _ring_pair(mol: Chem.Mol, centre: int, subs: list[int]) -> tuple[int, int] | None:
    """Zwei Substituenten, die mit dem Zentrum in einem Ring liegen (Map-IDs), sonst None."""
    c = _idx(mol, centre)
    for ring in Chem.GetSymmSSSR(mol):
        if c in ring:
            in_ring = [m for m in subs if _idx(mol, m) in ring]
            if len(in_ring) >= 2:
                return in_ring[0], in_ring[1]
    return None


def _fan_centre(mol: Chem.Mol, subs: list[int], angles: dict, ring_angles: dict) -> dict[int, tuple[float, float]]:
    """Substituenten des Reaktions-C auf ihre Winkel; liegt das Zentrum in einem Ring, bekommen die
    beiden Ring-Nachbarn ein eigenes Winkelpaar mit 120° Abstand.

    Ohne diese Ausnahme legte der Fächer die Ring-Nachbarn auf 90°/270° (Übergangszustand, 180°
    auseinander) oder 180°/270° (SN1, 90°) — RDKit faltete den Sechsring zum Bicyclus bzw. zog ein
    Ringatom gerade und beschriftete es mit „C“ (Kontaktbogen 05.11.2026).
    """
    pair = _ring_pair(mol, C, subs)
    if pair is None or len(subs) not in ring_angles:
        return _fan(subs, angles[len(subs)])
    pair_angles, rest_angles = ring_angles[len(subs)]
    rest = [m for m in subs if m not in pair]
    return {**_fan(list(pair), pair_angles), **_fan(rest, rest_angles)}


def _tail(mol: Chem.Mol, map_id: int, at: tuple[float, float], direction: float,
          exclude: tuple[int, ...] = (), tilt: float = 0.0) -> dict[int, tuple[float, float]]:
    """Angreifendes Atom bei `at`, sein erster Nachbar eine Bindung weiter in x-Richtung `direction`,
    um `tilt` Grad nach unten gekippt."""
    anchor = {map_id: at}
    nbrs = _neighbours(mol, map_id, exclude)
    if nbrs:
        dx, dy = _ray(-tilt)
        anchor[nbrs[0]] = (at[0] + direction * dx, at[1] + dy)
    return anchor


# Winkel der übrigen Substituenten am Reaktions-C (Abgangsgruppe/Nucleophil liegen auf der x-Achse)
_SN2_BEFORE = {0: [], 1: [120], 2: [120, 240]}  # Edukt: weg vom Rückseitenangriff
_SN2_TS = {0: [], 1: [90], 2: [90, 270]}  # Übergangszustand: planar, senkrecht zur Achse
_SN2_AFTER = {0: [], 1: [60], 2: [60, 300]}  # Produkt: Regenschirm umgeklappt (Walden)
_SN1 = {1: [180], 2: [120, 240], 3: [90, 180, 270]}
# Zentrum im Ring: (Winkel der zwei Ring-Nachbarn, Winkel der übrigen). Übergangszustand: der Ring
# steht über der Achse Nu···C···X (−x und +x sind besetzt); SN1: Ring nach links unten, der dritte
# Substituent nach oben, +x bleibt für Abgangsgruppe und Nucleophil frei.
_SN2_TS_RING = {2: ([30, 150], [])}
_SN1_RING = {3: ([150, 270], [90])}
# Carbokation sp²: 120° zwischen den Substituenten, die Lücke rechts (zwischen 330° und 90°) bleibt
# für den Angriff des Nucleophils frei. Das tetraedrische Zentrum oben (Edukt, Produkt) ist die
# übliche Projektion mit X bzw. Nu auf +x; T-förmig 90/90/180 am Kation las der Gutachter als
# falsche Geometrie (GELB, Etappe E). Zentrum im Ring: Ring nach unten, dritter Substituent oben.
_SN1_PLANAR = {1: [180], 2: [120, 240], 3: [90, 210, 330]}
_SN1_PLANAR_RING = {3: ([210, 330], [90])}


def _sn2(frags: list[_Frag]) -> list[MechanismStep]:
    substrate, c_idx, x_idx, nuc, _nuc_name, nu_idx = _halide_and_nucleophile(frags, "sn2")
    n_c, _benzylic, _allylic = _carbon_class(substrate.mol, c_idx, x_idx)
    if n_c >= 3:
        raise UnsupportedSubstrates(
            "tertiary halide — SN2 needs a methyl, primary or secondary alkyl halide; use sn1")
    # _carbon_class zählt nur C-Nachbarn; der Fächer unten kennt höchstens zwei
    # Substituenten gleich welchen Elements (CC(F)(F)Br endete in KeyError 3).
    if substrate.mol.GetAtomWithIdx(c_idx).GetDegree() - 1 > 2:
        raise UnsupportedSubstrates(
            "the reacting carbon carries three substituents besides the leaving group; "
            "SN2 is drawn for methyl, primary and secondary alkyl halides")
    nuc_m, sub_m = _assign_maps([(nuc.mol, {nu_idx: NU}), (substrate.mol, {c_idx: C, x_idx: X})])

    # Übergangszustand: Nucleophil und Abgangsgruppe neutral gezeichnet, je δ⁻ als Notiz
    # (partial_charges) — zwei volle Ladungen ergäben −2 statt −1 (Sichtung 05.11.2026, R2)
    ts = _cut(sub_m, C, X, {}, keep_h=(C, X))
    ts_c, ts_x = _frag_with(ts, C), _frag_with(ts, X)
    ts_nuc = _neutral(nuc_m, NU)
    ts_c.GetAtomWithIdx(_idx(ts_c, C)).SetChiralTag(Chem.ChiralType.CHI_UNSPECIFIED)
    product = _react("[C@:1]-[Cl,Br,I:2].[*-:3]>>[C@@:1]-[*+0:3].[*-:2]", [sub_m, nuc_m])
    prod = _frag_with(product, NU)
    leaving = _frag_with(product, X)
    # Konfiguration des Produktzentrums ausschreiben — der Keil allein ist keine Aussage
    # (Desktop-Abnahme 05.11.2026). Ohne @ in der Eingabe bleibt das Label ohne Deskriptor.
    label = "Products"
    if descriptor := cip_labels(prod).get(_idx(prod, C)):
        label += f", ({descriptor})"

    subs = _neighbours(sub_m, C, exclude=(X,))
    # Nur Kohlenstoff-/Heteroatom-Substituenten zählen für den Fächer (H ist implizit)
    before = {C: (0.0, 0.0), X: (1.0, 0.0), **_fan(subs, _SN2_BEFORE[len(subs)])}
    return [
        # Pfeile an den Edukten (Clayden Kap. 15): sie zeigen, was die Edukte tun; der
        # Übergangszustand ist das Ergebnis und trägt nur Teilbindungen (Gutachter GELB, Etappe E)
        MechanismStep(
            label="Reactants: backside attack",
            molecules=[_smi(sub_m), _smi(nuc_m)],
            arrows=[
                CurvedArrow(source=(NU, "lone_pair"), target=(C, "atom"), style="full"),
                CurvedArrow(source=(C, "bond_to", X), target=(X, "atom"), style="full"),
            ],
            anchors=[before, _tail(nuc_m, NU, (-2.6, 0.0), -1.0)],
        ),
        MechanismStep(
            label="Transition state",
            molecules=[_smi(ts_c), _smi(ts_nuc), _smi(ts_x)],
            arrows=[],
            is_transition_state=True,
            partial_bonds=[(NU, C), (C, X)],
            partial_charges={NU: "δ−", X: "δ−"},
            mol_gap=1.8,
            anchors=[
                {C: (0.0, 0.0), **_fan_centre(sub_m, subs, _SN2_TS, _SN2_TS_RING)},
                _tail(nuc_m, NU, (-2.0, 0.0), -1.0),
                {X: (2.0, 0.0)},
            ],
        ),
        MechanismStep(
            label=label, molecules=[_smi(prod), _smi(leaving)], arrows=[],
            anchors=[
                {C: (0.0, 0.0), **_fan(subs, _SN2_AFTER[len(subs)]),
                 **_tail(prod, NU, (-1.0, 0.0), -1.0, exclude=(C,))},
                {},
            ],
        ),
    ]


def _sn1(frags: list[_Frag]) -> list[MechanismStep]:
    substrate, c_idx, x_idx, nuc, _nuc_name, nu_idx = _halide_and_nucleophile(frags, "sn1")
    n_c, benzylic, allylic = _carbon_class(substrate.mol, c_idx, x_idx)
    if allylic:
        # Allylkation ist mesomer: Angriff an beiden Enden, zwei Produkte (OpenStax 11.5; Clayden
        # Kap. 15) — nur eines zu zeichnen wäre falsch. Gutachter-Befund Runde 3, 05.11.2026.
        # Steht vor der Tertiär-Prüfung: allylisch schlägt tertiär.
        raise UnsupportedSubstrates(
            "allylic halide — the allyl cation is delocalised and the nucleophile attacks at both "
            "ends (allylic rearrangement, two products); that is not drawn. Use a tertiary or "
            "benzylic halide, or generate_reaction for the overall equation")
    if n_c < 3 and not benzylic:
        raise UnsupportedSubstrates(
            "SN1 needs a tertiary or benzylic halide (a carbocation that is stabilised); "
            "for a methyl, primary or secondary alkyl halide use sn2")
    neutral = nuc.mol.GetAtomWithIdx(nu_idx).GetFormalCharge() == 0
    # Neutrales Nucleophil = Lösungsmittel: ein zweites Molekül davon nimmt im letzten Schritt das
    # Proton auf (Clayden Kap. 15; OpenStax 11.4) — kein freies H⁺ (Gutachter GELB, Etappe E2)
    sub_m, nuc_m, *solvent = _assign_maps(
        [(substrate.mol, {c_idx: C, x_idx: X}), (nuc.mol, {nu_idx: NU})]
        + ([(nuc.mol, {nu_idx: BASE})] if neutral else []))

    cation_parts = _cut(sub_m, C, X, {C: +1, X: -1})
    cation, halide = _frag_with(cation_parts, C), _frag_with(cation_parts, X)
    oxonium = None
    if neutral:
        # Wasser/Alkohol: der Angriff gibt das Oxonium-Ion, erst die Deprotonierung das Produkt
        # (Clayden Kap. 15; OpenStax 11.4) — Sichtung 05.11.2026 (R4). Das abgehende H ist ein
        # eigenes Atom, damit der Pfeil der Deprotonierung eine Bindung als Quelle hat; ein
        # zweites H (Wasser) steht dann ebenfalls als Atom, nicht als „OH⁺“ plus loses H.
        oxonium = _explicit_h(_react("[C+:1].[O:3]>>[C+0:1]-[O+:3]", [Chem.Mol(cation), nuc_m])[0], NU, H_LEAVING)
        if oxonium.GetAtomWithIdx(_idx(oxonium, NU)).GetTotalNumHs():
            oxonium = _explicit_h(oxonium, NU, H_OTHER)
            product = _implicit_h(_drop_h(oxonium, H_LEAVING, NU), H_OTHER)
        else:
            product = _drop_h(oxonium, H_LEAVING, NU)
        base = solvent[0]
        base_h = _protonate(base, BASE)
    else:
        product = _react("[C+:1].[*:3]>>[C+0:1]-[*+0:3]", [Chem.Mol(cation), nuc_m])[0]
    for atom in product.GetAtoms():
        if atom.GetAtomMapNum() == C:
            atom.SetChiralTag(Chem.ChiralType.CHI_UNSPECIFIED)
    stereogenic = any(
        idx == _idx(product, C)
        for idx, _ in Chem.FindMolChiralCenters(unmapped(product), includeUnassigned=True,
                                             useLegacyImplementation=False))

    label = "Products" if neutral else "Product"
    if stereogenic:
        label += ", racemic"
    subs = _neighbours(sub_m, C, exclude=(X,))
    centre = {C: (0.0, 0.0), **_fan_centre(sub_m, subs, _SN1, _SN1_RING)}
    planar = {C: (0.0, 0.0), **_fan_centre(sub_m, subs, _SN1_PLANAR, _SN1_PLANAR_RING)}
    product_anchor = {**centre, **_tail(product, NU, (1.0, 0.0), 1.0, exclude=(C,))}
    if neutral:
        # Oxonium: R′ (Alkohol) bzw. das zweite H nach rechts oben, das abgehende H nach rechts
        # unten — der Pfeil O–H → O hat so eine freie Seite und kreuzt die neue C–O-Bindung nicht.
        # Das Lösungsmolekül steht rechts unter dem abgehenden H, sein O-Paar greift es an.
        ox_anchor = {**centre, **_tail(oxonium, NU, (1.0, 0.0), 1.0, exclude=(C, H_LEAVING), tilt=-60.0),
                     H_LEAVING: (1.5, -0.866)}
        base_anchor = _tail(base, BASE, (2.9, -1.6), 1.0)
        last = [
            MechanismStep(
                label="Oxonium ion: deprotonation by the solvent",
                molecules=[_smi(oxonium), _smi(base), _smi(halide)],
                arrows=[
                    CurvedArrow(source=(BASE, "lone_pair"), target=(H_LEAVING, "atom"), style="full"),
                    CurvedArrow(source=(H_LEAVING, "bond_to", NU), target=(NU, "atom"), style="full"),
                ],
                anchors=[ox_anchor, base_anchor, {}],
            ),
            MechanismStep(
                label=label, molecules=[_smi(product), _smi(halide), _smi(base_h)], arrows=[],
                anchors=[product_anchor, {}, {}],
            ),
        ]
    else:
        last = [
            MechanismStep(
                label=label, molecules=[_smi(product), _smi(halide)], arrows=[],
                anchors=[product_anchor, {}],
            ),
        ]
    return [
        MechanismStep(
            label="Reactants", molecules=[_smi(sub_m), _smi(nuc_m)], arrows=[],
            anchors=[{**centre, X: (1.0, 0.0)}, {}],
        ),
        MechanismStep(
            label="Leaving group departs",
            molecules=[_smi(sub_m)],
            arrows=[CurvedArrow(source=(C, "bond_to", X), target=(X, "atom"), style="full")],
            anchors=[{**centre, X: (1.0, 0.0)}],
        ),
        MechanismStep(
            label="Carbocation (intermediate)", molecules=[_smi(cation), _smi(halide)], arrows=[],
            anchors=[planar, {X: (2.6, 0.0)}],
        ),
        MechanismStep(
            label="Nucleophilic attack",
            molecules=[_smi(cation), _smi(nuc_m), _smi(halide)],  # X⁻ läuft mit (Ladung 0 je Bild)
            arrows=[CurvedArrow(source=(NU, "lone_pair"), target=(C, "atom"), style="full")],
            # Nachbar schräg nach unten: RDKit setzt die Ladung oben rechts an das angreifende Atom,
            # eine waagrechte Bindung nach rechts lief durch das „⁻“ von C⁻≡N (Kontaktbogen 05.11.)
            anchors=[planar, _tail(nuc_m, NU, (2.6, 0.0), 1.0, tilt=40.0), {}],
        ),
        *last,
    ]


# --- Fischer -----------------------------------------------------------------------


def _fischer(frags: list[_Frag]) -> list[MechanismStep]:
    frags = [f for f in frags if Chem.MolToSmiles(f.mol) not in _CATALYSTS]
    acids = [f for f in frags if f.mol.HasSubstructMatch(_ACID)]
    if not acids:
        raise UnsupportedSubstrates("no carboxylic acid (–COOH) among the substrates")
    if len(acids) > 1:
        raise UnsupportedSubstrates("more than one carboxylic acid among the substrates; pass exactly one")
    acid = acids[0]
    acid_hits = acid.mol.GetSubstructMatches(_ACID)
    if len(acid_hits) > 1:
        raise UnsupportedSubstrates(
            "the acid has more than one COOH group; pass a carboxylic acid with exactly one")
    others = [f for f in frags if f is not acid]
    if not others:
        raise UnsupportedSubstrates(
            "needs two separate molecules, a carboxylic acid and an alcohol "
            "(an intramolecular ester/lactone is not drawn)")
    alcohols = [f for f in others if f.mol.HasSubstructMatch(_ALCOHOL)]
    if not alcohols:
        if any(f.mol.HasSubstructMatch(_PHENOL) for f in others):
            raise UnsupportedSubstrates(
                "a phenol is not esterified by the Fischer mechanism; needs a primary or secondary alcohol")
        raise UnsupportedSubstrates("no alcohol among the substrates (needs a primary or secondary alcohol)")
    if len(alcohols) > 1:
        raise UnsupportedSubstrates("more than one alcohol among the substrates; pass exactly one")
    alcohol = alcohols[0]
    unused = [f.label for f in others if f is not alcohol]
    if unused:
        raise UnsupportedSubstrates(f"'{unused[0]}' has no role in this mechanism")
    alc_hits = alcohol.mol.GetSubstructMatches(_ALCOHOL)
    if len(alc_hits) > 1:
        raise UnsupportedSubstrates("the alcohol has more than one OH group; pass an alcohol with exactly one")
    o_idx, c_idx = alc_hits[0]
    if alcohol.mol.GetAtomWithIdx(c_idx).GetTotalNumHs() == 0:
        raise UnsupportedSubstrates(
            "tertiary alcohol — the Fischer esterification needs a primary or secondary alcohol "
            "(a tertiary one eliminates instead)")

    c1, o2, o3 = acid_hits[0]
    # Zweite Kopie des Alkohols = Lösungsmittel: sie überträgt die Protonen (Map BASE am O)
    acid_m, alc_m, base = _assign_maps([
        (acid.mol, {c1: C_ACID, o2: O_CARBONYL, o3: O_HYDROXY}),
        (alcohol.mol, {o_idx: O_ALCOHOL}),
        (alcohol.mol, {o_idx: BASE}),
    ])
    proton = Chem.MolFromSmiles(f"[H+:{H_PLUS}]")

    # Protonierte Säure, gezeichnet als Carbokation-Grenzformel C⁺(OH)₂ (Design (b), (g)9)
    cation = _react("[C:1]=[O:2].[H+]>>[C+:1]-[O+0:2]", [acid_m, proton])[0]
    # Angriff des Alkohols: Oxonium am Alkohol-O, dessen H als eigenes Atom (wandert gleich weiter)
    oxonium = _explicit_h(_react("[C+:1].[O:4]>>[C+0:1]-[O+:4]", [cation, alc_m])[0], O_ALCOHOL, H_MOVING)
    # Protonentransfer in zwei Schritten über ein Alkoholmolekül (Clayden Kap. 10; Gutachter GELB,
    # Etappe E2): der Alkohol holt das H vom Oxonium (→ neutrales Tetraeder-Intermediat + ROH₂⁺),
    # dann holt das OH es vom ROH₂⁺ (→ OH₂⁺, Abgangsgruppe Wasser). Am ROH₂⁺ stehen beide H als
    # Atome — das wandernde ist Pfeilziel, und ein gezeichnetes H heißt: alle H gezeichnet.
    tetra = _drop_h(oxonium, H_MOVING, O_ALCOHOL)
    base_h = _explicit_h(_explicit_h(_protonate(base, BASE), BASE, H_MOVING), BASE, H_OTHER)
    # In der Wasserabspaltung trägt kein Pfeil mehr das gewanderte H: es ist implizit („OH₂⁺“),
    # sonst landet der Pfeil der Wasserabspaltung auf seiner Bindung (Kontaktbogen 05.11.2026)
    water_on = _protonate(tetra, O_HYDROXY)
    # Wasser geht, O2 bildet C=O⁺H zurück: protonierter Ester (H an O2 als Atom, es geht im nächsten Schritt)
    prot_ester, water = _lose_water(water_on)
    ester = _deprotonate(prot_ester)
    # Das Katalysator-Proton landet am Lösungsmittel: ROH₂⁺ (implizite H, kein Pfeil mehr daran)
    base_end = _protonate(base, BASE)

    rest = _neighbours(acid_m, C_ACID, exclude=(O_CARBONYL, O_HYDROXY))
    r = {rest[0]: (-1.0, 0.0)} if rest else {}
    trigonal = {C_ACID: (0.0, 0.0), **r, O_CARBONYL: _ray(60), O_HYDROXY: _ray(-60)}
    # Tetraedrisch: O2 oben, O3 unten, Alkohol-O rechts; das wandernde H sitzt unter dem Alkohol-O,
    # neben O3 — beide Protonentransfer-Pfeile bleiben kurz.
    tetra_anchor = {C_ACID: (0.0, 0.0), **r, O_CARBONYL: (0.0, 1.0), O_HYDROXY: (0.0, -1.0),
                    **_tail(oxonium, O_ALCOHOL, (1.0, 0.0), 1.0, exclude=(C_ACID, H_MOVING))}
    o2 = _ray(60)
    ester_anchor = {C_ACID: (0.0, 0.0), **r, O_CARBONYL: o2, O_ALCOHOL: _ray(-60),
                    **_tail(ester, O_ALCOHOL, _ray(-60), 1.0, exclude=(C_ACID,))}
    # Lösungsmittel-Alkohol unter dem Tetraeder, auf der Seite des kleineren Rests: rechts liegt der
    # Alkoholrest R′, links der Säurerest R. Benzylalkohol rechts schob das Lösungsmittel so weit
    # nach außen, dass der Pfeil durch den Ring lief (Kontaktbogen E2, 06.11.2026).
    heavy = lambda mol: mol.GetNumHeavyAtoms()  # noqa: E731
    side = -1.0 if heavy(alcohol.mol) - 1 > heavy(acid.mol) - 3 else 1.0
    base_low = _tail(base, BASE, (2.2, -1.9) if side > 0 else (0.0, -2.4), side)
    base_high = _tail(base, BASE, (o2[0] * 2.0 + 1.2, o2[1] * 2.0 + 0.6), 1.0)
    # ROH₂⁺ gibt sein H an O3 (unten): das H zwischen O3 und dem Lösungsmittel-O
    base_h_anchor = {**_tail(base_h, BASE, (1.3 * side, -1.9), side, exclude=(H_MOVING, H_OTHER)),
                     H_MOVING: (0.4 * side, -1.9)}
    return [
        MechanismStep(
            label="Reactants", molecules=[_smi(acid_m), _smi(alc_m), _smi(proton)], arrows=[],
            anchors=[trigonal, {}, {}],
        ),
        MechanismStep(
            label="Protonation of the carbonyl group",
            molecules=[_smi(acid_m), _smi(proton)],
            arrows=[CurvedArrow(source=(O_CARBONYL, "lone_pair"), target=(H_PLUS, "atom"), style="full")],
            anchors=[trigonal, {H_PLUS: (o2[0] * 2.5, o2[1] * 2.5)}],
        ),
        MechanismStep(
            label="Nucleophilic attack of the alcohol",
            molecules=[_smi(cation), _smi(alc_m)],
            arrows=[CurvedArrow(source=(O_ALCOHOL, "lone_pair"), target=(C_ACID, "atom"), style="full")],
            anchors=[trigonal, _tail(alc_m, O_ALCOHOL, (2.4, 0.0), 1.0)],
        ),
        MechanismStep(
            label="Deprotonation by the alcohol",
            molecules=[_smi(oxonium), _smi(base)],
            arrows=[
                CurvedArrow(source=(BASE, "lone_pair"), target=(H_MOVING, "atom"), style="full"),
                CurvedArrow(source=(H_MOVING, "bond_to", O_ALCOHOL), target=(O_ALCOHOL, "atom"), style="full"),
            ],
            anchors=[{**tetra_anchor, H_MOVING: (1.0, -1.0)}, base_low],
        ),
        MechanismStep(
            label="Protonation of an OH group",
            molecules=[_smi(tetra), _smi(base_h)],
            arrows=[
                CurvedArrow(source=(O_HYDROXY, "lone_pair"), target=(H_MOVING, "atom"), style="full"),
                CurvedArrow(source=(H_MOVING, "bond_to", BASE), target=(BASE, "atom"), style="full"),
            ],
            anchors=[tetra_anchor, base_h_anchor],
        ),
        MechanismStep(
            label="Loss of water",
            molecules=[_smi(water_on), _smi(base)],
            arrows=[
                CurvedArrow(source=(C_ACID, "bond_to", O_HYDROXY), target=(O_HYDROXY, "atom"), style="full"),
                CurvedArrow(source=(O_CARBONYL, "lone_pair"), target=(C_ACID, "bond_to", O_CARBONYL), style="full"),
            ],
            anchors=[tetra_anchor, {}],
        ),
        MechanismStep(
            label="Deprotonation (catalyst regenerated)",
            molecules=[_smi(prot_ester), _smi(base), _smi(water)],
            arrows=[
                CurvedArrow(source=(BASE, "lone_pair"), target=(H_PLUS, "atom"), style="full"),
                CurvedArrow(source=(H_PLUS, "bond_to", O_CARBONYL), target=(O_CARBONYL, "atom"), style="full"),
            ],
            anchors=[{**ester_anchor, H_PLUS: (o2[0] * 2.0, o2[1] * 2.0)}, base_high, {}],
        ),
        MechanismStep(
            # ROH₂⁺ ist das zurückgebildete Katalysator-H⁺, im Alkohol gelöst (Gutachter E2)
            label="Products (ROH₂⁺ = catalyst H⁺)", molecules=[_smi(ester), _smi(water), _smi(base_end)],
            anchors=[ester_anchor, {}, {}], arrows=[],
        ),
    ]


# Das H, das im Protonentransfer vom Alkohol-O zum OH wandert (als Atom gezeichnet)
H_MOVING = 8
# SN1 mit Wasser/Alkohol: das H, das das Oxonium-Ion als H⁺ verlässt (als Atom gezeichnet)
H_LEAVING = 9
# SN1 mit Wasser: das zweite H am Oxonium-O (als Atom gezeichnet, damit es nicht „OH⁺“ plus H heißt)
H_OTHER = 10
# O des Lösungsmittelmoleküls, das ein Proton aufnimmt (SN1 mit Wasser/Alkohol)
BASE = 5


def _protonate(mol: Chem.Mol, map_id: int) -> Chem.Mol:
    """Atom map_id nimmt ein Proton auf: ein H mehr, Ladung +1 (H₂O → H₃O⁺, ROH → ROH₂⁺)."""
    rw = Chem.RWMol(mol)
    atom = rw.GetAtomWithIdx(_idx(rw, map_id))
    _set_hs(atom, atom.GetTotalNumHs() + 1, atom.GetFormalCharge() + 1)
    return _sanitize(rw)


def _drop_h(mol: Chem.Mol, h_map: int, heavy_map: int) -> Chem.Mol:
    """Das gezeichnete H geht als H⁺: Atom weg, sein Partner wird neutral, übrige H bleiben."""
    rw = Chem.RWMol(mol)
    heavy = rw.GetAtomWithIdx(_idx(rw, heavy_map))
    n_h = heavy.GetNumExplicitHs() + heavy.GetNumImplicitHs()
    rw.RemoveAtom(_idx(rw, h_map))
    _set_hs(rw.GetAtomWithIdx(_idx(rw, heavy_map)), n_h, 0)
    return _sanitize(rw)


def _explicit_h(mol: Chem.Mol, heavy_map: int, h_map: int) -> Chem.Mol:
    """Ein H am Atom heavy_map als eigenes, gemapptes Atom — ein Pfeil braucht ein Ziel mit Koordinaten."""
    rw = Chem.RWMol(mol)
    heavy = rw.GetAtomWithIdx(_idx(rw, heavy_map))
    n_h = heavy.GetTotalNumHs()
    if n_h < 1:
        raise MechanismBuildError(f"atom map {heavy_map} has no hydrogen to draw")
    h = Chem.Atom(1)
    h.SetAtomMapNum(h_map)
    h_idx = rw.AddAtom(h)
    rw.AddBond(heavy.GetIdx(), h_idx, Chem.BondType.SINGLE)
    heavy.SetNumExplicitHs(n_h - 1)
    heavy.SetNoImplicit(True)
    return _sanitize(rw)


def _implicit_h(mol: Chem.Mol, h_map: int) -> Chem.Mol:
    """Gezeichnetes H-Atom wieder in die H-Zahl seines Nachbarn falten."""
    rw = Chem.RWMol(mol)
    h = rw.GetAtomWithIdx(_idx(rw, h_map))
    heavy = h.GetNeighbors()[0]
    n_h = heavy.GetTotalNumHs()
    heavy.SetNumExplicitHs(n_h + 1)
    heavy.SetNoImplicit(True)
    rw.RemoveAtom(h.GetIdx())
    return _sanitize(rw)


def _sanitize(rw: Chem.RWMol) -> Chem.Mol:
    mol = rw.GetMol()
    try:
        Chem.SanitizeMol(mol)
    except Exception as exc:  # noqa: BLE001 — jeder RDKit-Fehler heißt: Vorlage zeichnen
        raise MechanismBuildError(f"intermediate failed sanitization: {exc}") from exc
    return mol


def _set_hs(atom: Chem.Atom, n: int, charge: int) -> None:
    atom.SetFormalCharge(charge)
    atom.SetNumExplicitHs(n)
    atom.SetNoImplicit(True)


def _move_h(mol: Chem.Mol, h_map: int, from_map: int, to_map: int) -> Chem.Mol:
    """Protonentransfer: das gezeichnete H wechselt von from (wird neutral) zu to (wird +1)."""
    rw = Chem.RWMol(mol)
    h, a, b = _idx(rw, h_map), _idx(rw, from_map), _idx(rw, to_map)
    src, dst = rw.GetAtomWithIdx(a), rw.GetAtomWithIdx(b)
    # Implizite H vor dem Umbau zählen (danach ist der Valenz-Cache ungültig); das gezeichnete H
    # ist ein Atom und zählt nicht mit
    src_h, dst_h = src.GetNumExplicitHs() + src.GetNumImplicitHs(), dst.GetNumExplicitHs() + dst.GetNumImplicitHs()
    rw.RemoveBond(h, a)
    rw.AddBond(h, b, Chem.BondType.SINGLE)
    _set_hs(src, src_h, 0)
    _set_hs(dst, dst_h, +1)
    return _sanitize(rw)


def _lose_water(mol: Chem.Mol) -> tuple[Chem.Mol, Chem.Mol]:
    """C–OH₂⁺ bricht: Wasser geht neutral, O2 bildet die C=O⁺H-Doppelbindung (H als Atom H_PLUS)."""
    rw = Chem.RWMol(mol)
    c, o2, o3 = _idx(rw, C_ACID), _idx(rw, O_CARBONYL), _idx(rw, O_HYDROXY)
    rw.RemoveBond(c, o3)
    rw.GetBondBetweenAtoms(c, o2).SetBondType(Chem.BondType.DOUBLE)
    o2_atom = rw.GetAtomWithIdx(o2)
    _set_hs(o2_atom, 0, +1)
    h = Chem.Atom(1)
    h.SetAtomMapNum(H_PLUS)
    rw.AddBond(o2, rw.AddAtom(h), Chem.BondType.SINGLE)
    _set_hs(rw.GetAtomWithIdx(o3), 2, 0)
    whole = _sanitize(rw)
    frags = Chem.GetMolFrags(whole, asMols=True)
    return _frag_with(list(frags), C_ACID), _frag_with(list(frags), O_HYDROXY)


def _deprotonate(mol: Chem.Mol) -> Chem.Mol:
    """Protonierter Ester → Ester: das H-Atom an O2 geht als H⁺."""
    rw = Chem.RWMol(mol)
    rw.RemoveAtom(_idx(rw, H_PLUS))
    _set_hs(rw.GetAtomWithIdx(_idx(rw, O_CARBONYL)), 0, 0)
    return _sanitize(rw)


# --- Addition von HX an Alkene, Eliminierung E2/E1 (11.12.2026) ------------------------------
# Quellen (gegengelesen 11.12.2026):
# - IUPAC Gold Book „Markownikoff rule“ (M03707, doi:10.1351/goldbook.M03707), „Saytzeff rule“
#   (S05481, doi:10.1351/goldbook.S05481, PAC 1994, 66, 1077, S. 1162) und „Hofmann rule“
#   (H02830, PAC 1994, 66, 1077, S. 1121).
# - OpenStax *Organic Chemistry* (McMurry, 2023): 7.7 (HBr + 2-Methylpropen in zwei Schritten
#   über das Carbeniumion, Abb. 7.8), 7.8 (Markownikoff; gleich substituierte Enden → Gemisch),
#   11.7 (Zaitsev), 11.8 (E2: ein Schritt, OH⁻/RO⁻, antiperiplanar), 11.10 (E1: Ionisierung, dann
#   Verlust von H⁺; SN1 und E1 laufen zusammen), 11.12 (primär: SN2, E2 nur mit sperriger Base;
#   sekundär + starke Base: E2 überwiegt; tertiär neutral: SN1 + E1).
# - Sperrige Base → Hofmann-Produkt: X. Liu, *Organic Chemistry I* (LibreTexts/KPU), 8.1.
# - Peroxid-Effekt nur bei HBr: W. Reusch, *Virtual Textbook of Organic Chemistry* (LibreTexts),
#   „Addition of Radicals to Alkenes“.
# Die Bezeichnungen E1/E2 stehen NICHT im IUPAC-Glossar PAC 1994, 66, 1077 — es schließt die
# Mechanismus-Symbole (SN1 usw.) ausdrücklich aus; sie folgen OpenStax 11.7/11.8/11.10.

# Map-IDs: CB = β-C (E1/E2) bzw. das Alken-C, das bei der HX-Addition das H bekommt; HB = dessen
# reagierendes H; H_CB = weitere H am β-C, als Atome gezeichnet (ein gezeichnetes H heißt: alle
# H dieses Atoms gezeichnet, tests/test_mechanism_substrate.py).
CB, HB = 11, 12
H_CB = (13, 14)

_HX_SYMBOLS = ("Cl", "Br", "I")
_C_EQ_C = Chem.MolFromSmarts("[#6;!a]=[#6;!a]")
_C_TRIPLE = Chem.MolFromSmarts("[#6]#[#6]")


def _is_hx(mol: Chem.Mol) -> bool:
    if mol.GetNumAtoms() != 1:
        return False
    atom = mol.GetAtomWithIdx(0)
    return atom.GetSymbol() in _HX_SYMBOLS and atom.GetFormalCharge() == 0 and atom.GetTotalNumHs() == 1


def _cation_rank(mol: Chem.Mol, c_idx: int) -> int:
    """Stabilität eines Kations am Atom c: je C-Nachbar 1, ein aromatischer Nachbar zählt doppelt
    (benzylisch ≈ tertiär). Das ist die Reihenfolge, die OpenStax 7.9/11.5 angibt — kein Energiewert."""
    return sum(2 if n.GetIsAromatic() else 1 for n in mol.GetAtomWithIdx(c_idx).GetNeighbors()
               if n.GetAtomicNum() == 6)


def _shift_would_help(mol: Chem.Mol, c_idx: int, skip: int) -> bool:
    """Würde eine 1,2-H- oder 1,2-Methylverschiebung das sekundäre Kation an c verbessern?"""
    for n in mol.GetAtomWithIdx(c_idx).GetNeighbors():
        if n.GetIdx() == skip or n.GetAtomicNum() != 6 or n.GetIsAromatic():
            continue
        carbons = [m for m in n.GetNeighbors() if m.GetAtomicNum() == 6]
        if n.GetTotalNumHs() and (len(carbons) >= 3 or any(m.GetIsAromatic() for m in carbons)):
            return True  # Hydridverschiebung → tertiäres bzw. benzylisches Kation
        if not n.GetTotalNumHs() and len(carbons) == 4:
            return True  # Methylverschiebung → tertiäres Kation
    return False


def _clear_stereo_around(rw: Chem.RWMol, idxs: tuple[int, ...]) -> None:
    """E/Z-Angabe einer Doppelbindung zwischen idxs und die Richtungsbindungen daneben löschen."""
    for bond in rw.GetBonds():
        if bond.GetBeginAtomIdx() in idxs or bond.GetEndAtomIdx() in idxs:
            bond.SetBondDir(Chem.BondDir.NONE)
            bond.SetStereo(Chem.BondStereo.STEREONONE)
    for i in idxs:
        rw.GetAtomWithIdx(i).SetChiralTag(Chem.ChiralType.CHI_UNSPECIFIED)


def _stereogenic(mol: Chem.Mol, map_id: int) -> bool:
    return any(idx == _idx(mol, map_id) for idx, _ in Chem.FindMolChiralCenters(
        unmapped(mol), includeUnassigned=True, useLegacyImplementation=False))


def _alkene_and_hx(frags: list[_Frag]):
    hx = [f for f in frags if _is_hx(f.mol)]
    if not hx:
        raise UnsupportedSubstrates("no hydrogen halide (HCl, HBr or HI) among the substrates; "
                                    "HF and water are not drawn")
    if len(hx) > 1:
        raise UnsupportedSubstrates("more than one hydrogen halide; pass exactly one hydrogen halide")
    others = [f for f in frags if f is not hx[0]]
    alkenes = [f for f in others if f.mol.HasSubstructMatch(_C_EQ_C)]
    if not alkenes:
        raise UnsupportedSubstrates("needs an alkene (one C=C double bond); alkynes and arenes are not drawn")
    if len(alkenes) > 1:
        raise UnsupportedSubstrates("more than one alkene among the substrates; pass exactly one")
    alkene = alkenes[0]
    unused = [f.label for f in others if f is not alkene]
    if unused:
        raise UnsupportedSubstrates(f"'{unused[0]}' has no role in this mechanism")
    mol = alkene.mol
    hits = mol.GetSubstructMatches(_C_EQ_C)
    if len(hits) > 1 or mol.HasSubstructMatch(_C_TRIPLE):
        if any(mol.GetBondBetweenAtoms(*h).GetIsConjugated() for h in hits):
            raise UnsupportedSubstrates(
                "conjugated double bonds — the allylic cation adds the halide at either end "
                "(1,2- and 1,4-addition); that is not drawn")
        raise UnsupportedSubstrates("the alkene has more than one C=C or C≡C; pass one with exactly one C=C")
    a, b = hits[0]
    for i in (a, b):
        atom = mol.GetAtomWithIdx(i)
        if any(n.GetAtomicNum() != 6 for n in atom.GetNeighbors()):
            raise UnsupportedSubstrates(
                "the C=C carbons must carry only carbon and hydrogen (no enol ether, vinyl halide or enamine)")
        if any(n.GetIdx() not in (a, b) and not n.GetIsAromatic()
               and any(bd.GetBondTypeAsDouble() > 1 for bd in n.GetBonds()) for n in atom.GetNeighbors()):
            raise UnsupportedSubstrates(
                "conjugated double bonds — the allylic cation adds the halide at either end "
                "(1,2- and 1,4-addition); that is not drawn")
    return alkene, a, b, hx[0]


def _addition_product(alkene: Chem.Mol, c_idx: int, cb_idx: int, x_sym: str) -> str:
    """Produkt-SMILES ohne Maps (Vergleich der beiden Orientierungen)."""
    rw = Chem.RWMol(alkene)
    _clear_stereo_around(rw, (c_idx, cb_idx))
    rw.GetBondBetweenAtoms(c_idx, cb_idx).SetBondType(Chem.BondType.SINGLE)
    x = rw.AddAtom(Chem.Atom(x_sym))
    rw.AddBond(c_idx, x, Chem.BondType.SINGLE)
    for atom in rw.GetAtoms():
        atom.SetNoImplicit(False)
        atom.SetNumExplicitHs(0)
    mol = rw.GetMol()
    Chem.SanitizeMol(mol)
    return Chem.MolToSmiles(unmapped(mol), isomericSmiles=False)


def _addition_hx(frags: list[_Frag]) -> list[MechanismStep]:
    alkene, a, b, hx = _alkene_and_hx(frags)
    mol = alkene.mol
    x_sym = hx.mol.GetAtomWithIdx(0).GetSymbol()
    ra, rb = _cation_rank(mol, a), _cation_rank(mol, b)
    if max(ra, rb) <= 1:
        raise UnsupportedSubstrates("both ends of the C=C would give a primary carbocation; that is not drawn")
    if ra == rb and _addition_product(mol, a, b, x_sym) != _addition_product(mol, b, a, x_sym):
        raise UnsupportedSubstrates(
            "both C=C carbons carry the same number of alkyl groups, so H adds to either end and a "
            "mixture of two products forms; that is not drawn")
    # Markownikoff (Gold Book M03707): das Kation entsteht am stabileren Ende, H geht ans andere
    c_idx, cb_idx = (a, b) if ra >= rb else (b, a)
    if max(ra, rb) == 2 and _shift_would_help(mol, c_idx, cb_idx):
        raise UnsupportedSubstrates(
            "the secondary carbocation would rearrange by a 1,2-hydride or 1,2-methyl shift to a more "
            "stable one (carbocation rearrangement); that is not drawn")

    alk_m, hx_m = _assign_maps([(mol, {c_idx: C, cb_idx: CB}), (hx.mol, {0: X})])
    hx_m = _explicit_h(hx_m, X, HB)

    # Kation: π-Bindung wird einfach, CB trägt das neue H (implizit — kein Pfeil zeigt mehr darauf)
    rw = Chem.RWMol(alk_m)
    c, cb = _idx(rw, C), _idx(rw, CB)
    n_c, n_cb = rw.GetAtomWithIdx(c).GetTotalNumHs(), rw.GetAtomWithIdx(cb).GetTotalNumHs()
    _clear_stereo_around(rw, (c, cb))
    rw.GetBondBetweenAtoms(c, cb).SetBondType(Chem.BondType.SINGLE)
    _set_hs(rw.GetAtomWithIdx(cb), n_cb + 1, 0)
    _set_hs(rw.GetAtomWithIdx(c), n_c, +1)
    cation = _sanitize(rw)
    halide = Chem.MolFromSmiles(f"[{x_sym}-:{X}]")
    both = Chem.RWMol(Chem.CombineMols(cation, halide))
    both.AddBond(_idx(both, C), _idx(both, X), Chem.BondType.SINGLE)
    _set_hs(both.GetAtomWithIdx(_idx(both, C)), n_c, 0)
    both.GetAtomWithIdx(_idx(both, X)).SetFormalCharge(0)
    product = _sanitize(both)

    label = "Product (Markovnikov orientation)"
    if _stereogenic(product, C):
        label += ", racemic"

    # Lage: C=C waagrecht (C rechts im Ursprung, CB links), H–X senkrecht über der Bindung. Liegen
    # C und CB in einem Ring, sitzt der Ring unten (Winkel 300°/240°), oben bleibt frei für H–X.
    c_subs = _neighbours(alk_m, C, exclude=(CB,))
    cb_subs = _neighbours(alk_m, CB, exclude=(C,))
    c_angles, cb_angles = _sp2_slots(alk_m, c_subs, [300, 60], C, CB), _sp2_slots(alk_m, cb_subs, [240, 120], CB, C)
    frame = {C: (0.0, 0.0), CB: (-1.0, 0.0), **c_angles,
             **{m: (p[0] - 1.0, p[1]) for m, p in cb_angles.items()}}
    return [
        MechanismStep(
            label="Reactants: the π bond attacks H–X",
            molecules=[_smi(alk_m), _smi(hx_m)],
            arrows=[
                CurvedArrow(source=(CB, "bond_to", C), target=(HB, "atom"), style="full"),
                CurvedArrow(source=(HB, "bond_to", X), target=(X, "atom"), style="full"),
            ],
            anchors=[frame, {HB: (-0.5, 1.6), X: (-0.5, 2.6)}],
        ),
        MechanismStep(
            label="Carbocation (intermediate): the halide attacks",
            molecules=[_smi(cation), _smi(halide)],
            arrows=[CurvedArrow(source=(X, "lone_pair"), target=(C, "atom"), style="full")],
            anchors=[frame, {X: (2.2, 0.0)}],
        ),
        MechanismStep(label=label, molecules=[_smi(product)], arrows=[],
                      anchors=[{**frame, X: (1.0, 0.0)}]),
    ]


def _one_halide(frags: list[_Frag]) -> tuple[_Frag, int, int]:
    """Genau ein Alkylhalogenid mit genau einer Abgangsgruppe: (Fragment, Index C, Index X)."""
    halides = [f for f in frags if f.mol.HasSubstructMatch(_HALIDE)]
    if not halides:
        if any(f.mol.HasSubstructMatch(_C_F) for f in frags):
            raise UnsupportedSubstrates("fluoride is not a leaving group here; use an alkyl chloride, bromide or iodide")
        if any(f.mol.HasSubstructMatch(_ANY_C_HALOGEN) for f in frags):
            raise UnsupportedSubstrates("needs an alkyl halide (Cl, Br or I on an sp3 carbon); aryl and vinyl "
                                        "halides are not drawn")
        raise UnsupportedSubstrates("no alkyl halide (Cl, Br or I on an sp3 carbon) among the substrates")
    if len(halides) > 1:
        raise UnsupportedSubstrates("more than one alkyl halide among the substrates; pass exactly one")
    matches = halides[0].mol.GetSubstructMatches(_HALIDE)
    if len(matches) > 1:
        raise UnsupportedSubstrates("the substrate has more than one leaving group; pass a halide with exactly one")
    return halides[0], matches[0][0], matches[0][1]


def _beta_carbons(mol: Chem.Mol, c_idx: int, x_idx: int) -> list[int]:
    """sp³-Nachbar-C mit mindestens einem H (β-H), keine Aromaten."""
    return [n.GetIdx() for n in mol.GetAtomWithIdx(c_idx).GetNeighbors()
            if n.GetIdx() != x_idx and n.GetAtomicNum() == 6 and not n.GetIsAromatic()
            and n.GetTotalNumHs() > 0 and all(b.GetBondType() == Chem.BondType.SINGLE for b in n.GetBonds())]


def _bredt_forbidden(mol: Chem.Mol, c_idx: int, cb_idx: int) -> bool:
    """Bredt-Regel (Bredt, Liebigs Ann. 1924, 437, 1): keine Ring-Doppelbindung am Brückenkopf eines
    verbrückten Bicyclus. Vorsichtig für jede Ringgröße; anti-Bredt-Alkene großer Ringe zeichnen wir nicht."""
    if not mol.GetBondBetweenAtoms(c_idx, cb_idx).IsInRing():
        return False
    from rdkit.Chem import rdMolDescriptors

    koepfe: list[int] = []
    rdMolDescriptors.CalcNumBridgeheadAtoms(mol, koepfe)
    return c_idx in koepfe or cb_idx in koepfe


def _alkene_from(mol: Chem.Mol, c_idx: int, cb_idx: int, x_idx: int) -> tuple[str, int, bool]:
    """Eliminierungsprodukt Cα=Cβ: (SMILES ohne Stereo, Zahl der C-Substituenten am C=C, konjugiert)."""
    rw = Chem.RWMol(mol)
    _clear_stereo_around(rw, (c_idx, cb_idx))
    rw.GetBondBetweenAtoms(c_idx, cb_idx).SetBondType(Chem.BondType.DOUBLE)
    rw.RemoveAtom(x_idx)
    for atom in rw.GetAtoms():
        atom.SetNoImplicit(False)
        atom.SetNumExplicitHs(0)
        atom.SetAtomMapNum(0)
    alkene = rw.GetMol()
    Chem.SanitizeMol(alkene)
    ends = (c_idx - (c_idx > x_idx), cb_idx - (cb_idx > x_idx))
    subs = [n for i in ends for n in alkene.GetAtomWithIdx(i).GetNeighbors()
            if n.GetIdx() not in ends and n.GetAtomicNum() == 6]
    conj = any(n.GetIsAromatic() or any(b.GetBondTypeAsDouble() > 1 for b in n.GetBonds()) for n in subs)
    return Chem.MolToSmiles(alkene, isomericSmiles=False), len(subs), conj


def _choose_beta(mol: Chem.Mol, c_idx: int, x_idx: int, hofmann: bool = False) -> tuple[int, bool]:
    """β-C nach Saytzeff (Gold Book S05481: das stabilste, meist höher substituierte Alken) oder
    Hofmann (H02830: das am wenigsten substituierte). (Index, ob es eine Wahl zwischen
    verschiedenen Alkenen gab). Gleichstand zweier verschiedener Alkene → Gemisch, nicht gezeichnet."""
    betas = _beta_carbons(mol, c_idx, x_idx)
    erlaubt = [b for b in betas if not _bredt_forbidden(mol, c_idx, b)]
    if betas and not erlaubt:
        raise UnsupportedSubstrates(
            "the only β-hydrogens would give a double bond at a bridgehead of a bridged ring "
            "(Bredt's rule), so no alkene is drawn")
    betas = erlaubt
    if not betas:
        raise UnsupportedSubstrates(
            "no β-hydrogen: the carbons next to the C–X carbon carry no hydrogen (or are aromatic), "
            "so no alkene can form")
    options = {}
    for b in betas:
        smi, n_sub, conj = _alkene_from(mol, c_idx, b, x_idx)
        options.setdefault(smi, (b, n_sub, conj))
    rank = (lambda o: (-o[1],)) if hofmann else (lambda o: (o[1], o[2]))
    best = max(rank(o) for o in options.values())
    winners = [o for o in options.values() if rank(o) == best]
    if len(winners) > 1:
        raise UnsupportedSubstrates(
            "two different alkenes with the same substitution can form, so a mixture results; that is not drawn")
    return winners[0][0], len(options) > 1


E2_BASES = ("hydroxide", "alkoxide")


def _e2(frags: list[_Frag]) -> list[MechanismStep]:
    substrate, c_idx, x_idx = _one_halide(frags)
    others = [f for f in frags if f is not substrate]
    bases = [(f, hit) for f in others if (hit := _match_nucleophile(f.mol, ANIONIC_NUCLEOPHILES))
             and hit[0].startswith(E2_BASES)]
    if not bases:
        raise UnsupportedSubstrates(
            "E2 here needs a strong base, hydroxide or an alkoxide (RO⁻); weakly basic nucleophiles "
            "(CN⁻, I⁻, N₃⁻ …) substitute instead, and water or an alcohol go by E1")
    if len(bases) > 1:
        raise UnsupportedSubstrates("more than one base among the substrates; pass exactly one")
    base, (base_name, o_idx) = bases[0]
    unused = [f.label for f in others if f is not base]
    if unused:
        raise UnsupportedSubstrates(f"'{unused[0]}' has no role in this mechanism")
    mol = substrate.mol
    bulky = _bulky(base.mol, o_idx)
    cb_idx, choice = _choose_beta(mol, c_idx, x_idx, hofmann=bulky)
    _refuse_stereo_elimination(mol, c_idx, cb_idx)

    sub_m, base_m = _assign_maps([(mol, {c_idx: C, x_idx: X, cb_idx: CB}), (base.mol, {o_idx: NU})])
    sub_h, h_maps = _all_h_drawn(sub_m, CB)
    products = _eliminate(sub_h, h_maps)
    alkene, halide = _frag_with(products, C), _frag_with(products, X)
    base_h = _protonate(base_m, NU)

    label = "Products"
    if choice:
        label += (" (Hofmann: less substituted alkene)" if bulky else " (Saytzeff: more substituted alkene)")
    frame, h_anchor = _elimination_frame(sub_h, h_maps)
    hb = h_anchor[HB]
    return [
        MechanismStep(
            label="Reactants: concerted E2, H and X anti-periplanar",
            molecules=[_smi(sub_h), _smi(base_m)],
            arrows=[
                CurvedArrow(source=(NU, "lone_pair"), target=(HB, "atom"), style="full"),
                CurvedArrow(source=(CB, "bond_to", HB), target=(C, "bond_to", CB), style="full"),
                CurvedArrow(source=(C, "bond_to", X), target=(X, "atom"), style="full"),
            ],
            anchors=[{**frame, **h_anchor}, _tail(base_m, NU, (hb[0] - 1.3, hb[1] + 0.8), -1.0)],
        ),
        MechanismStep(
            label=label,
            molecules=[_smi(alkene), _smi(base_h), _smi(halide)],
            arrows=[],
            anchors=[_alkene_frame(alkene, 150.0, frame), {}, {}],
        ),
    ]


def _e1_inputs(frags: list[_Frag]):
    """Halogenid (tertiär oder sekundär benzylisch) und Lösungsmittel (Wasser/Alkohol; ohne Angabe Wasser)."""
    substrate, c_idx, x_idx = _one_halide(frags)
    others = [f for f in frags if f is not substrate]
    if any(_match_nucleophile(f.mol, ANIONIC_NUCLEOPHILES) for f in others):
        raise UnsupportedSubstrates(
            "E1 is drawn with water or an alcohol as the weak base (solvolysis); with a strong base such "
            "as OH⁻ or RO⁻ use e2")
    solvents = [(f, hit) for f in others if (hit := _match_nucleophile(f.mol, NEUTRAL_NUCLEOPHILES))]
    if len(solvents) > 1:
        raise UnsupportedSubstrates("more than one solvent among the substrates; pass water or one alcohol")
    unused = [f.label for f in others if not solvents or f is not solvents[0][0]]
    if unused:
        raise UnsupportedSubstrates(f"'{unused[0]}' has no role in this mechanism")
    solvent, o_idx = (solvents[0][0], solvents[0][1][1]) if solvents else (_Frag("water", Chem.MolFromSmiles("O")), 0)
    mol = substrate.mol
    n_c, benzylic, allylic = _carbon_class(mol, c_idx, x_idx)
    if allylic:
        raise UnsupportedSubstrates(
            "allylic halide — the allyl cation is delocalised and can lose H⁺ next to either end; "
            "that is not drawn")
    if n_c < 3 and not (benzylic and n_c == 2):
        raise UnsupportedSubstrates(
            "E1 needs a tertiary or a secondary benzylic halide (a stabilised carbocation); "
            "for other halides use e2 with a strong base")
    return substrate, c_idx, x_idx, solvent, o_idx


def _e1(frags: list[_Frag]) -> list[MechanismStep]:
    substrate, c_idx, x_idx, solvent, o_idx = _e1_inputs(frags)
    mol = substrate.mol
    cb_idx, choice = _choose_beta(mol, c_idx, x_idx)
    sub_m, solv_m = _assign_maps([(mol, {c_idx: C, x_idx: X, cb_idx: CB}), (solvent.mol, {o_idx: BASE})])

    parts = _cut(sub_m, C, X, {C: +1, X: -1})
    cation, halide = _frag_with(parts, C), _frag_with(parts, X)
    cation, h_maps = _all_h_drawn(cation, CB)
    # Verlust von H⁺: HB geht ans Lösungsmittel, Cα=Cβ, übrige H am Cβ wieder implizit
    rw = Chem.RWMol(cation)
    c, cb = _idx(rw, C), _idx(rw, CB)
    n_c = rw.GetAtomWithIdx(c).GetTotalNumHs()
    rw.GetBondBetweenAtoms(c, cb).SetBondType(Chem.BondType.DOUBLE)
    _set_hs(rw.GetAtomWithIdx(c), n_c, 0)
    rw.RemoveAtom(_idx(rw, HB))
    alkene = _sanitize(rw)
    for h in h_maps[1:]:
        alkene = _implicit_h(alkene, h)
    solv_h = _protonate(solv_m, BASE)

    # Lage: Cβ am Kation oben (90°), HB rechts oben am Cβ, das Lösungsmittel rechts darunter. Liegt
    # Cα–Cβ im Ring, liegt der Ring unten (Cβ 330°, anderer Ringnachbar 210°), HB ebenfalls auf 30°.
    ring = _ring_mates(sub_m, C, CB)
    rest = [m for m in _neighbours(sub_m, C, exclude=(X, CB)) if m != ring.get(C)]
    if ring:
        tetra = {C: (0.0, 0.0), X: (1.0, 0.0), CB: _ray(270), ring[C]: _ray(150), **_fan(rest, [90])}
        planar = {C: (0.0, 0.0), CB: _ray(330), ring[C]: _ray(210), **_fan(rest, [90])}
        cb_angle, hb_dir, other_dirs, ring_dir = 330.0, 30.0, [330.0, 90.0], 270.0
    else:
        tetra = {C: (0.0, 0.0), X: (1.0, 0.0), CB: _ray(90), **_fan(rest, [180, 270])}
        planar = {C: (0.0, 0.0), CB: _ray(90), **_fan(rest, [210, 330])}
        cb_angle, hb_dir, other_dirs, ring_dir = 90.0, 30.0, [150.0, 90.0], None
    cbp = _ray(cb_angle)
    at = lambda d: (cbp[0] + _ray(d)[0], cbp[1] + _ray(d)[1])  # noqa: E731
    planar[HB] = at(hb_dir)
    if ring:
        planar[ring[CB]] = at(ring_dir)
    cb_rest = _heavy_first(cation, [m for m in _neighbours(cation, CB, exclude=(C, *h_maps))
                                    if m != ring.get(CB)]) + list(h_maps[1:])
    for m, d in zip(cb_rest, other_dirs):
        planar[m] = at(d)
    hb = planar[HB]
    # Lösungsmittel rechts unter dem HB: sein O-Paar greift von unten an, der Pfeilschwanz sitzt über
    # dem O — unter „H₂O“ hinge er am tiefgestellten „2“ (wie im SN1-Deprotonierungsschritt)
    solv_anchor = _tail(solv_m, BASE, (hb[0] + 1.4, hb[1] - 0.7), 1.0)

    label = "Products" + (" (Saytzeff: more substituted alkene)" if choice else "")
    return [
        MechanismStep(
            label="Reactants: the leaving group departs",
            molecules=[_smi(sub_m), _smi(solv_m)],
            arrows=[CurvedArrow(source=(C, "bond_to", X), target=(X, "atom"), style="full")],
            anchors=[tetra, {}],
        ),
        MechanismStep(
            label="Carbocation (intermediate): the solvent removes a β-H",
            molecules=[_smi(cation), _smi(solv_m), _smi(halide)],
            arrows=[
                CurvedArrow(source=(BASE, "lone_pair"), target=(HB, "atom"), style="full"),
                CurvedArrow(source=(CB, "bond_to", HB), target=(C, "bond_to", CB), style="full"),
            ],
            anchors=[planar, solv_anchor, {}],
        ),
        MechanismStep(
            label=label,
            molecules=[_smi(alkene), _smi(solv_h), _smi(halide)],
            arrows=[],
            anchors=[_alkene_frame(alkene, cb_angle, planar), {}, {}],
        ),
    ]


# --- Basische Esterhydrolyse (Verseifung, B_AC2), 11.12.2026 ----------------------------------
# Quellen: OpenStax *Organic Chemistry* 21.6 (OH⁻ addiert an C=O → tetraedrisches Intermediat →
# Alkoxid geht → die Säure wird zum Carboxylat deprotoniert; ¹⁸O-Markierung; Aufgabe 21-16 zur
# Irreversibilität). B_AC2 (Ingold-Symbol): R. D. Guthrie, IUPAC-Empfehlungen 1988, PAC 1989, 61,
# 23–56, einfaches Beispiel 1.7: A_N + D_N entspricht dort B_AC2, wenn Hydroxid am Carbonyl-C
# eines Esters das Alkoxid ersetzt.

# Acyl-C mit C- oder H-Nachbar (kein Carbonat), Alkoxy-O an sp³-C (kein Anhydrid, kein Arylester)
_ESTER = Chem.MolFromSmarts("[CX3;$([CX3][#6]),$([CX3H1]):1](=[OX1:2])[OX2:4][CX4]")
_ANY_ESTER = Chem.MolFromSmarts("[CX3](=[OX1])[OX2][#6]")
_HYDROXIDE = Chem.MolFromSmarts("[OX1H1-]")


def _ester_inputs(frags: list[_Frag]):
    esters = [f for f in frags if f.mol.HasSubstructMatch(_ANY_ESTER)]
    if not esters:
        raise UnsupportedSubstrates("no ester (R–CO–O–R′) among the substrates")
    if len(esters) > 1:
        raise UnsupportedSubstrates("more than one ester among the substrates; pass exactly one ester")
    ester = esters[0]
    if len(ester.mol.GetSubstructMatches(_ANY_ESTER)) > 1:
        raise UnsupportedSubstrates("the substrate has more than one ester group; pass a molecule with one ester")
    hits = ester.mol.GetSubstructMatches(_ESTER)
    if not hits:
        raise UnsupportedSubstrates(
            "needs an alkyl ester R–CO–O–CR′₃ (alkoxy oxygen on an sp3 carbon); aryl esters, carbonates "
            "and anhydrides are not drawn")
    c1, o2, o4 = hits[0][:3]
    if ester.mol.GetBondBetweenAtoms(c1, o4).IsInRing():
        raise UnsupportedSubstrates("a lactone (cyclic ester) opens to one molecule; that is not drawn")
    if ester.mol.HasSubstructMatch(_ACID):
        raise UnsupportedSubstrates(
            "the substrate also carries a free carboxylic acid, which hydroxide deprotonates first; "
            "pass an ester without one")
    others = [f for f in frags if f is not ester]
    bases = [f for f in others if f.mol.HasSubstructMatch(_HYDROXIDE)]
    if not bases:
        raise UnsupportedSubstrates(
            "basic ester hydrolysis needs hydroxide (OH⁻, e.g. NaOH or KOH); an alkoxide gives "
            "transesterification and neutral water is far too slow — neither is drawn")
    if len(bases) > 1:
        raise UnsupportedSubstrates("more than one hydroxide among the substrates; pass it once")
    unused = [f.label for f in others if f is not bases[0]]
    if unused:
        raise UnsupportedSubstrates(f"'{unused[0]}' has no role in this mechanism")
    o3 = bases[0].mol.GetSubstructMatch(_HYDROXIDE)[0]
    return ester, (c1, o2, o4), bases[0], o3


def _ester_hydrolysis(frags: list[_Frag]) -> list[MechanismStep]:
    ester, (c1, o2, o4), base, o3 = _ester_inputs(frags)
    ester_m, oh = _assign_maps([
        (ester.mol, {c1: C_ACID, o2: O_CARBONYL, o4: O_ALCOHOL}),
        (base.mol, {o3: O_HYDROXY}),
    ])
    # 1) OH⁻ addiert an C=O → tetraedrisches Alkoxid (O⁻ am früheren Carbonyl-O)
    rw = Chem.RWMol(Chem.CombineMols(ester_m, oh))
    c, oc, oh_i = _idx(rw, C_ACID), _idx(rw, O_CARBONYL), _idx(rw, O_HYDROXY)
    rw.AddBond(c, oh_i, Chem.BondType.SINGLE)
    rw.GetBondBetweenAtoms(c, oc).SetBondType(Chem.BondType.SINGLE)
    _set_hs(rw.GetAtomWithIdx(oc), 0, -1)
    _set_hs(rw.GetAtomWithIdx(oh_i), 1, 0)
    tetra = _sanitize(rw)
    # 2) C=O bildet sich zurück, das Alkoxid geht: Carbonsäure (H am O3 als Atom) + R′O⁻
    rw = Chem.RWMol(tetra)
    c, oc, oa = _idx(rw, C_ACID), _idx(rw, O_CARBONYL), _idx(rw, O_ALCOHOL)
    rw.GetBondBetweenAtoms(c, oc).SetBondType(Chem.BondType.DOUBLE)
    _set_hs(rw.GetAtomWithIdx(oc), 0, 0)
    rw.RemoveBond(c, oa)
    _set_hs(rw.GetAtomWithIdx(oa), 0, -1)
    parts = list(Chem.GetMolFrags(_sanitize(rw), asMols=True))
    acid = _explicit_h(_frag_with(parts, C_ACID), O_HYDROXY, H_MOVING)
    alkoxide = _frag_with(parts, O_ALCOHOL)
    # 3) Protonentransfer Säure → Alkoxid: Carboxylat + Alkohol (das treibt die Reaktion zu Ende)
    pair = _move_h(Chem.CombineMols(acid, alkoxide), H_MOVING, O_HYDROXY, O_ALCOHOL)
    rw = Chem.RWMol(pair)
    _set_hs(rw.GetAtomWithIdx(_idx(rw, O_HYDROXY)), 0, -1)
    _set_hs(rw.GetAtomWithIdx(_idx(rw, O_ALCOHOL)), 0, 0)
    pair = _implicit_h(_sanitize(rw), H_MOVING)
    parts = list(Chem.GetMolFrags(pair, asMols=True))
    carboxylate, alcohol = _frag_with(parts, C_ACID), _frag_with(parts, O_ALCOHOL)

    # Lage: Acylrest links, C=O oben rechts (60°), O–R′ unten rechts (300°); OH⁻ greift von rechts an.
    # Tetraeder: R links, O⁻ oben, OH rechts, OR′ unten. Säure: OH unten rechts mit dem H nach rechts,
    # das Alkoxid rechts daneben, sein O dem H zugewandt.
    rest = _neighbours(ester_m, C_ACID, exclude=(O_CARBONYL, O_ALCOHOL))
    r = {rest[0]: (-1.0, 0.0)} if rest else {}
    o_low = _ray(300)
    trigonal = {C_ACID: (0.0, 0.0), **r, O_CARBONYL: _ray(60), O_ALCOHOL: o_low,
                **_tail(ester_m, O_ALCOHOL, o_low, 1.0, exclude=(C_ACID,), tilt=60)}
    tetra_anchor = {C_ACID: (0.0, 0.0), **r, O_CARBONYL: (0.0, 1.0), O_HYDROXY: (1.0, 0.0),
                    O_ALCOHOL: (0.0, -1.0), **_tail(tetra, O_ALCOHOL, (0.0, -1.0), 1.0, exclude=(C_ACID,), tilt=30)}
    hm = (o_low[0] + 1.0, o_low[1])
    acid_anchor = {C_ACID: (0.0, 0.0), **r, O_CARBONYL: _ray(60), O_HYDROXY: o_low, H_MOVING: hm}
    alk_anchor = _tail(alkoxide, O_ALCOHOL, (hm[0] + 1.1, hm[1]), 1.0, tilt=-30)
    carb_anchor = {C_ACID: (0.0, 0.0), **r, O_CARBONYL: _ray(60), O_HYDROXY: o_low}
    return [
        MechanismStep(
            label="Reactants: hydroxide adds to the C=O",
            molecules=[_smi(ester_m), _smi(oh)],
            arrows=[
                CurvedArrow(source=(O_HYDROXY, "lone_pair"), target=(C_ACID, "atom"), style="full"),
                CurvedArrow(source=(C_ACID, "bond_to", O_CARBONYL), target=(O_CARBONYL, "atom"), style="full"),
            ],
            anchors=[trigonal, {O_HYDROXY: (2.1, 0.0)}],
        ),
        MechanismStep(
            label="Tetrahedral intermediate: the alkoxide leaves",
            molecules=[_smi(tetra)],
            arrows=[
                CurvedArrow(source=(O_CARBONYL, "lone_pair"), target=(C_ACID, "bond_to", O_CARBONYL),
                            style="full"),
                CurvedArrow(source=(C_ACID, "bond_to", O_ALCOHOL), target=(O_ALCOHOL, "atom"), style="full"),
            ],
            anchors=[tetra_anchor],
        ),
        MechanismStep(
            label="Carboxylic acid + alkoxide: proton transfer",
            molecules=[_smi(acid), _smi(alkoxide)],
            arrows=[
                CurvedArrow(source=(O_ALCOHOL, "lone_pair"), target=(H_MOVING, "atom"), style="full"),
                CurvedArrow(source=(H_MOVING, "bond_to", O_HYDROXY), target=(O_HYDROXY, "atom"), style="full"),
            ],
            anchors=[acid_anchor, alk_anchor],
        ),
        MechanismStep(
            label="Products: carboxylate + alcohol (irreversible)",
            molecules=[_smi(carboxylate), _smi(alcohol)],
            arrows=[],
            anchors=[carb_anchor, {}],
        ),
    ]


SAPONIFICATION_NOTES = [
    "Basic ester hydrolysis is called saponification; with an ester carbonyl and hydroxide it is the "
    "BAC2 mechanism (base-promoted, acyl–oxygen cleavage, bimolecular).",
    "It is irreversible: the carboxylic acid formed is deprotonated by the alkoxide (or OH⁻) to the "
    "carboxylate, which no longer reacts with the alcohol, so one full equivalent of base is consumed. "
    "The free acid appears only after acidic work-up.",
]


def _bulky(base: Chem.Mol, o_idx: int) -> bool:
    """tert-Alkoxid (O an einem C mit drei C-Nachbarn): sperrige Base."""
    o = base.GetAtomWithIdx(o_idx)
    return any(sum(1 for m in n.GetNeighbors() if m.GetAtomicNum() == 6) == 3 for n in o.GetNeighbors())


def _refuse_stereo_elimination(mol: Chem.Mol, c_idx: int, cb_idx: int) -> None:
    """Fälle, in denen die antiperiplanare Geometrie das Produkt festlegt — nicht gezeichnet."""
    tagged = [i for i in (c_idx, cb_idx)
              if mol.GetAtomWithIdx(i).GetChiralTag() != Chem.ChiralType.CHI_UNSPECIFIED]
    if cb_idx in tagged:
        raise UnsupportedSubstrates(
            "the β-carbon is a stereocentre, so the anti-periplanar geometry fixes E/Z of the alkene; "
            "that is not worked out here")
    for ring in Chem.GetSymmSSSR(mol):
        if c_idx in ring and any(mol.GetAtomWithIdx(i).GetChiralTag() != Chem.ChiralType.CHI_UNSPECIFIED
                                 for i in ring):
            raise UnsupportedSubstrates(
                "a ring with stereocentres: H and X must be trans-diaxial, which can override Saytzeff "
                "(menthyl chloride); that is not drawn")


def _all_h_drawn(mol: Chem.Mol, map_id: int) -> tuple[Chem.Mol, list[int]]:
    """Alle H am Atom map_id als gemappte Atome: das erste ist HB (Pfeilziel), dann H_CB."""
    n = mol.GetAtomWithIdx(_idx(mol, map_id)).GetTotalNumHs()
    maps = [HB, *H_CB][:n]
    for h in maps:
        mol = _explicit_h(mol, map_id, h)
    return mol, maps


def _eliminate(sub_h: Chem.Mol, h_maps: list[int]) -> list[Chem.Mol]:
    """Cα–X bricht (X⁻), HB geht, Cα=Cβ; die übrigen gezeichneten H am Cβ werden wieder implizit."""
    rw = Chem.RWMol(sub_h)
    c, cb, x = _idx(rw, C), _idx(rw, CB), _idx(rw, X)
    n_c = rw.GetAtomWithIdx(c).GetTotalNumHs()
    _clear_stereo_around(rw, (c, cb))
    rw.RemoveBond(c, x)
    _set_hs(rw.GetAtomWithIdx(x), 0, -1)
    rw.GetBondBetweenAtoms(c, cb).SetBondType(Chem.BondType.DOUBLE)
    _set_hs(rw.GetAtomWithIdx(c), n_c, 0)
    rw.RemoveAtom(_idx(rw, HB))
    mol = _sanitize(rw)
    for h in h_maps[1:]:
        mol = _implicit_h(mol, h)
    return list(Chem.GetMolFrags(mol, asMols=True))


def _ring_mates(mol: Chem.Mol, a: int, b: int) -> dict[int, int]:
    """Liegt die Bindung a–b in einem Ring: {a: Ringnachbar von a, b: Ringnachbar von b} (Map-IDs)."""
    ia, ib = _idx(mol, a), _idx(mol, b)
    for ring in Chem.GetSymmSSSR(mol):
        if ia in ring and ib in ring:
            out = {}
            for centre, other in ((a, ib), (b, ia)):
                atom = mol.GetAtomWithIdx(_idx(mol, centre))
                out[centre] = next(n.GetAtomMapNum() for n in atom.GetNeighbors()
                                   if n.GetIdx() in ring and n.GetIdx() != other)
            return out
    return {}


def _elimination_frame(sub_h: Chem.Mol, h_maps: list[int]) -> tuple[dict, dict]:
    """E2-Anker: Cα im Ursprung, Cβ links oben (150°), X am Cα nach unten (270°), HB am Cβ nach oben.

    Zickzack wie im Lehrbuch: H und X liegen auf verschiedenen Seiten der Cα–Cβ-Achse
    (antiperiplanar, OpenStax 11.8). Weitere Substituenten des Cα auf 30°/90°, des Cβ auf
    210°/150° — der größte Rest zuerst, damit er im Alken trans zum größten Rest des Cα steht.
    Liegt Cα–Cβ in einem Ring, liegt der Ring links unten (Cα 270°, Cβ 210°) und X geht auf 30°:
    trans-diaxial lässt sich flach nicht zeichnen, das sagt der Hinweis (RING_E2_NOTE).
    """
    cb = _ray(150)
    ring = _ring_mates(sub_h, C, CB)
    frame = {C: (0.0, 0.0), CB: cb, X: _ray(30 if ring else 270)}
    c_rest = _heavy_first(sub_h, [m for m in _neighbours(sub_h, C, exclude=(X, CB)) if m != ring.get(C)])
    if ring:
        frame[ring[C]] = _ray(270)
    frame.update(_fan(c_rest, [90] if ring else [30, 90]))
    cb_rest = _heavy_first(sub_h, [m for m in _neighbours(sub_h, CB, exclude=(C, *h_maps)) if m != ring.get(CB)])
    slots = [150] if ring else [210, 150]
    if ring:
        frame[ring[CB]] = (cb[0] + _ray(210)[0], cb[1] + _ray(210)[1])
    for m, a in zip(cb_rest + list(h_maps[1:]), slots):
        frame[m] = (cb[0] + _ray(a)[0], cb[1] + _ray(a)[1])
    return frame, {HB: (cb[0], cb[1] + 1.0)}


def _heavy_first(mol: Chem.Mol, maps: list[int]) -> list[int]:
    """Schwere Substituenten nach Größe des Rests (größter zuerst), H-Atome hinten."""
    def size(m: int) -> int:
        atom = mol.GetAtomWithIdx(_idx(mol, m))
        if atom.GetAtomicNum() == 1:
            return -1
        return atom.GetDegree() + sum(n.GetDegree() for n in atom.GetNeighbors())
    return sorted(maps, key=lambda m: (-size(m), m))


def _alkene_frame(alkene: Chem.Mol, cb_angle: float, before: dict) -> dict:
    """Alken: Cα im Ursprung, Cβ wie zuvor, trigonale Substituenten.

    Jeder Substituent nimmt den freien Platz, der seiner Lage im Bild davor (`before`) am nächsten
    liegt — Ringnachbarn zuerst, damit der Ring ein Sechseck bleibt; der größte Rest bleibt so
    trans zum größten Rest des Partners, wie ihn der Rahmen davor gelegt hat.
    """
    cb = _ray(cb_angle)
    back = (cb_angle + 180) % 360
    frame = {C: (0.0, 0.0), CB: cb}
    ring = set(_ring_mates(alkene, C, CB).values())
    for centre, pos, angles, partner in ((C, (0.0, 0.0), [cb_angle - 120, cb_angle + 120], CB),
                                         (CB, cb, [back - 120, back + 120], C)):
        slots = [(pos[0] + _ray(a % 360)[0], pos[1] + _ray(a % 360)[1]) for a in angles]
        subs = sorted(_neighbours(alkene, centre, exclude=(partner,)), key=lambda m: (m not in ring, m))
        for m in subs:
            old = before.get(m, slots[0])
            best = min(slots, key=lambda q: math.dist(q, old))
            frame[m] = best
            slots.remove(best)
    return frame


def _sp2_slots(mol: Chem.Mol, subs: list[int], angles: list[float], centre: int, partner: int
               ) -> dict[int, tuple[float, float]]:
    """Substituenten eines Alken-C auf zwei Winkel (relativ zum Atom); ein Ringnachbar, der mit
    dem Partner-C im selben Ring liegt, bekommt den ersten Winkel (Ring unten)."""
    ring_first = []
    c = _idx(mol, centre)
    p = _idx(mol, partner)
    for r in Chem.GetSymmSSSR(mol):
        if c in r and p in r:
            ring_first = [m for m in subs if _idx(mol, m) in r]
    order = ring_first + [m for m in subs if m not in ring_first]
    return {m: _ray(a) for m, a in zip(order, angles)}


# --- Konkurrenz durch Eliminierung -------------------------------------------------------
# Gezeichnet wird nur die Substitution; wo eine Eliminierung ernsthaft konkurriert, sagt das
# Ergebnis es in einem Satz (Gutachter GELB, Etappe E2: Isopropyliodid + OH⁻, tBuI + iPrOH).
# Regeln nach OpenStax 11.12 (Zusammenfassung SN1/SN2/E1/E2) und Clayden Kap. 17:
# - SN2: sekundäres Halogenid + starke Base (OH⁻, RO⁻) → E2; sperriges tert-Alkoxid → E2 auch primär
# - SN1: das Kation verliert ein β-H → E1, sobald ein sp³-Nachbar-C ein H trägt (nicht bei Trityl,
#   Benzhydryl: deren Nachbarn sind Aromaten)
E2_NOTE = ("E2 elimination competes and is often the main pathway: a strong base such as OH⁻ or RO⁻ also removes a β-hydrogen from a "
           "secondary halide and gives an alkene. Only the substitution is drawn.")
E2_BULKY_NOTE = ("E2 elimination competes: a bulky base such as tert-butoxide removes a β-hydrogen even "
                 "from a primary halide and mostly gives the alkene. Only the substitution is drawn.")
E1_NOTE = ("E1 elimination competes: the carbocation can also lose a β-hydrogen and give an alkene, "
           "more so on heating. Only the substitution is drawn.")


def _has_beta_h(mol: Chem.Mol, c_idx: int, x_idx: int) -> bool:
    return any(n.GetAtomicNum() == 6 and not n.GetIsAromatic() and n.GetTotalNumHs() > 0
               for n in mol.GetAtomWithIdx(c_idx).GetNeighbors() if n.GetIdx() != x_idx)


MARKOVNIKOV_NOTE = ("Markovnikov orientation: H adds to the C=C carbon with more hydrogens, so the halogen "
                    "ends on the carbon that carries the more stable carbocation.")
PEROXIDE_NOTE = ("With peroxides present, HBr adds by a radical chain in the opposite (anti-Markovnikov) "
                 "orientation; that path is not drawn.")


E1_SN1_NOTE = ("SN1 competes: under neutral conditions the solvent also adds to the carbocation, and "
               "substitution and elimination products form together. Only the elimination is drawn.")
HOFMANN_NOTE = ("Bulky base: tert-butoxide reaches the less hindered β-hydrogen more easily, so the less "
                "substituted alkene (Hofmann product) is the main product and is drawn; a small base such as "
                "ethoxide gives mainly the more substituted alkene (Saytzeff).")
E2_SN2_PRIMARY_NOTE = ("SN2 competes and is usually the main pathway: a primary halide with a small base such as "
                       "OH⁻ or RO⁻ mostly substitutes; E2 dominates with a bulky base. Only the elimination is drawn.")
E2_SN2_SECONDARY_NOTE = ("SN2 competes: a secondary halide with a strong base gives mainly the alkene, some "
                         "substitution product forms as well. Only the elimination is drawn.")
RING_E2_NOTE = ("In a cyclohexane ring, H and the leaving group must both be axial (trans-diaxial) for the "
                "anti-periplanar geometry; the flat drawing does not show the chair.")


def _e2_notes(frags: list[_Frag]) -> list[str]:
    substrate, c_idx, x_idx = _one_halide(frags)
    base = next(f for f in frags if f is not substrate)
    o_idx = _match_nucleophile(base.mol, ANIONIC_NUCLEOPHILES)[1]
    mol = substrate.mol
    bulky = _bulky(base.mol, o_idx)
    cb_idx, choice = _choose_beta(mol, c_idx, x_idx, hofmann=bulky)
    notes = []
    if bulky and choice:
        notes.append(HOFMANN_NOTE)
    n_c = sum(1 for n in mol.GetAtomWithIdx(c_idx).GetNeighbors() if n.GetAtomicNum() == 6)
    if n_c == 1 and not bulky:
        notes.append(E2_SN2_PRIMARY_NOTE)
    elif n_c == 2:
        notes.append(E2_SN2_SECONDARY_NOTE)
    if mol.GetBondBetweenAtoms(c_idx, cb_idx).IsInRing():
        notes.append(RING_E2_NOTE)
    return notes


def competition_notes(reaction_type: str, smiles_list: list[str]) -> list[str]:
    """Hinweise zum gezeichneten Weg (Konkurrenz, Orientierung; [] = keine); Eingaben wie build_steps."""
    if reaction_type == "addition_hx":
        _alkene, _a, _b, hx = _alkene_and_hx(_fragments(smiles_list))
        # Peroxid-Effekt nur bei HBr (Reusch, Virtual Textbook: für HCl und HI ist ein Kettenschritt endotherm)
        return [MARKOVNIKOV_NOTE] + ([PEROXIDE_NOTE] if hx.mol.GetAtomWithIdx(0).GetSymbol() == "Br" else [])
    if reaction_type == "e2":
        return _e2_notes(_fragments(smiles_list))
    if reaction_type == "e1":
        _e1_inputs(_fragments(smiles_list))
        return [E1_SN1_NOTE]
    if reaction_type == "ester_hydrolysis_base":
        _ester_inputs(_fragments(smiles_list))
        return list(SAPONIFICATION_NOTES)
    if reaction_type not in ("sn1", "sn2"):
        return []
    substrate, c_idx, x_idx, nuc, nuc_name, nu_idx = _halide_and_nucleophile(_fragments(smiles_list),
                                                                            reaction_type)
    if not _has_beta_h(substrate.mol, c_idx, x_idx):
        return []
    if reaction_type == "sn1":
        return [E1_NOTE]
    n_c, _benzylic, _allylic = _carbon_class(substrate.mol, c_idx, x_idx)
    if nuc_name.startswith("alkoxide"):
        o_carbon = next(n for n in nuc.mol.GetAtomWithIdx(nu_idx).GetNeighbors())
        if sum(1 for n in o_carbon.GetNeighbors() if n.GetAtomicNum() == 6) == 3:
            return [E2_BULKY_NOTE]
    if n_c == 2 and nuc_name.startswith(("hydroxide", "alkoxide")):
        return [E2_NOTE]
    return []


_BUILDERS = {"sn2": _sn2, "sn1": _sn1, "fischer_ester": _fischer, "addition_hx": _addition_hx, "e2": _e2, "e1": _e1,
             "ester_hydrolysis_base": _ester_hydrolysis}


def build_steps(reaction_type: str, smiles_list: list[str]) -> list[MechanismStep]:
    """Schritte aus den Nutzer-Substraten.

    UnsupportedSubstrates: außerhalb der Grenze (Grund im Text, kein Bild).
    MechanismBuildError: in der Grenze, aber die Ableitung scheiterte (Aufrufer zeichnet die Vorlage).
    """
    if reaction_type not in _BUILDERS:
        raise UnsupportedSubstrates(f"unknown mechanism '{reaction_type}'")
    return _BUILDERS[reaction_type](_fragments(smiles_list))


# --- Folgeknöpfe des Molekül-Panels ---------------------------------------------------
# Ein Knopf „… mechanism“ schreibt einen Satz an Claude (ui/src/utils/followUps.js) und
# nennt darin den Partner. Ob der Server den Wunsch erfüllt, entscheidet nur er selbst:
# das Panel kennt keine Bindungen und keine Stereochemie, Gemische, Umlagerungen oder
# Lactone sieht es nicht. Deshalb rechnet der Server die Knöpfe mit genau diesen Partnern
# vor (11.12.2026). Schlüssel → (reaction_type, Partner-SMILES, Partner zuerst).
# tests/test_mechanism_follow_ups.py prüft, dass Satz und Partner zusammenpassen.
FOLLOW_UP_PARTNERS: dict[str, tuple[str, str, bool]] = {
    "fischer_ester:acid": ("fischer_ester", "CO", False),  # „… with methanol“
    "fischer_ester:alcohol": ("fischer_ester", "CC(=O)O", True),  # „… for acetic acid with …“
    "sn2": ("sn2", "[OH-]", False),  # „… with hydroxide as the nucleophile“
    "sn1": ("sn1", "O", False),  # „… in water“
    "e2": ("e2", "CC[O-]", False),  # „… with ethoxide as the base“
    "ester_hydrolysis_base": ("ester_hydrolysis_base", "[OH-]", False),  # „… with hydroxide“
    "addition_hx": ("addition_hx", "Br", False),  # „addition of HBr to …“
}


def follow_up_mechanisms(smiles: str) -> list[str]:
    """Schlüssel aus FOLLOW_UP_PARTNERS, deren Mechanismus der Server für diesen Stoff zeichnet.

    Nur was build_steps ohne Ausnahme ableitet: eine Ablehnung ebenso wie ein
    Ableitungsfehler (dann käme nur die Lehrbuchvorlage) heißt „kein Knopf“.
    """
    from rdkit import rdBase

    keys = []
    # Probeläufe für Stoffe außerhalb der Grenze: RDKit-Warnungen dabei sind kein Befund.
    _quiet = rdBase.BlockLogs()  # noqa: F841 — wirkt, solange das Objekt lebt
    for key, (reaction_type, partner, partner_first) in FOLLOW_UP_PARTNERS.items():
        pair = [partner, smiles] if partner_first else [smiles, partner]
        try:
            build_steps(reaction_type, pair)
        except Exception:  # noqa: BLE001 — jeder Fehlschlag heißt: nicht lieferbar
            continue
        keys.append(key)
    return keys
