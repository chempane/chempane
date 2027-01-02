# Tools in detail

What each tool of chempane does, the options on the drawing tools, the
`pharma` and `full` profiles and the known limits. The short overview with example prompts is
the [tool table in the README](../README.md#tools).

Files go to `~/chempane-output/`.

- [Draw](#draw) · [Lab graphics](#lab-graphics) · [Look up](#look-up) ·
  [Calculate](#calculate) · [Anki](#anki)
- [Options on the drawing tools](#options-on-the-drawing-tools)
- [Profiles](#profiles)
- [Limitations](#limitations)

## Draw

**Structures.** `generate_molecule` takes a name (English, IUPAC, many German
trivial names) or SMILES. Names resolve through OPSIN, PubChem and NCI, with
English, counter-ion, form and rotation-sign spellings as fallbacks, and a
direct hit is cross-checked against the other source (free form over salt
unless the name says salt, the more defined stereo form wins); a pinned
identity test checks 67 inputs against their InChIKey, and family names such
as "xylene" return an isomer picker instead of a silent guess. The panel
shows formula, molar mass and CAS number (with copy buttons) and the
functional groups; tabs switch between Structure, Data (the PubChem data
sheet) and Study, the drawing bar offers a rotatable 3D model, and the footer
holds PNG export and an Anki card. When the name was found under another
spelling, a "Found as" line says which. The answer also carries descriptors computed locally from the structure: rotatable bonds, fraction of sp³ carbons, rings and aromatic rings, and the number of stereocentres. Fischer and Haworth projections, the chair conformation of a
cyclohexane or pyranose ring, the Newman projection along a C–C bond (`newman_bond`, `newman_dihedral`) and
all-H drawings are a `view` option and panel buttons.

**Peptides.** A three-letter sequence is built offline, even when no database
knows it: `Ala-Trp-Lys-Ser-Gly`, `ala-gly`, `D-Ala-Gly`, `Ac-Ala-Gly-NH2`,
`cyclo(Arg-Gly-Asp-D-Phe-Val)`. Free termini (H-…-OH) are the default. The
one-letter code needs the prefix `peptide:` (`peptide:AGS`, lowercase = D
residue, `peptide:Ac-AG-NH2`, `peptide:cyclo(RGDfV)`), because without it
"AGS" is a name (ATPγS) and "CCC" is propane. Linear peptides of five or more
residues are laid out as a stretched backbone. Names with a protecting group
or ester (`Boc-Ala-OH`, `Asp-Phe-OMe`) and trivial names (`Met-enkephalin`) go
to the databases as before. "X zwitterion" resolves X and charges its
α-amino and α-carboxyl group, keeping the stereo of X.

**Proteins.** Enzymes, antibodies and large peptide hormones have no readable
skeletal formula. `generate_protein_or_antibody` (image files + rotatable panel) draws
them as a **cartoon**; `generate_molecule` and `generate_3d` give the same
answer for a protein name. A tool of its own because Claude Desktop shows the
model only tool names before it loads any description — without "protein" in
a name, protein requests went to the host's own drawing tool. A name that is
not a protein (caffeine, a SMILES) gets a message pointing at
`generate_molecule` instead of a picture. The cartoon (ribbon diagram):
α-helices as ribbons, β-strands as flat arrows pointing to the C-terminus,
loops as a thin tube, from the backbone atoms (N, Cα, C, O) of an
experimental structure (PDB) or, without one, of the AlphaFold model. The
view is the principal-axis view (longest extent horizontal, N-terminus
left, tilted when that shows less overlap; a rotation, never a mirror
image), coloured by secondary structure or — for several chains — by chain.
Bound groups near the protein (heme, metal ions, bound inhibitors)
are drawn as sticks and spheres and named in the
legend; water, buffer components, detergents, simple salts and glycans are
left out.
Secondary structure comes from the entry's HELIX/SHEET records; an entry
without them (some NMR and cryo-EM files) gets its own DSSP-style
assignment (Kabsch & Sander), and the message says so. Old entries whose
annotation omits helices (1LYZ helix D, 2PTN's C-terminal helix) get those
helices filled in from the same assignment — only where the annotation says
loop over the whole computed helix of six or more residues. PNG and SVG land in
`~/chempane-output/proteine/`; title, subtitle and image always name
protein, organism and source.

**The protein panel.** The cartoon is rendered with
[Mol*](https://molstar.org) 5.13.1 (MIT; Sehnal et al. 2021), the viewer
RCSB and PDBe use, with ambient occlusion and outlines. Drag to rotate,
pinch or ⌘/Ctrl+scroll to zoom (plain scrolling keeps scrolling the chat),
right-drag to move; colour by secondary structure, chain (several chains),
rainbow N→C (always offered) or — for AlphaFold models — pLDDT confidence;
Cartoon/Trace toggle; Reset. Antibodies get a Structure | Scheme toggle: the
IgG domain scheme is drawn in the panel itself (light and dark theme); a
general antibody name opens on the scheme, an antibody with its own Fab
structure opens on the structure and marks in the scheme which Fab arm it
is. The panel follows the host's light/dark theme; the files stay light. Export
PNG saves the cartoon as shown, at three times the panel resolution. The
engine is about 2.5 MB of the panel file but only runs when a protein is
shown. If the host has no WebGL (or blocks the script), the panel keeps the
SVG backbone trace and says so — never an empty area.

- **Which entry.** One place (`resolver.protein_choice`) decides for message,
  picture and `lookup` data sheet. First a curated lab-standard table (each
  row checked against UniProt and RCSB on 10.11.2026): hen egg-white
  lysozyme (1LYZ), bovine trypsin (2PTN) and chymotrypsin (4CHA), RNase A
  (7RSA), BSA (4F5S), bovine liver catalase (8CAT), HRP (1ATJ), GFP (1GFL),
  proteinase K (2PRK), streptavidin (1STP), Taq polymerase (1TAU), human
  insulin (3I40; porcine 4INS named as the alternative), haemoglobin A
  tetramer (2HHB), horse/sperm-whale myoglobin, carbonic anhydrase II (3KS3),
  yeast/horse-liver ADH, firefly luciferase, pepsin, papain, thrombin and
  testis ACE (1UZE). An organism in the name selects the
  row ("Lysozym Huhn", "Rindertrypsin", "human lysozyme"); the message names
  the other common sources. Then gene symbols in bacterial style (`RecA`,
  `LipA`, `GroEL`: lower–lower–Upper) go to UniProt's gene field, reviewed
  entries first, with the other organisms named; everything after the
  symbol (or after "from"/"aus") filters by organism, also genus or short
  form (`RecA Bacillus`, `RecA from B. subtilis`), then unreviewed
  (TrEMBL) entries count too and are labelled so. If no entry carries the
  gene name for that organism, the entry is found by the protein name the
  other entries carry, and the message says so. All-caps abbreviations stay
  compounds (`PABA`, `ATP`, `NADH`, `DMSO`, `EDTA`). Measured cost: 0.2–0.5 s
  per gene lookup, about 0.9 s with the organism fallback.
- **Antibodies.** A table of wild-type Fab structures checked by RCSB
  title (trastuzumab 1N8Z, rituximab 4KAQ, adalimumab 4NYL, cetuximab 1YY9,
  nivolumab 5WT9, infliximab 4G3Y, omalizumab 2XA8, ofatumumab 3GIZ;
  pembrolizumab 5DK3 as intact IgG4), labelled "Fab fragment, not the full
  IgG", antigen chains left out. Any other antibody name ("anti-GFP",
  "IgG", "Antikörper", an unknown -mab) gets the architecture of an intact
  IgG (1HZH, "not <name>"). Both write the IgG domain scheme as a second
  file (heavy chain blue, light chain orange, inter-chain disulfides, N297
  glycan).
- **Limits.** No side chains; bound groups only as described above (up to
  16, none from other copies of the crystal); one model, one copy of a
  multi-copy crystal; up to 3000 residues. 3₁₀- and π-helices are drawn as
  loops. A
  predicted model says "AlphaFold model, predicted" and shows mean pLDDT;
  residues below 70 are pale in the image file, and the panel's Confidence
  colouring shows the four pLDDT classes. Without network the protein message stays,
  with the reason, and nothing is drawn.
- **Privacy.** A protein name goes to UniProt, PDBe (best structure), the
  RCSB ModelServer or the AlphaFold DB. Sources and licences: PDB (wwPDB,
  CC0, cited with the PDB ID), AlphaFold DB (CC BY 4.0; Jumper et al. 2021,
  Varadi et al. 2024), UniProt (CC BY 4.0) — each image carries its line.
- `batch_generate` and `compare_molecules` still draw no proteins; their
  message points at `generate_protein_or_antibody`.

Which names count as a protein, for names outside the table:

- A name that UniProt (Swiss-Prot) lists as a protein — "lysozyme",
  "Trypsin", "hemoglobin", German "Lysozym", "Katalase", "Kollagen" — is
  drawn as a cartoon, and the message gives the entry: name, accession, organism, length and mass (marked
  as precursor when a signal peptide or propeptide is cleaved off), and a
  pointer to `lookup` with topic `biochem` (data sheet: function, EC number,
  catalysed reaction with Rhea ID, cofactors, and which structure is drawn). Enzyme names (ending in -ase or
  -zyme) are checked before the structure databases, because PubChem files a
  peptide fragment under "lysozyme" and an acyl-CoA under "alcohol
  dehydrogenase". Other names ask UniProt only after every structure source
  answered "unknown" — never when they were unreachable.
- Antibody names (INN stem -mab, "trastuzumab") are drawn as described under
  Antibodies. UniProt does not list therapeutic antibodies under their INN,
  so the message gives no length or mass.
- A name that resolves to a structure with more than 200 heavy atoms is not
  drawn as a skeletal formula. If UniProt lists it as a protein (insulin,
  calcitonin), it is drawn as a cartoon instead; otherwise (glucagon, 246
  heavy atoms) the message gives formula, mass, heavy atoms and the number of
  residues. Palytoxin (186),
  oxytocin and 20-residue peptides are still drawn. A SMILES or a peptide
  sequence you pass yourself is always drawn.

**Metal tetrapyrroles.** Heme, hemin, zinc protoporphyrin,
copper phthalocyanine and related complexes are drawn as in a
textbook: undistorted macrocycle, metal in the centre, bonded to the four ring
nitrogens. A nitrogen anion paired with a positive metal charge is drawn as a
plain bond (both charges cancel), any remaining nitrogen as a dative arrow
N→M; heme thus shows two lines, two arrows and no charges. The bonds exist
only in the drawing — formula, InChIKey, CAS and the SMILES used for the data
sheet are those of the database record (which lists the metal as a separate
ion). The CDXML file keeps the record's bonds, with the metal placed in the
centre. Metal-free porphyrins get the same undistorted ring. When the layout
would cross or stretch bonds (chlorophyll a, bacteriochlorophyll a, the
cobalamins), the drawing stays as before.

A small built-in table keeps the structures of a few metal tetrapyrroles
(heme b, hemin, heme d1 and related iron complexes) stable: they resolve
offline to fixed structures in one notation (carboxylic acids, Fe²⁺ with two
N⁻), so they look alike side by side and do not depend on which PubChem record
a name points to that day. Accepted names include "heme", "Häm", "protoheme",
"hemin", "Hämin".

<p align="center"><img src="../assets/caffeine.png" alt="Caffeine structure, rendered by generate_molecule" width="380"></p>

**Comparisons.** `compare_molecules` draws two to four structures side by
side, keeps the shared scaffold neutral and highlights what differs. Two structures are
aligned on the scaffold where possible, and the panel names what differs
("OH → OCOCH₃") so you can pick it. Differences in stereochemistry are not highlighted:

<p align="center"><img src="../assets/demo-compare.gif" alt="Ibuprofen, naproxen and ketoprofen side by side with differences highlighted in the chat panel" width="800"></p>

**Reaction schemes.** `generate_reaction` draws reactants, products and
conditions above and below a forward (→), equilibrium (⇌) or retrosynthetic
(⇒) arrow; formula digits are subscripted (H2SO4 → H₂SO₄):

<p align="center"><img src="../assets/demo-reaction.gif" alt="Fischer esterification with an equilibrium arrow and conditions above and below it in the chat panel" width="800"></p>

**Mechanisms — seven families, drawn with your molecules.** `generate_mechanism`
draws SN2, SN1, E2, E1, HX addition to alkenes, Fischer esterification and basic
ester hydrolysis with the substrates you name, with curved electron-flow arrows
and an **Overview**. **Back / Next** navigates the **Views** tab for SN2 and E2
(one concerted step) and **Step by step** for the other mechanisms.
Pick a curved arrow to see where its electrons start and end.
SN2 shows one concerted step across views of the reactants, transition state and products. It
takes a methyl, primary or secondary alkyl halide with one anionic nucleophile
(OH⁻, CN⁻, I⁻, Br⁻, RO⁻, phenoxide, N₃⁻, RS⁻/HS⁻) and inverts a stereocentre; SN1 takes a
tertiary or benzylic halide with water, an alcohol or one of those anions except phenoxide (an
allylic halide is refused: its cation gives two products); Fischer takes one
carboxylic acid and one primary or secondary alcohol; its steps are joined
by ⇌ and a second solvent molecule carries the proton instead of a free H⁺.
E2 takes an alkyl halide with a β-hydrogen and hydroxide or an alkoxide and
draws the more substituted alkene (the less substituted one with *tert*-butoxide);
E1 takes a tertiary or secondary benzylic halide in water or an alcohol; HX
addition takes one alkene and HCl, HBr or HI and draws the Markovnikov product
via the more stable carbocation; basic ester hydrolysis takes one alkyl ester
and hydroxide and ends in carboxylate and alcohol.
When substitution and elimination compete (a secondary halide with a strong or
bulky base, an SN1 cation with a β-hydrogen, an E1 cation that the solvent can
also attack) a note under the title says so; only the requested path is drawn.
Anything outside these limits gets an error with the reason. Other mechanisms
are not available.

<p align="center"><img src="../assets/wave1-mechanisms.png" alt="Second step of SN1, SN2 and Fischer esterification, each with curved electron-flow arrows, drawn from the step SVGs that generate_mechanism returns" width="960"></p>

**3D.** `generate_3d` embeds one conformer (ETKDGv3, then MMFF or UFF), opens a
ball-and-stick panel you drag to rotate (with **Reset view**, formula and molar
mass) and writes an SDF file. Tap two atoms for the distance, three for the angle
and four for the torsion angle, all in this computed conformer; the same model is behind the `3D` button of every
molecule panel:

<p align="center"><img src="../assets/wave1-3d.png" alt="Ball-and-stick projection of the caffeine conformer that generate_3d embeds; the panel shows the same atoms and lets you rotate them" width="420"></p>

## Lab graphics

These tools draw the numbers they are given — peak positions, Rf values, pKa
values. For a named compound the model supplies typical literature values;
check them before they go into a report.

Hovering over a titration curve, species distribution, continuous spectrum,
concentration–time or dose–response curve shows the values at the pointer.
Click or tap to hold a reading. On repeated oral dosing curves the pointer
snaps to a dosing time within three CSS pixels. With the chart focused,
use the left and right arrows to move, Shift for larger steps, Home and End
for the edges and Escape to clear the marker. In compatible hosts, choose
**Explain this point** or ask Claude to [mark a value](lab-graphics.md#reading-a-curve-together).

In titration, species, dose-response and concentration-time curves, **Change values** lets you
change an input with a slider or a number and redraws the curve. The pale line is
Claude's original curve. Changing a value writes no file; the export button exports the new curve
without the pale line.

These diagrams, energy profiles and calibration lines also carry named points: equivalence
points, pKa values, bands, levels. Pick one with a button or a click; two show the
difference where the diagram has one. **Continue in chat** asks about the selection, Escape clears it.
Titration curves, species distributions and calibration curves group longer
lists of results under **Key values**.

**Spectra.** `generate_spectrum` draws IR, NIR, Raman, UV/Vis, fluorescence,
ORD, CD, ¹H/¹³C NMR and mass spectra with the axis conventions of each type
(inverted wavenumber axis for IR, ppm from right to left for NMR, bars for MS):

<p align="center"><img src="../assets/aspirin-ir.png" alt="Schematic aspirin IR spectrum with separate ester and acid carbonyl bands" width="560"></p>

**TLC plates.** `generate_tlc` draws start line, solvent front, one labelled
lane per application point, the Rf value at every spot, and the mobile phase
and detection as a caption. An optional `color` per spot (yellow, orange, red, pink,
purple, blue, blue-green, green, yellow-green, brown, gray) draws it as seen on the
plate. Pick two spots to read ΔRf:

<p align="center"><img src="../assets/tlc-wave2.png" alt="TLC plate sketch with three lanes: starting material at Rf 0.30, product at 0.65, co-spot with both; mobile phase hexane/ethyl acetate 7:3" width="500"></p>

**pH curves.** `generate_titration_curve` computes pH against titrant volume
from the exact charge balance and marks equivalence points, the buffer points
at half-equivalence and an optional indicator band.
`generate_species_distribution` plots the fraction of each protonation
species across pH 0–14:

<p align="center">
  <img src="../assets/wave2-titration-acetic.png" alt="Titration curve of 0.1 M acetic acid with 0.1 M NaOH: equivalence point at 25 mL, buffer point on the curve at pH 4.76, phenolphthalein band" width="420">
  <img src="../assets/wave2-species-phosphoric.png" alt="Species distribution of phosphoric acid over pH with pKa crossovers" width="420">
</p>

**Energy profiles.** `generate_energy_profile` draws energy against the
reaction coordinate. With `energies` (the stationary points in order:
reactants, transition state, intermediate … products) it labels each step's
barrier and the overall change with arrows and numbers, and names the
rate-determining step; `quantity` picks potential energy (Eₐ, ΔE), enthalpy
(ΔH‡, ΔH) or Gibbs energy (ΔG‡, ΔG). Without numbers, `template` draws a
textbook shape (`exothermic`, `endothermic`, `sn1_e1`, `sn2_e2`, `catalysis`)
with an unlabelled energy axis, marked "schematic, not to scale".
`catalyzed_energies` adds a second path, which must start and end at the
same levels.

## Look up

- **`lookup`** answers one question as text, picked by `topic`: `properties`
  (formula, mass, CAS, InChIKey), `safety` (GHS statements, pictograms, signal
  word), `physical` (melting and boiling point, solubility, density), `biochem`
  (ChEBI classification, UniProt entries; for a protein name a UniProt data
  sheet with function, EC number, length, mass and PDB IDs) or `pathway`
  (KEGG pathways).
- **`lookup_molecule_data`** opens the molecule panel with its **Data** tab
  open: the PubChem + GHS data sheet, with structure, 3D and export one click
  away. The **Data** tab of every molecule panel calls it too, so a drawn
  structure is one click away from its data sheet.
- **`predict_spectrum`** lists the IR bands a structure should show (intensity,
  band shape), what a measured wavenumber could belong to, and how many ¹H
  signals to expect with their integral ratio. It is rule-based: no chemical
  shifts in ppm, and diastereotopic protons count as one signal. The answer
  opens in a panel; pick an IR band to ask Claude about it.

<p align="center"><img src="../assets/lookup-datasheet.png" alt="Caffeine data sheet from lookup_molecule_data: structure on the left, PubChem properties (CID, IUPAC name, formula, molar mass, XLogP, TPSA, InChIKey) and the GHS signal word Warning with H302 on the right" width="760"></p>

Lookups need an internet connection. A missing value is not evidence that a
property or hazard is absent. The CAS number comes from PubChem's CAS section
(check digit verified, CAS Common Chemistry preferred, otherwise the majority
of sources); when the sources disagree evenly, the field stays empty.

## Calculate

**`calculate_ph`** covers weak and strong acids and bases, buffers (ratio and
capacity), buffer recipes down to weighable masses, and the ionised fraction of
a drug at a given pH. It solves the same exact charge balance that draws the
titration curve and prints the textbook approximation beside it; where the two
disagree, the answer says the approximation's assumptions no longer hold.
10⁻⁸ M HCl comes out at pH 6.98, not 8, and 2 M HCl at −0.30 with a note that
0–14 is no physical limit and that concentrated solutions follow activities,
not concentrations. You supply the pKa values.

The calculators open a panel with the result, any warnings and the working: one
button per step with formula, substituted numbers and value. Pick a step and
**Continue in chat** asks Claude about it with its numbers. Long groups are
folded; **Show all** opens them. Claude also gets the full working as text. The
same panel serves `calculate_lab`, `calculate_solution`, `calculate_content` and
`calculate_pharmacokinetics` ([profiles](#profiles)).

<p align="center"><img src="../assets/calculate-ph.png" alt="Two calculate_ph answers: 0.1 M acetic acid at pH 2.88 with the exact value beside the textbook approximation, and 1e-8 M HCl at pH 6.98 with the note that −log c would wrongly give pH 8" width="760"></p>

## Anki

**`export_anki_deck`** writes a ready-to-import `.apkg` with rendered
structures: structure ↔ name drills (optionally both directions), cloze cards,
identity reactions and spectrum band assignments, with tags and
`Parent::Child` subdecks. Re-exporting a deck updates its cards instead of
duplicating them. With the AnkiConnect add-on the cards go straight into the
running Anki. `curated_deck_id` picks a small bundled starter deck instead of
your own cards. The panel previews the first four cards with front, back and picture.
The molecule panel's **Add to Anki** button adds a single structure card.

<p align="center"><img src="../assets/anki-card.png" alt="An Anki card from export_anki_deck: the front asks to name the aspirin structure, the back repeats the structure and answers Aspirin (acetylsalicylic acid)" width="760"></p>

## Options on the drawing tools

- **`formats`** — `["png","svg"]` by default; add `"cdxml"` for ChemDraw on
  `generate_molecule`, `generate_reaction` and `batch_generate`. Figures that
  are not structures (spectra, TLC plates) reject CDXML with an error.
- **`abbreviate_groups=True`** — draws common substituents as Ph, Bn, OMe, OAc,
  tBu, CO₂H, Boc, Ts, TBS.
- **`render_style`** — `"compact"` for small figures in a two-column layout,
  `"presentation"` for slides, `"grayscale"` for black-and-white printing.
  Empty means the default look.
- **`annotate_stereo=True`** — prints CIP descriptors (R/S, E/Z) on the drawing
  (`generate_molecule`, `batch_generate`).
- **`highlight`** — marks one part of the structure in the files and the panel
  (`generate_molecule` only): a functional group (`"ester"`), `"stereocenters"`,
  `"sp3"`/`"sp2"`/`"sp"`, `"heteroatoms"`, `"rings"` or a SMARTS pattern. See
  [Drawing](drawing.md#marking-a-part-of-the-structure).

## Profiles

| Profile | Tools | Contents |
|---|---|---|
| `mvp` (default) | 20, 16 with a panel | the five areas above |
| `pharma` | 11, 8 with a panel | only what `full` adds to `mvp`, plus the panel's three internal helpers (`save_png`, `load_panel_part`, `redraw_plot`) |
| `full` | 28, 24 with a panel | adds a substrate-scope figure, a calibration curve, pharmacology curves and four more calculators |

The `full` profile adds, and the `pharma` profile holds:

- **`generate_scope_table`** — the substrate-scope figure of the methodology
  literature: general equation with conditions on top, products below with
  identifier, yield and optional ee/dr.
- **`generate_calibration_curve`** — least-squares line through your
  standards, unknowns read back off it, LOD/LOQ (ICH Q2 estimate from residual
  standard deviation and slope); a sample outside the calibrated range is
  labelled as extrapolated. Use `assay` for repeated readings and serial
  dilutions; keep `unknown_signals` for independent readings without sample
  preparation.
- **`generate_pk_curve`** and **`generate_dose_response`** — plasma
  concentration over time (one-compartment model, single or repeated doses,
  therapeutic window) and the Hill curve with a competitive antagonist.
- **`calculate_lab`** — [quantitative methods](#quantitative-laboratory-methods) for measured laboratory data and statistics.
- **`calculate_solution`**, **`calculate_content`**,
  **`calculate_pharmacokinetics`** — what to weigh and how to dilute, and the limiting reactant with theoretical and percent yield (`pharma` and `full` profiles); content
  determinations with Grubbs test, t-test, fat characteristics and Karl
  Fischer; half-life, AUC, steady state and loading dose, each with the working.

<p align="center"><img src="../assets/scope-suzuki.png" alt="Substrate scope figure: Suzuki coupling equation with conditions on top, below it four biphenyl products labeled 3a to 3d with yields and ee/dr notes" width="760"></p>
<p align="center"><img src="../assets/pk-curve.png" alt="Plasma concentration over time for repeated oral doses, building up to steady state around Css,av 4.76 mg/L between the MEC and MTC lines of the therapeutic window" width="640"></p>
<p align="center"><img src="../assets/dose-response.png" alt="Hill curve of an agonist and the same curve shifted to the right by a competitive antagonist" width="640"></p>

### Quantitative laboratory methods

Use `calculate_lab` in the `pharma` or `full` profile, or on the hosted connector.
Pass one example object as `analysis`. The result shows the calculation
and units. Use the field names to select units before entering measured values.
The calculator uses the model you choose. It cannot verify experimental conditions.

| For these measurements | Examples and assumptions |
|---|---|
| Titrant volumes, precipitate masses, drying loss | [Classical methods](lab-classical.md) |
| Absorbance, rotation, qNMR and electrical measurements | [Instrumental methods](lab-instruments.md) |
| HPLC and GC traces, peak areas and widths | [Chromatography](lab-chromatography.md) |
| Extraction, gas volume, temperature and density | [Physical measurements](lab-physical.md) |
| Titration endpoints, reaction rates and activation energy | [Series](lab-series.md) |
| Variance comparison (`f_test`) and purity (`mass_balance_purity`) | [Precision and mass balance](lab-precision.md) |
| Replicates, t-tests, outliers, control limits and uncertainty | [Statistics](lab-quality.md) |

Use `calculate_content` for a monograph factor or specific absorbance.
For a calibration plot or standard addition, use `generate_calibration_curve`.
Use `calculate_lab` for instrument-specific readouts and mean response factors.

### Blanks, standard addition and internal standards

Enter raw signals with `blank_signal` to subtract the same blank from standards
and samples. Omit it for already corrected measurements.

For standard addition, enter the added concentrations **at final volume**,
including the unspiked point. Here the corrected line is y = 2x + 6.
The intercept at −3 mg/L gives 15 mg/L in the aliquot and 30 mg/L before
the twofold dilution.

```json
{"concentrations":[0,2,4],"signals":[6.5,10.5,14.5],"blank_signal":0.5,
 "standard_addition":{"unit":"mg/L","aliquot_ml":5,"final_ml":25,"dilution_factor":2}}
```

For changing final volumes, supply one `final_ml` per point. Both axes are
rescaled by final volume divided by aliquot volume before fitting. Keep the
aliquot volume constant. Use this mode separately from `assay`,
`unknown_signals` and `through_origin`.

For an internal standard, pair each reading with the reference signal from
the same injection. Use the same concentration unit for both substances.
Here both corrected signal ratios are 5. The fitted concentration ratio
is 2.5, giving 10 mg/L in the measured solution and 30 mg/L before dilution.

```json
{"concentrations":[1,4,9],"signals":[21,81,61],"blank_signal":1,
 "assay":{"unit":"mg/L","internal_standard":{"concentrations":[1,2,3],"signals":[12,22,12],"blank":2},
 "samples":[{"readings":[51,101],"is_readings":[12,22],"is_concentration":4,"dilution_factors":[3]}]}}
```

### From a calibration curve to the original sample

With the local `pharma` or `full` profile, call `generate_calibration_curve`
with the following arguments for a 250 mg powder sample dissolved to 100 mL.
Two successive dilutions by factors of 2 and 5 give a total factor of 10.

```json
{
  "concentrations": [2, 4, 6, 8, 10],
  "signals": [0.102, 0.198, 0.303, 0.401, 0.498],
  "y_label": "Absorbance",
  "assay": {
    "unit": "mg/L",
    "samples": [{
      "readings": [0.351, 0.348, 0.352],
      "dilution_factors": [2, 5],
      "stock_ml": 100,
      "sample_mg": 250
    }]
  }
}
```

The plotted point is the mean of one preparation. The panel shows 7.00369 mg/L
in the measured solution, 70.0369 mg/L in the stock, and 7.00369 mg of analyte
in the original sample (2.80147 % by mass, 28.0147 mg/g). The PNG and SVG contain
the graph. The calculation appears below it in the panel.

- Use the standards' unit (`mg/L`, `µg/mL`, `ug/mL`, `mg/mL` or `g/L`). Omit
  `x_label`. The axis uses this unit automatically.
- Group repeated readings of one solution together. Put separate preparations
  in separate entries, up to 20 readings total. For two or more readings the
  panel shows sample SD of the measured concentrations and RSD for a positive
  mean. These describe repeatability only.
- Each dilution factor is final volume divided by aliquot volume. Omit
  `dilution_factors` for an undiluted sample. Supply `stock_ml` for analyte mass,
  plus `sample_mg` for mass fraction or `tablets` for mg per tablet. Only enter
  a tablet count when those whole tablets went into the stock.
- A reading outside the calibrated range, below the estimated quantitation
  limit or giving a negative concentration blocks the content calculation for
  that preparation. Check the flagged readings individually. A perfect line
  provides no residual estimate of the limits. The calculation assumes
  quantitative transfer and recovery.

### Calibration diagnostics and recovery

Set `diagnostics` to `true` alongside `assay` to plot each standard's observed
minus fitted signal against concentration. Both plots share the concentration
axis. With more than six samples and diagnostics or recovery enabled, the figure
shows markers without individual labels or guide lines. The panel retains the values for each sample.

In the example above, the measured concentration is 7.00369 mg/L. Its
approximate 95% confidence interval is 6.88433 to 7.12304 mg/L, which gives
2.75373 to 2.84922% by mass. The repeatability SD (0.04184 mg/L) describes
the individual readings. The calibration standard error (0.0375 mg/L)
uses the residual scatter of the standards and the number of readings.

The calculation assumes a linear response, independent normal errors with
constant variance and fixed standard concentrations. For slope `a`, residual
standard deviation `s`, inferred concentration `x`, `k` readings and `n`
standards, the linearized standard error is
`s / |a| × sqrt(1/k + 1/n + (x − mean(xᵢ))² / Σ(xᵢ − mean(xᵢ))²)`.
The interval uses the two-sided Student t multiplier with `n − 2` degrees
of freedom. For a fit constrained through zero the last two terms become
`x² / Σxᵢ²` and the degrees of freedom are `n − 1`.
See [Duke University's calibration example](https://chem.libretexts.org/Courses/Duke_University/CHEM_401L%253A_Analytical_Chemistry_Lab/06%253A_Instrument_Facilities_for_CHEM401L/01%253A_Analytical_Equiptment_and_Methods_for_Calibration/1.04%253A_Uncertainty_in_values_determined_from_a_Calibration_Curve).

Preparation factors and masses are treated as exact. The interval excludes
weighing, pipetting, recovery and other sources of uncertainty. It is
unavailable when residual scatter is numerically zero or the slope's
95% interval includes zero. A flagged preparation receives neither an
interval nor a recovery estimate.

For recovery, add **one** of these alternatives to an individual sample.
All concentrations refer to the final measured solution in `assay.unit`,
before multiplying back by dilution factors.

| Sample fields | Calculation |
|---|---|
| `"reference": 7` | Measured / reference × 100, giving 100.053% for the example if 7 mg/L is independently known. |
| `"unspiked": 2, "spike_added": 5` | (Measured after spiking − unspiked) / added × 100. Use matched final volumes or correct both inputs to the same volume first. |

These are separate checks. Use an independently established reference or
a measured unspiked control. The original amount is not inferred from the
spiked signal. See the [EPA definitions of control and matrix spike recovery](https://www.epa.gov/system/files/documents/2025-06/sow-sfam02.0_06122025.pdf#page=643).

### Switching profiles

To switch, set `CHEMPANE_PROFILE` and restart the server:

```bash
uv run chempane                         # mvp, the default
CHEMPANE_PROFILE=pharma uv run chempane # eight extra tools and three panel helpers
CHEMPANE_PROFILE=full uv run chempane   # all 28 tools
```

In Claude Desktop two connectors come from one installation: `chempane`
(`mvp`) and `chempane-pharma` (`pharma`), registered by both the extension
bundles and `chempane-install`. They complement each other — with both on, the
model sees every tool once; turning one on or off needs no restart. The
`pharma` profile carries the three internal panel helpers too, because its
panels call them on their own connector; the model never calls them. Up to
0.10.0, `chemdraw-pharma` started with `full`: if you used only that
connector, enable `chempane` as well, or set `"env": {"CHEMPANE_PROFILE":
"full"}` in an entry of your own for one connector with everything. An
invalid profile name stops startup with an error. Two optional vault tools
(`search_vault`, `read_vault_entry`) appear only in the `pharma` and `full`
profiles and only when `CHEMPANE_VAULT_PATH` is set.

The server keeps a small log at `~/chempane-output/server.log` (rotated at 1 MB,
two older files kept). It records start-up, requests and errors, and a name
when its lookup needed a second attempt or failed. Set
`CHEMPANE_LOG_LEVEL=DEBUG` for the full trace, which includes every lookup URL
and therefore every name you asked for.

## What leaves your machine

Drawing is local: RDKit parses, lays out and renders every structure on your
computer. Online databases are asked for names and data. In detail:

- **Recognised structures stay local by default.** For drawing, enter a valid
  SMILES or standard InChI on its own. Use `label` for display text. A
  marked SMILES such as `CC(=O)O batch 7` can be recognised even with a
  label. In mixed input, a letters-only SMILES of five or more heavy atoms
  is refused, and one of any size is refused next to a label word such as `batch`.
  Unrecognised input such as `CCO reference` can be sent in full as a name.
  The group abbreviations Me, Et, Ph, Bn, Ac, Ts, Boc, tBu, OMe and OEt are
  expanded locally where their place is unambiguous (at the start, at the end
  of the chain or a branch, or alone in parentheses), so
  `PhC(=O)CC1CCN(Boc)CC1` is drawn. An input that looks like a SMILES — a
  bracket, `=` or `#` together with an abbreviation, or `=`/`#` with an
  unreadable character — but cannot be read is refused with what was not read,
  and nothing is sent. A reaction SMILES (`A>>B`) is refused too. In `lookup`
  only, a bare run of up to five letters (`PC`, `NOS`, `CBS`, a gene symbol
  such as `RecA`) is a name, not a structure, and is sent as typed: such
  acronyms often happen to be valid SMILES, and a letters-only SMILES that
  short is at most pentane-sized. Other shorthand, including `PhCCNMe`, `MeOH`, `Et3N` or
  `Boc2O`, can be searched as a compound name.
- **The InChIKey of a structure goes to PubChem.** `generate_molecule`,
  `batch_generate`, `lookup_molecule_data`, `lookup` and the substrate titles
  of `generate_mechanism` compute the InChIKey locally and ask PubChem for the
  record with it (name, CAS number, properties, GHS). The InChIKey is a hash:
  the structure cannot be computed back from it, but anyone who already has
  the structure can compute the same key and match it. When PubChem has no
  record for the key, CAS number, logP, TPSA and H-bond counts stay empty,
  formula and molar mass are computed locally, and the result says why
  (`lookupNote`). With a typed structure, `lookup` asks by InChIKey too, then
  uses the record's CID for `safety` and `physical` and PubChem's name for that
  record for `biochem` (ChEBI, UniProt) and `pathway` (KEGG). Without a record
  it answers with what it computed locally.
- **Compound names are sent, to resolve them.** A name goes to PubChem and
  NCI CIR (in several spellings), enzyme-like names and names no structure
  database knows also to UniProt. With Java, OPSIN reads systematic names with
  locants offline; a name without locants is cross-checked against PubChem.
  `lookup` passes a name to PubChem, ChEBI, UniProt or KEGG as typed,
  depending on `topic`. A systematic IUPAC name describes a structure as
  exactly as a SMILES does: for an unpublished compound, pass the SMILES, not
  the name.
- **Protein names go to UniProt, accession numbers and PDB IDs onward.**
  A protein, enzyme or antibody name and a gene symbol (`RecA`, with the
  organism typed after it) go to UniProt; the UniProt accession number goes
  to PDBe (best structure) and the AlphaFold DB; the PDB ID to the RCSB
  ModelServer, which returns the structure file (backbone atoms and bound groups are taken from it). Names from the curated table
  (lysozyme, trypsin, trastuzumab …) skip the search and only fetch the
  structure by its PDB ID. A recognised structure is not part of these requests:
  a SMILES with brackets, ring digits or bond signs after a word (`RecA <SMILES>`) counts as a structure.

**Turning on the SMILES lookup.** In Claude Desktop, open Settings →
Extensions, then the settings of the chempane extension, and turn on
**Look up typed structures by SMILES** (both bundles have it). Elsewhere set
`CHEMPANE_SMILES_LOOKUP=1` in the server's environment (`true`, `yes` and `on`
work too; anything else means off) and restart the server. With it on, two
things change: when PubChem has no record for the InChIKey, the SMILES itself
is posted to PubChem, which standardizes it itself and may find a record the
InChIKey query missed; and `lookup`
passes a typed SMILES as written to PubChem, ChEBI, UniProt or KEGG.
`chempane-doctor` reports the setting of its own environment; the server
writes its setting to `server.log` at startup ("SMILES lookup: off" or "on").

## Limitations

- **Without Java, names need the internet.** OPSIN is skipped and names are
  resolved online through PubChem and NCI, so only names those databases index
  are found. With Java, systematic names with locants are parsed offline;
  a name without locants is cross-checked against PubChem when the network
  is there.
- **A typed structure PubChem does not know has no database fields.** By
  default its SMILES is never sent, so a structure whose InChIKey PubChem has
  no record for is drawn without name, CAS number, logP and TPSA; formula and
  molar mass are computed locally. See
  [What leaves your machine](#what-leaves-your-machine).
- **Lab graphics are drawings of given numbers.** Spectra, TLC plates and pH
  curves show the values passed in. They measure nothing; values the model
  supplied from memory need checking. TLC spot `intensity` is a drawing hint,
  not densitometry.
- **Mechanisms are seven families** (SN1, SN2, E1, E2, HX addition, Fischer
  esterification, basic ester hydrolysis), each within a stated substrate limit;
  SN1 and E1 refuse allylic halides, because the allyl cation gives two products
  and drawing one would be wrong, and so are HX additions whose cation would
  rearrange.
- **Peptides: the 20 standard residues plus Orn, Nle, Nva, Sar and Abu,
  at most 20 residues.** Above 20 the atom labels shrink below 10 px. Not
  available: disulfide bridges, side-chain (γ/ε) isopeptide links (glutathione
  only by name), phosphorylation, and residues such as Hyp, Aib, pGlu or Cit;
  a sequence containing one is looked up by name and, if no database knows it,
  the error names the residue.
- **3D is one conformer**, a plausible geometry to look at — not a
  conformational search and not an energy statement.
- **CDXML is a side path.** It is round-trip validated, but PNG and SVG are
  the primary outputs and the ones the pixel tests cover.
- **Claude Desktop often answers knowledge questions without a tool.**
  "What is the solubility of paracetamol?", expected IR bands, a pH number or
  "compare aspirin and paracetamol" were answered from memory, without a tool call, in 3 of 3
  chats each (measured 2026-11-03), even though a tool fits. Drawing and figure
  requests are not affected. Adding "use ChemDraw" (the old name) to the prompt made Desktop
  call `calculate_ph`, `lookup` and `compare_molecules` (2 of 2 chats each).
- **Claude Desktop runs the extension on macOS.** Windows is not supported yet (the launcher needs a POSIX shell), an organization's extension allowlist blocks installing it from the file, and a signature requirement blocks the unsigned bundle.
