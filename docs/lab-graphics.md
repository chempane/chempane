# Lab graphics

Schematic spectra, TLC plates, titration curves, species distributions, energy
profiles and pH calculations from the default profile, and what the connector
`chempane-pharma` (profile `pharma`, also part of `full`) adds.
These tools draw the numbers they are given. For a named compound Claude
supplies typical literature values from memory: check them before they go
into a report.

## Reading a curve together

On a curve with a live readout, click or tap to keep a reading visible.
Focus the chart and use the left and right arrows to move in small steps.
Hold Shift for larger steps. Escape clears the marker. Readings between
samples are interpolations. The exported figure keeps its original appearance.

When the host supports chat messages, **Explain this point** asks about the
selected value. A host that accepts model context also receives the selection.
In a host that supports tools offered by the panel, ask Claude to mark a value on the open curve,
for example *“Mark 12.5 mL on this titration curve.”* The view offers
`mark_plot_value` only while the curve is loaded.

## Spectra

`generate_spectrum` draws IR, NIR, Raman, UV/Vis, fluorescence, ORD, CD,
¹H NMR, ¹³C NMR and mass spectra from a peak list, each with its axis
convention: inverted wavenumber axis for IR, ppm from right to left for NMR,
bars for MS.

| Prompt | Result |
|---|---|
| *"Draw the IR spectrum of aspirin"* | <img src="../assets/aspirin-ir.png" alt="Schematic aspirin IR spectrum: broad O–H, C=O of ester and acid, aromatic C=C, C–O" width="380"> |
| *"Draw a 1H NMR of ethyl acetate"* | <img src="images/nmr-ethyl-acetate.png" alt="Schematic 1H NMR of ethyl acetate with peaks at 4.12, 2.05 and 1.25 ppm" width="380"> |

