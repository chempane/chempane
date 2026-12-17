# Classical quantitative analysis

Pass one example as the `analysis` argument of `calculate_lab`. Each example
represents one determination. For a series, evaluate the portions separately.
All masses are in mg, volumes in mL, concentrations in mol/L unless marked
eq/L, and molar masses in g/mol. Use actual standardized concentrations.
A molar ratio is the number of moles in the numerator per mole in the
denominator at the chosen endpoint. Determine this ratio from a balanced
reaction.

## Direct titration

The calculator subtracts the blank before multiplying the net volume by
titrant concentration and the analyte-to-titrant mole ratio. For chloride
with silver nitrate, the ratio is one. A 50 mL sample consuming 10 mL of
0.1 mol/L silver nitrate contains 709 mg/L chloride.

```json
{"method":"direct_titration","titrant_mol_l":0.1,"titrant_ml":10,"analyte_per_titrant":1,"sample_ml":50,"analyte_g_mol":35.45}
```

The same calculation covers acid–base, redox, complexometric and precipitation
titrations. For example, the ratio is 0.5 for complete neutralization of
sulfuric acid by sodium hydroxide, 5 for iron(II) with permanganate reduced
to manganese(II), and 1 for calcium with EDTA. The next example gives
55.845% iron after blank subtraction and scaling a tenth of the stock.

```json
{"method":"direct_titration","titrant_mol_l":0.02,"titrant_ml":10.1,"blank_ml":0.1,"analyte_per_titrant":5,"analyte_g_mol":55.845,"aliquot_factor":10,"sample_mg":1000}
```

For direct titration, back titration and gravimetry:

- The optional `aliquot_factor` defaults to 1. For a 10 mL aliquot of 100 mL
  stock, enter 10. Diluting an aliquot and analyzing **all** of it adds no
  further factor.
- `sample_mg` and `sample_ml` describe the original sample represented **after**
  applying the aliquot factor. Use the mass for a mass fraction and the volume
  for a concentration. Omit both to obtain an amount.
- Supply `analyte_g_mol` for amounts by mass. This field is required for
  gravimetry and whenever `sample_mg` is supplied.

## Back titration

Use net volumes and actual concentrations. Convert the second titrant into
unconsumed reagent in mmol with `reagent_per_back`. Subtract this from the
original reagent in mmol before multiplying by `analyte_per_reagent`. Here,
5 mmol added minus 2 mmol excess gives 1.5 mmol of analyte, or 75% by mass.

```json
{"method":"back_titration","reagent_mol_l":0.1,"reagent_ml":50,"back_mol_l":0.2,"back_ml":10,"reagent_per_back":1,"analyte_per_reagent":0.5,"analyte_g_mol":100,"sample_mg":200}
```

## Titrant standardization

Divide purity-corrected standard mass by molar mass. Multiply by moles of
titrant per mole of standard, then divide by the blank-corrected volume.
The titer is actual divided by nominal concentration. This example gives
0.1 mol/L and a titer of 1.25. Apply that factor only to nominal concentrations.

```json
{"method":"standardization","standard_mg":210,"purity_percent":95,"standard_g_mol":99.75,"titrant_per_standard":2,"titrant_ml":40.5,"blank_ml":0.5,"nominal_mol_l":0.08}
```

## Gravimetry and electrodeposition

Subtract the empty vessel and any net blank residue from the final mass.
Convert the weighed product to analyte using its composition. The first
example yields 20% by mass. In electrogravimetry, weigh the electrode before
and after deposition. For a pure copper deposit, use the same molar mass for
both fields and a mole ratio of 1. The second example gives 635.46 mg/L.

```json
{"method":"gravimetry","tare_mg":10000,"final_mg":10203,"blank_mg":3,"product_g_mol":200,"analyte_per_product":2,"analyte_g_mol":40,"sample_mg":400}
```

```json
{"method":"gravimetry","tare_mg":23000,"final_mg":23063.546,"product_g_mol":63.546,"analyte_per_product":1,"analyte_g_mol":63.546,"sample_ml":100}
```

## Loss on drying and ash

Both gross readings include the same vessel. The denominator is the initial
net sample mass. Drying loss uses the difference between gross readings
(12.5% here). Any volatiles lost contribute. Ash uses the final net residue
(5% here). Use a dry starting sample for a dry-basis result.

```json
{"method":"drying_loss","tare_mg":20000,"initial_mg":22000,"final_mg":21750}
```

```json
{"method":"ash","tare_mg":20000,"initial_mg":22000,"final_mg":20100}
```

## Kjeldahl nitrogen

For direct acid titration of trapped ammonia, the net acid consumption in
meq equals nitrogen in mmol. Enter acid equivalents per liter. A blank is
required. An optional aliquot factor scales back to the full digest.
The example gives 1.4007% N. Supply a matrix-specific `protein_factor` only
when appropriate. A factor of 6.25 gives an estimated 8.754375% crude
protein here and includes any nonprotein nitrogen measured.

```json
{"method":"kjeldahl","sample_mg":1000,"acid_eq_l":0.1,"titrant_ml":10.5,"blank_ml":0.5,"protein_factor":6.25}
```

## Two-endpoint alkalinity

Enter net cumulative acid readings to the first and total endpoints.
If the first endpoint was already passed initially, use zero for that
volume. For P and T in meq/L, the classical estimates in mmol/L are
min(P, T − P) for carbonate, max(T − 2P, 0) for bicarbonate and
max(2P − T, 0) for hydroxide. This assumes only these bases contribute.
It is an endpoint approximation, unsuitable for detailed speciation.
Here P = 3 and T = 10 meq/L, giving 500 mg/L as calcium carbonate using
the conventional 50 mg/meq reporting factor.

```json
{"method":"alkalinity","sample_ml":100,"acid_eq_l":0.1,"first_ml":3,"total_ml":10}
```

## EDTA water hardness

Enter the net 1:1 EDTA consumption for total hardness and optionally a
calcium-selective endpoint on an equal sample volume. The difference
estimates magnesium if no other ions interfere. Report the sum as the
equivalent mass of calcium carbonate using 100.09 mg/mmol. The example
gives 200.18 mg/L as calcium carbonate.

```json
{"method":"water_hardness","sample_ml":100,"edta_mol_l":0.01,"total_ml":20,"calcium_ml":12}
```

## References

- [Analytical Chemistry 2.1, titration calculations](https://chem.libretexts.org/Bookshelves/Analytical_Chemistry/Analytical_Chemistry_2.1_by_David_Harvey/Analytical_Chemistry_Volume_I_%28Harvey%29/09%3A_Titrimetric_Methods/9.02%3A_AcidBase_Titrations)
  and [gravimetric methods](https://chem.libretexts.org/Bookshelves/Analytical_Chemistry/Analytical_Chemistry_2.1_by_David_Harvey/Analytical_Chemistry_2.1_%28Harvey%29/08%3A_Gravimetric_Methods)
- [FAO, drying and ash](https://www.fao.org/4/x6554e/x6554e06.htm),
  [Kjeldahl calculations](https://www.fao.org/4/i2441e/i2441e00.pdf#page=103)
  and [protein conversion factors](https://www.fao.org/4/i3089e/i3089e.pdf#page=32)
- [USGS, alkalinity from endpoint readings](https://pubs.usgs.gov/twri/twri9a6/twri9a66/twri9a_Section6.6_4-98.pdf#page=21)
  and [EPA, hardness as calcium carbonate](https://www.epa.gov/sites/default/files/2015-03/documents/ism02.2_national_functional_guidelines.pdf#page=54)
