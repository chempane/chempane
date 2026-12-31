# Reactions and mechanisms

How to get a reaction scheme with conditions and a balance check, and a
curved-arrow mechanism you can step through. The tools are
`generate_reaction` and `generate_mechanism`. The worked example at the end
draws a three-step synthesis: benzene → nitrobenzene → aniline → acetanilide.

## Reaction schemes

*"Draw the esterification of acetic acid with ethanol, sulfuric acid as
catalyst, under reflux, as an equilibrium"*:

<img src="images/reaction-esterification.png" alt="Acetic acid + ethanol ⇌ ethyl acetate + water, H2SO4 (cat.) above and reflux below the equilibrium arrow" width="640">

- **Species** are names or SMILES, as for single structures
  ([Drawing structures](drawing.md)). In the panel each one is labelled with
  its name; a SMILES is labelled with its formula.
- **Conditions** go above the arrow (`conditions`) and below it
  (`conditions_below`). Formula digits are subscripted: H2SO4 becomes H₂SO₄.
- **Arrows**: forward (→), equilibrium (⇌) or retrosynthetic (⇒, target on the
  left).
- **Files**: PNG and SVG in one folder per scheme under `~/chempane-output/`;
  add CDXML on request.

## Balance check and Apply coefficients

The panel counts atoms and charge on both sides of the drawn equation
(reagents in the arrow text do not count) and shows a badge:

- **balanced**: atoms and charge agree.
- **not balanced: …** with the difference, and a suggestion when whole-number
  coefficients exist. **Apply coefficients** redraws the scheme with them.
- **not balanced** without a suggestion when no coefficients can balance the
  species you drew, typically because a by-product is missing.

**Atom economy.** For a balanced equation, or with the suggested coefficients when the drawn one is not balanced, the result gives the atom economy
for the first product: its molar mass times its coefficient, divided by the
summed molar masses of all reactants times theirs (acetic acid + ethanol →
ethyl acetate + water: 88.11 / 106.12 = 83.0 %). The panel shows it next to
**balanced**; the answer carries the working. Reagents in the arrow text are
not counted, and with a retro arrow the target is the first species on the left.

| Prompt | Panel |
|---|---|
| *"Draw H2 + O2 → H2O as a reaction scheme"* | <img src="images/panel-reaction.png" alt="Note 'not balanced: left: +1 O' with the suggestion 2 H2 + O2 → 2 H2O and the Apply coefficients button" width="420"> |
| click **Apply coefficients** | <img src="images/panel-reaction-applied.png" alt="2 H2 + O2 → 2 H2O, marked balanced, with an Undo button" width="420"> |

The badge only checks; it never changes the drawing on its own. If you ask
for "a balanced equation", Claude often passes the coefficients itself, and
then there is no button to click.

## Mechanisms

*"Show the SN2 mechanism of (R)-2-bromobutane with cyanide step by step"*:

<img src="images/panel-mechanism-step1.png" alt="Earlier mechanism panel showing cyanide attacking (R)-2-bromobutane from the back" width="420">

The **Overview** shows the whole sequence. **Views** (SN2, E2) or **Step by step**
shows one drawing at a time with **Back / Next**. The drawings use your substrates:

| Family | What it takes | Drawings |
|---|---|---|
| SN2 | a methyl, primary or secondary alkyl halide and one anionic nucleophile (OH⁻, CN⁻, I⁻, Br⁻, RO⁻, phenoxide, N₃⁻, RS⁻/HS⁻); a stereocentre is inverted | One concerted step shown as reactants with backside attack, the transition state and the products (here (S)) |
| SN1 | a tertiary or benzylic halide with water, an alcohol or one of those anions except phenoxide | 6: reactants, leaving group departs, carbocation, nucleophilic attack, deprotonation of the oxonium ion, products |
| Fischer esterification | one carboxylic acid and one primary or secondary alcohol | 8, joined by ⇌; a second solvent molecule carries the proton instead of a free H⁺ |
| E2 | an alkyl chloride, bromide or iodide with a β-hydrogen and hydroxide or an alkoxide (RO⁻) | One concerted step in 2 views: the base takes the β-H while the leaving group departs, H and X anti-periplanar; then the products. The more substituted alkene (Saytzeff); with *tert*-butoxide the less substituted one (Hofmann) |
| E1 | a tertiary or secondary benzylic halide in water or one alcohol (water if no solvent is named) | 3: the leaving group departs, the carbocation loses a β-H to the solvent, products (the more substituted alkene) |
| HX addition (`addition_hx`) | one alkene with a single, unconjugated C=C and HCl, HBr or HI | 3: the π bond takes the proton, the halide attacks the more stable carbocation, product with Markovnikov orientation |
| Basic ester hydrolysis (`ester_hydrolysis_base`) | one alkyl ester (not a lactone) and hydroxide | 4: OH⁻ adds to C=O, the tetrahedral intermediate (O⁻) expels the alkoxide, the alkoxide takes the acid's proton, products: carboxylate and alcohol |