Peaks are drawn as lines of a given position, intensity and width. Splitting
patterns, coupling constants and isotope patterns are not simulated; a label
such as "CH3 (t)" is text. Which bands or how many ¹H signals a structure
should give is a different question, answered by `predict_spectrum`
([Data and lookup](data-and-lookup.md#expected-spectra)).

## TLC plates

*"TLC: educt Rf 0.3, product Rf 0.65, co-spot shows both, hexane/ethyl acetate
7:3, UV 254 nm"*:

<img src="../assets/tlc-wave2.png" alt="TLC plate with lanes starting material (Rf 0.30), product (0.65) and co-spot with both; solvent front, start line, mobile phase and detection as caption" width="420">

`generate_tlc` draws start line, solvent front, one labelled lane per
application point, the Rf value at every spot, and mobile phase and detection
as a caption. The tool takes Rf values; if you give distances ("spot 2.1 cm,
front 6.0 cm"), Claude has to convert them, so check the numbers on the plate.

## Titration curves and species distributions

| Prompt | Result |
|---|---|
| *"Titrate 0.1 M acetic acid with 0.1 M NaOH and show the curve with phenolphthalein"* | <img src="../assets/wave2-titration-acetic.png" alt="Titration curve of acetic acid: equivalence point at 25 mL, buffer point at pH 4.76, phenolphthalein band 8.2–10" width="380"> |
| *"Titrate 20 mL 0.1 M phosphoric acid with 0.1 M NaOH"* | <img src="images/titration-phosphoric.png" alt="Titration curve of phosphoric acid with three marked equivalence points at 20, 40 and 60 mL; the third shows no visible jump" width="380"> |
| *"Species distribution of phosphoric acid over pH"* | <img src="../assets/wave2-species-phosphoric.png" alt="Fractions of H3A, H2A−, HA2− and A3− of phosphoric acid against pH with crossings at the pKa values" width="380"> |

- `generate_titration_curve` computes pH against titrant volume from the exact
  charge balance, for a weak or polyprotic acid titrated with a strong base. It
  marks every equivalence point, the buffer points and, if you name an
  indicator with its range, the transition band. For phosphoric acid the third
  equivalence point is marked but shows no jump, as in a real titration in
  water.
- `generate_species_distribution` plots the fraction of each protonation
  species from pH 0 to 14.
- You supply the pKa values (Claude does from memory if you don't). They must
  be in ascending order.

## Energy profiles

*"Draw the energy diagram of an exothermic reaction with Ea = 85 kJ/mol and
ΔH = −40 kJ/mol"*, *"Energy profile of an SN1 reaction"*, *"Show how a catalyst
lowers the activation energy"*.

- `generate_energy_profile` draws energy against the reaction coordinate: a
  smooth curve through the stationary points with a horizontal tangent at each,
  never above a transition state or below a minimum.
- With numbers (`energies`, in order, reactants first, products last), maxima
  are transition states (‡) and minima intermediates; the values must
  alternate, or the error names the point that does not fit. Each step gets
  its barrier (from the minimum before it) and the whole reaction its change as
  labelled arrows; the answer repeats the numbers as text.
- The rate-determining step is the one whose transition state lies highest
  above the lowest state before it. That reads the diagram for the conditions
  it is drawn for; the IUPAC Gold Book warns that the highest point alone does
  not decide it ("Gibbs energy diagram", "rate-controlling step").
- `quantity` sets the axis and the symbols: `E` (Eₐ, ΔE), `H` (ΔH‡, ΔH,
  exothermic/endothermic) or `G` (ΔG‡, ΔG, exergonic/endergonic).
- Without numbers, `template` draws a textbook shape: `exothermic`,
  `endothermic`, `sn1_e1` (two steps via a carbocation, the first
  rate-determining), `sn2_e2` (one concerted step) or `catalysis`. The energy
  axis then carries no numbers and the figure says "schematic, not to scale".
- `catalyzed_energies` draws a catalyzed path beside the uncatalyzed one; it
  must start and end at the same values.
- The SN1, SN2, E1 and E2 mechanism panels have an **Energy profile** button that asks
  for the matching template.

## pH as a number

*"What is the pH of 0.1 M acetic acid, pKa 4.76?"* and
*"And of 10⁻⁸ M HCl?"*:

<img src="../assets/calculate-ph.png" alt="Two calculate_ph answers: 0.1 M acetic acid pH 2.88 with the textbook formula beside it; 1e-8 M HCl pH 6.98 with the note that −log c would wrongly give 8" width="640">

`calculate_ph` covers weak and strong acids and bases, buffers (pH, ratio and
capacity), buffer recipes and the ionised fraction of a drug at a given pH. It
solves the same charge balance as the titration curve and prints the textbook
approximation beside it. Measured answers:

| Question | Answer |
|---|---|
| 0.1 M acetic acid, pKa 4.76 | pH 2.88 (approximation 2.88) |
| buffer 0.1 M acetic acid + 0.05 M acetate | pH 4.46, buffer capacity 0.0768 mol/(L·pH) |
| 10⁻⁸ M HCl | pH 6.98, with the note that −log c would give 8.00 |
| ibuprofen (pKa 4.4) at pH 1.5 | 99.87 % uncharged |
| 100 mL 0.1 M buffer pH 7.4, pKa 7.2 | base : acid 1.58 : 1, 0.003869 mol acid and 0.006131 mol base; with the molar masses it gives grams |

Claude Desktop often answers a pH question from memory without calling the
tool. Add "use chempane" to the prompt to get the worked answer.

## Only in the pharma and full profiles

The connector `chempane-pharma` (profile `pharma`) adds eight tools; the
`full` profile contains them too. To use them, install the second bundle or
run `chempane-install`, and turn `chempane-pharma` on in the connector menu
next to `chempane` — both can stay on. With your own config set
`CHEMPANE_PROFILE=pharma` for a second entry or `full` for a single one
([Configuration](configuration.md)).

- `generate_calibration_curve`: least-squares line, unknowns read back,
  LOD/LOQ (ICH Q2 estimate).
- `generate_pk_curve` and `generate_dose_response`: plasma concentration over
  time and the Hill curve with a competitive antagonist.
- `generate_scope_table`: the substrate-scope figure of a methods paper.
- `calculate_lab` covers [quantitative measurements and statistics](tools.md#quantitative-laboratory-methods).
- `calculate_solution`, `calculate_content`, `calculate_pharmacokinetics`:
  weighing, dilution and reaction yield, content determinations (titration, photometry,
  Grubbs test, fat values, Karl Fischer) and pharmacokinetic numbers.

Details and pictures: [tools.md](tools.md#profiles).

## Limits

- The figures measure nothing. A spectrum or TLC plate shows the values passed
  in; TLC spot intensity is a drawing hint, not densitometry.
- Labels of close peaks that would overlap (1750 and 1690 cm⁻¹) are set side
  by side with thin leader lines to their bands; very crowded spectra stay
  hard to read.
- Titration curves cover acids titrated with a strong base.
- Energy profiles draw the levels they are given; the curve between two
  stationary points is a smooth connection, not a computed path.
- `calculate_ph` works with concentrations, not activities; at high
  concentrations it says so.
