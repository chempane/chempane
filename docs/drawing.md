# Drawing structures

How to ask for a structure (names, SMILES, abbreviations, German names), how
stereochemistry is shown, the extra views (All H, Fischer, Haworth, Chair, Newman, 3D),
the styles and the file formats. The tools behind this page are
`generate_molecule`, `batch_generate`, `compare_molecules` and `generate_3d`;
the parameter reference is in [tools.md](tools.md#draw).

## Names and SMILES

You can type a compound name or a SMILES. Claude passes it to the server, which
decides as follows:

1. **Whatever RDKit reads as SMILES is a structure.** `O` is water, not oxygen;
   `CCO` is ethanol. InChI and CXSMILES count as structures too, and so does a
   SMILES with brackets, ring digits or bond signs next to a label
   (`CC(=O)O batch 7`). A structure is drawn locally. A letters-only SMILES next
   to other text is refused or read as a name, so put display text in `label`.
2. **Everything else is a name.** It is resolved through OPSIN (offline, needs
   Java, systematic IUPAC names), PubChem and NCI CIR, with English, salt, form
   and rotation-sign spellings as fallbacks. Hits are cross-checked against the
   other source.

| Prompt | What came back |
|---|---|
| *"Draw caffeine"* | caffeine, CAS 58-08-2 |
| *"Zeichne Koffein"* (German trivial name) | caffeine, CAS 58-08-2 |
| *"Zeichne Acetylsalicylsäure"* | aspirin, CAS 50-78-2, with "Found as: Acetylsalicylsaeure" under the title |
| *"Draw `PhC(=O)CC1CCN(Boc)CC1`"* | the Boc-protected piperidine below |

<img src="images/abbreviation-input-boc.png" alt="tert-Butyl 4-phenacylpiperidine-1-carboxylate drawn from the SMILES PhC(=O)CC1CCN(Boc)CC1, with Ph and Boc expanded" width="420">

**Abbreviations in a SMILES.** Me, Et, Ph, Bn, Ac, Ts, Boc, tBu, OMe and OEt
are expanded locally where their place is unambiguous: at the start, at the end
of the chain or a branch, or alone in parentheses. An input that looks like a
SMILES but still cannot be read is refused with the reason, for example
`C1CC(=O` gets "unbalanced parenthesis: '(' at character 5 is never closed;
ring bond 1 opened at character 2 is never closed". It is not searched as a
name. A reaction SMILES (`CCO>>CC=O`) is refused with a pointer to
`generate_reaction`.

**German names.** Many German trivial names resolve (Koffein, Acetylsalicylsäure,
Häm). The tool descriptions still ask Claude to pass English names,
because the databases index those far better.

**Ambiguous names.** A family name such as "xylene", "cresol", "toluidine",
"butanol" or "glucose" names several compounds. Nothing is drawn; the panel
shows the candidates and draws the one you click. For "xylene" that is o-, m-
and p-xylene. A requested `highlight` travels with your choice; if the chosen
isomer does not contain it, the panel draws it unmarked and says so.

## Hybridization

The **Hybridization** button next to the functional groups opens a row of
chips for every heavy atom (**sp³**, **sp²**, **sp**). Hover a chip to see
its atoms in the drawing, click to pin it; the line under the chips explains
the label. The answer in the chat carries the same assignment.

- **lone pair in conjugation** marks atoms that are sp² only because their
  lone pair is delocalised into a neighbouring π system: the N of an amide,
  aniline or pyrrole, the O of an ester or phenol. Counting electron domains
  alone gives sp³ there, and some courses expect that answer.
- **terminal atoms** (halogens, a carbonyl O, a nitrile N) carry a formal
  label only: with a single bonding partner no bond angle fixes it.
- **no simple label** covers metals, single ions and centres with five or
  six bonding partners (PCl₅, SF₆). The sp³d and sp³d² labels are not used.

Local server only; the hosted connector does not report hybridization.

## Marking a part of the structure

*"Draw aspirin and mark the ester group"*, *"mark the stereocentre of
ibuprofen"*: `highlight` marks one part of the drawing, in the PNG and SVG
files and in the panel. It accepts, in this order:

- the name of a functional group the panel shows for this molecule
  (`"ester"`, `"carboxylic acid"`, `"aromatic ring"`; case does not matter);
- a keyword: `"stereocenters"` (assigned or open), `"sp3"`, `"sp2"`, `"sp"`,
  `"heteroatoms"` or `"rings"`;
- a SMARTS pattern (`"C(=O)O"` marks both C(=O)O units of aspirin).

The panel opens with the mark pinned: a functional group's chip is pressed, a
line names what is marked, and **Clear** releases it. Hovering or clicking
other chips works as usual. A group, keyword or pattern without a hit is an
error that lists the groups found and the keywords. The mark refers to the skeletal formula, so `highlight` is refused
together with `view`, `stereo_variants` and `abbreviate_groups`. Local
server only.

## Stereochemistry

- **Open stereocentres are flagged, not guessed.** Thalidomide from its name
  comes back with "1 stereocenter is unspecified; the drawing does not fix its
  configuration", and the panel marks the atom.
- **Show variants** (panel) or `stereo_variants` draws every stereoisomer, up to
  three open stereo elements (8 isomers). For thalidomide: (R) and (S). Click one
  to get it with wedges.
- **CIP labels** on the drawing: *"Draw (S)-ibuprofen with R/S labels"* sets
  `annotate_stereo`:

  <img src="images/annotate-stereo-s-ibuprofen.png" alt="(S)-ibuprofen with a wedge and the CIP label (S) at the stereocentre" width="380">

- **A SMILES you type keeps its stereo marks exactly.** A mistyped `@`/`@@`
  gives the other enantiomer. The panel's PubChem title and CAS number then
  belong to the structure that was drawn, not to the name you had in mind
  (an (R)-ibuprofen SMILES labelled "(S)-ibuprofen" came back as
  "Ibuprofen, (-)-", CAS 51146-57-7). Check the CIP label or the CAS number.

## Views

Every structure panel has `2D`, `All H` and `3D`. `Fischer`, `Haworth`,
`Chair` and `Newman` appear where they apply. You can also ask for a view
directly; Claude then sets `view` to `all_h`, `fischer`, `haworth`, `chair` or
`newman`.

| Prompt | Result |
|---|---|
| *"Draw the chair conformation of beta-D-glucose"* | <img src="images/chair-beta-d-glucose.png" alt="Chair of beta-D-glucopyranose, all OH groups and CH2OH equatorial" width="260"> |
| *"Show the Haworth projection of beta-D-glucose"* | <img src="images/haworth-beta-d-glucose.png" alt="Haworth projection of beta-D-glucopyranose" width="240"> |
| *"Fischer projection of L-alanine"* | <img src="images/fischer-l-alanine.png" alt="Fischer projection of L-alanine: COOH on top, NH2 left, H right, CH3 at the bottom" width="160"> |

<img src="images/panel-chair.png" alt="Panel for beta-D-glucose in the Chair view with the buttons 2D, All H, Fischer, Haworth, Chair, 3D" width="420">

- **Chair** takes a single saturated six-membered ring (cyclohexanes,
  pyranoses). Aldohexopyranoses get 4C1 for D and 1C4 for L sugars; other
  rings take the chair with the smaller sum of A-values of the axial groups.
  Fused or spiro rings, a ring double bond, more than one ring or ring
  heteroatoms other than one oxygen are refused with the reason ("'naphthalene'
  has no chair view: its six-membered ring is part of a fused or spiro ring
  system").
- **Fischer** needs a fixed configuration: α-amino acids and sugars
  (aldoses, ketoses, aldonic and uronic acids). A ring sugar ("beta-D-glucose",
  "D-fructose") gets the Fischer projection of its open-chain form, captioned
  "open-chain form"; glycosides have no Fischer view and say why.
- **Haworth** is for sugar rings whose stereocentres are all set; an open
  anomeric centre is drawn as a wavy bond.
- **Newman** looks along a C–C single bond between two sp³ carbons of the main
  chain (*"Newman projection of butane along C2–C3, gauche"*). The front carbon
  is the point where three bonds meet, the rear carbon the circle; in eclipsed
  positions the rear bonds are drawn slightly turned so both stay visible.
  Bonds are named by locants along the longest carbon chain, numbered by the
  lowest-locant rule (`newman_bond="2-3"`, the front atom is the lower locant);
  the default is the most substituted bond, then the one nearest the middle of
  the chain. `newman_dihedral` sets the torsion angle between the reference
  groups (the continuing main chain, else the group of highest CIP priority),
  signed as in IUPAC: positive when the front bond turns clockwise to eclipse
  the rear one. 180° is antiperiplanar (anti), ±60° synclinal (gauche), ±120°
  anticlinal and 0° synperiplanar (both eclipsed); other angles are drawn
  without a name. The clockwise order of the substituents follows the
  molecule's stereochemistry, so meso- and (2R,3R)-2,3-dibromobutane look
  different; an open stereocentre is drawn and reported as open. The panel
  offers bond chips and turns the rear carbon in 60° steps. C–O and C–N bonds
  are not offered: oxygen and nitrogen carry a lone pair instead of a third
  substituent.
- **3D** computes one conformer (RDKit ETKDGv3, then MMFF or UFF) and shows it
  as a ball-and-stick model with explicit hydrogens. Drag to rotate. The SDF
  file goes to `~/chempane-output/3d/`. `generate_3d` opens the 3D model
  directly (*"Show methane as a rotatable 3D model"*).

The views are drawn in the panel only and write no files; **Export PNG** saves
the view you are looking at to `~/chempane-output/png/`.

## Styles and abbreviations

- `render_style`: `"compact"` for small figures in a two-column layout,
  `"presentation"` for slides, `"grayscale"` for black-and-white printing. Empty
  means the default look.
- `abbreviate_groups`: draws common substituents as Ph, Bn, OMe, OAc, tBu, CO₂H,
  Boc, Ts, TBS. *"Draw `CC(C)(C)OC(=O)N[C@@H](Cc1ccccc1)C(=O)OC` with
  abbreviated groups"* (Boc-Phe-OMe):

  <img src="images/abbreviate-groups.png" alt="Boc-phenylalanine methyl ester drawn with the labels Boc, Bn and MeO" width="300">

  An abbreviated drawing has no All H view and no group highlighting in the
  panel.

## Several structures and comparisons

- *"Draw adrenaline, noradrenaline and dopamine, each as its own file"*:
  `batch_generate` draws each one and reports names it could not resolve.
- *"What is the difference between ibuprofen, naproxen and ketoprofen?"*:
  `compare_molecules` draws two to four structures side by side and highlights
  what differs from the shared scaffold.

<img src="images/compare-nsaids.png" alt="Ibuprofen, naproxen and ketoprofen side by side; the differing atoms are highlighted in red" width="640">

## File formats

`generate_molecule`, `batch_generate` and `generate_reaction` write PNG and SVG
by default. Ask for ChemDraw format ("also as CDXML") and Claude adds `"cdxml"`
to `formats`; the CDXML file opens in ChemDraw for further editing. Figures that
are not structures (spectra, TLC plates) refuse CDXML. CDXML is round-trip
validated, but PNG and SVG are the outputs the pixel tests cover.

## Limits

- A name PubChem, NCI and OPSIN do not know is not drawn; pass the SMILES.
- Without Java, systematic IUPAC names are resolved online only.
- A name that resolves to more than 200 heavy atoms is not drawn as a skeletal
  formula; proteins get a cartoon instead
  ([Peptides and proteins](peptides-and-proteins.md)). A SMILES you pass is
  always drawn.
- Chair: one saturated six-membered ring only. Fischer: open chains, and ring
  sugars as their open-chain form; no glycosides. Newman: C–C single bonds of
  the main chain outside rings only; the hosted connector has no Newman view.
- The chair view places every substituent axial or equatorial, also when the
  input leaves a stereocentre open; the panel then reports the unspecified
  stereocentres. Pass a SMILES with stereo marks when the conformation matters.
- 3D is one conformer to look at, not a conformational search.