When elimination competes, a note under the title says so and only the
substitution is drawn. For *t*-butyl bromide with water: "E1 elimination
competes: the carbocation can also lose a β-hydrogen and give an alkene, more
so on heating." The eliminations carry the same note the other way round: E2
names the SN2 competition for primary and secondary halides, E1 always names
SN1. HX addition names the Markovnikov rule, and for HBr the radical
(anti-Markovnikov) path with peroxides, which is not drawn. Basic ester
hydrolysis notes the name saponification, the mechanism symbol B<sub>AC</sub>2,
and why it runs to completion: the alkoxide deprotonates the acid, and the
carboxylate no longer reacts with the alcohol.

Outside these limits the tool refuses with the reason. An allylic halide in
SN1 gets: "the allyl cation is delocalised and the nucleophile attacks at both
ends (allylic rearrangement, two products); that is not drawn". HX addition
refuses an alkene whose two ends give equally stable cations but different
products (a mixture), a cation that would rearrange (3-methylbut-1-ene),
conjugated dienes and ethene (a primary cation). E2 and E1 refuse a halide
whose two β-carbons give two different, equally substituted alkenes. For any
other reaction (Diels–Alder, bromine addition, aldol …) Claude draws the net
scheme with `generate_reaction` and says that the arrow mechanism is not drawn.

Mechanisms are drawn in the panel only and write no files; **Export PNG**
saves the current step (for SN2 and E2, the current view), or in Overview all of
them in one picture.

**Practice** is a third tab for working through a mechanism yourself: each step
is shown without its curved arrows and without its label, with the question what
happens next (which bond breaks, which forms, where the electrons go). **Show
arrows** reveals the arrows and the label of that step (**Show step** or **Show
view** for a drawing without arrows, such as the reactants, an intermediate or
the transition state); **Next step** moves on with the next one covered again.
**Back** shows steps you already revealed as revealed; after the last step,
**Start over** covers everything again. The notes (competing
reactions, orientation) stay covered until the last step is revealed, since they
give outcomes away. Practice has no overview, Export PNG
appears once the step is revealed, and **Give me a hint for this step** asks Claude
for a hint without the answer (in hosts that let the panel write messages).
Claude is told which step you are on and which are still covered, and is asked
to give hints instead of the solution.

## Worked example: benzene to acetanilide

A three-step sequence from an introductory organic chemistry course, one
scheme per step. Every species is a plain name.

**Step 1, nitration.** *"Draw benzene + nitric acid → nitrobenzene + water,
conc. H2SO4 over the arrow, 50 °C below"*. The badge says **balanced**.

<img src="images/sequence-1-nitration.png" alt="Benzene + nitric acid → nitrobenzene + water, H2SO4 (conc.) above and 50 °C below the arrow" width="640">

**Step 2, reduction.** *"Nitrobenzene + hydrogen → aniline + water, Pd/C"*.
Drawn with all coefficients 1, the badge says "not balanced: left: +1 O;
right: +2 H" and suggests "C₆H₅NO₂ + 3 H₂ → C₆H₇N + 2 H₂O":

<img src="images/sequence-2-reduction.png" alt="Nitrobenzene + H2 → aniline + H2O with Pd/C, all coefficients 1" width="640">

**Apply coefficients** redraws it as balanced:

<img src="images/sequence-2-reduction-balanced.png" alt="Nitrobenzene + 3 H2 → aniline + 2 H2O with Pd/C" width="640">

**Step 3, acetylation.** *"Aniline + acetic anhydride → acetanilide + acetic
acid"*. The badge says **balanced**.

<img src="images/sequence-3-acetylation.png" alt="Aniline + acetic anhydride → acetanilide + acetic acid" width="640">

Larger molecules work the same way. *"Draw the hydrolysis of sucrose to
alpha-D-glucose and beta-D-fructose with invertase over the arrow"* is
balanced as drawn:

<img src="images/reaction-sucrose-hydrolysis.png" alt="Sucrose + water → alpha-D-glucose + beta-D-fructose, invertase above the arrow" width="640">

## Limits

- One arrow per scheme. A sequence is one scheme per step.
- The balance check counts what is drawn. By-products and reagents you leave
  out make a step look unbalanced.
- Curved-arrow mechanisms: SN1, SN2, E1, E2, HX addition, Fischer
  esterification and basic ester hydrolysis only, each within the substrate
  limits above. Where substitution and elimination compete, only the requested
  path is drawn and a note names the other. E/Z isomers of an elimination
  product are not distinguished, and a cyclohexane drawing does not show the
  trans-diaxial chair that E2 needs.
- Large species are drawn small in a scheme file; the single-structure
  drawing is easier to read. The panel keeps the normal bond scale and stacks
  the scheme when the row gets too small.
