# Quantitative HPLC and GC

Pass one example object as the `analysis` argument of `calculate_lab`. Use a consistent detector scale and time unit. The tool accepts numeric measurements. It does not open vendor files, identify compounds, choose integration limits or certify system suitability.

## Integrate a detector trace

```json
{
  "method": "peak_integration",
  "times_min": [0, 1, 3, 4, 5],
  "signals": [1, 7, 7, 12, 11],
  "windows_min": [[0, 3], [3, 5]]
}
```

Give 3–500 strictly increasing times in minutes and the same number of detector readings. Each of up to 20 ordered, non-overlapping windows needs at least one measured point strictly inside it. Windows may touch. Choose both ends on the local baseline. The example uses very few points so the arithmetic can be checked by hand. A real peak needs enough readings to capture its shape.

At each window boundary, the signal is linearly interpolated between adjacent measurements if necessary. Subtract the straight line through the two boundary signals, then sum signed trapezoids using each actual time step. A triangle 3 min wide and 4 units high gives 6 signal·min. The second peak gives 3 signal·min. Multiply each by 60 for signal·s. The largest absolute deviation in the window locates the reported sampled extremum. Negative excursions remain in the sum. Check the baseline and detector polarity before using an area. Unresolved peaks need separate evaluation.

Numerical method: [composite trapezoidal rule with supplied sample positions](https://docs.scipy.org/doc/scipy/reference/generated/scipy.integrate.trapezoid.html).

## Normalize areas

```json
{
  "method": "area_percent",
  "areas": [30, 70],
  "response_factors": [1, 2]
}
```

Supply 1–20 nonnegative areas for components to include in the total. Exclude the solvent and internal standard. The optional relative response factors are sensitivities (area per unit concentration relative to a reference component). Divide each area by its sensitivity. A method specifying a **multiplicative** correction factor requires its reciprocal here.

The corrected values are 30 and 35. Dividing by 65 gives 46.1538% and 53.8462%. Omitting the factors gives raw area percentages of 30% and 70%. Either result concerns the included detector responses only. Undetected impurities and incomplete recovery can make it unsuitable as a mass purity estimate.

## One-point calibration

Use blank-corrected integrated areas and concentrations in **mg/L in the injected vials**. Both methods assume a proportional response through zero. A single level cannot establish linearity or a limit of quantitation. For a measured series of standards use `generate_calibration_curve`.

### External standard

```json
{
  "method": "external_standard",
  "standard_area": 400,
  "sample_area": 200,
  "standard_mg_l": 8,
  "dilution_factor": 5
}
```

For matched injections, multiply the sample-to-standard area ratio by the standard concentration. Here the sample vial contains 4 mg/L. Multiplying by the total dilution factor gives 20 mg/L in the original solution. Omit the factor for undiluted samples. For serial dilution multiply the individual final-to-aliquot volume ratios.

### Internal standard

```json
{
  "method": "internal_standard",
  "standard_area": 400,
  "standard_mg_l": 8,
  "standard_is_area": 100,
  "standard_is_mg_l": 4,
  "sample_area": 200,
  "sample_is_area": 50,
  "sample_is_mg_l": 6,
  "dilution_factor": 5
}
```

Fields containing `_is_` belong to the internal standard. In the calibrator the analyte-to-IS area ratio is 4 and its concentration ratio is 2. Thus the relative sensitivity is 4 / 2 = 2. The sample has the same area ratio but a different IS concentration. The analyte concentration is 4 × 6 / 2 = 12 mg/L in the vial and 60 mg/L in the original solution. Include dilution from IS addition in the total factor.

See [Harvey, Analytical Chemistry 2.1, §5.3](https://chem.libretexts.org/Bookshelves/Analytical_Chemistry/Analytical_Chemistry_2.1_by_David_Harvey/Analytical_Chemistry_2.1_%28Harvey%29/05%3A_Standardizing_Analytical_Methods/5.03%3A_Determining_the_Sensitivity).

## Column efficiency and separation

```json
{
  "method": "chromatography_metrics",
  "retention_min": [3, 5],
  "widths_min": [0.6, 1],
  "width_at": "base",
  "dead_time_min": 1,
  "column_mm": 200
}
```

Use 1–20 ordered retention times with matching **full** widths in minutes. A single peak yields a plate count. Two or more give resolution for every adjacent pair. For approximately Gaussian peaks the width convention determines both coefficients.

| `width_at` | Plate number N | Resolution Rs |
|---|---|---|
| `base` (tangent baseline width) | 16 × (tR / w)² | 2 × ΔtR / (w₁ + w₂) |
| `half_height` (FWHM) | 5.54 × (tR / w)² | 1.18 × ΔtR / (w₁ + w₂) |

Supply `column_mm` for plate height H = length / N. Supply the hold-up time `dead_time_min` for retention factors k = (tR − t₀) / t₀ and selectivity α = k₂ / k₁. Interpret k and α under constant separation conditions. Here both peaks have N = 400 and H = 0.5 mm. The retention factors are 2 and 4, giving α = 2 and Rs = 2.5.

The baseline equations follow the IUPAC Gold Book entries on [resolution](https://goldbook.iupac.org/terms/view/P04465) and [plate number](https://goldbook.iupac.org/terms/view/P04694). The half-height coefficients use the [PDG G20 harmonized conventions](https://www.edqm.eu/documents/52006/278493/G20%2B-%2BOfficial%2Bdocument%2B-%2BEuropean%2BPharmacopoeia%2BPharmacopoeial%2Bdiscussion%2Bgroup%2BSign-off%2Bdocument%2BCode%2BG20%2BChromatographic%2Bseparation%2Btechniques%2B%282.2.46%29.pdf/23b056d1-350f-9842-9569-2bfd90a4cd6f?download=true&t=1701939916960&version=2.0) including 5.54 instead of the IUPAC rounding of 5.545. See also [column chromatography theory](https://chem.libretexts.org/Bookshelves/Analytical_Chemistry/Analytical_Chemistry_2.1_by_David_Harvey/Analytical_Chemistry_2.1_%28Harvey%29/12%3A_Chromatographic_and_Electrophoretic_Methods/12.02%3A_General_Theory_of_Column_Chromatography).

## Tailing at 5% height

```json
{
  "method": "peak_tailing",
  "width_5_min": 0.6,
  "front_5_min": 0.2
}
```

Measure both distances at 5% of the baseline-corrected peak height. Divide the full width by twice the horizontal distance from the leading edge to the vertical through the apex. This gives T = 1.5 using the PDG G20 symmetry convention above. An asymmetry ratio measured at 10% height follows a different convention. Apply only the acceptance limits specified by the analytical method.

## Multipoint response factors for HPLC and GC

Use blank-corrected areas at three or more distinct positive concentrations.
These methods average individual factors with equal weights, assuming a
proportional response. Review factor RSD against your procedure before using
the concentration. A vial concentration outside the range of the standards is
rejected. Adjust the dilution or the standards. See [EPA 8000D, section 11.5](https://www.epa.gov/sites/production/files/2015-12/documents/8000d.pdf).
Use `generate_calibration_curve` for regression with a free intercept.

### HPLC with external standards

The factors 9, 10 and 11 give a mean of 10 and 10% sample RSD.
The vial gives 2 mg/L, or **6 mg/L** before dilution.

```json
{"method":"hplc","standards_mg_l":[1,2,3],"areas":[9,20,33],"sample_area":20,"dilution_factor":3}
```

### GC with an internal standard

Both methods also accept an internal standard (IS) at a constant
concentration in every vial. Supply all three IS fields together.
The relative factors are all 2 and the sample gives **3 mg/L**.

```json
{"method":"gc","standards_mg_l":[1,2,4],"areas":[20,80,40],"sample_area":60,"is_mg_l":5,"is_areas":[50,100,25],"sample_is_area":50}
```

## GC retention indices

Use consecutive n-alkanes measured under the same conditions. Give their
retention times in ascending order and the carbon count of the lower one.
See the [IUPAC definition](https://goldbook.iupac.org/terms/view/R05360).

For isothermal GC the adjusted times are 2, 4 and 8 minutes. Logarithmic
interpolation gives a Kováts index of **850**.

```json
{"method":"kovats_index","lower_carbon":8,"alkanes_min":[3,9],"retention_min":5,"dead_time_min":1}
```

For temperature-programmed GC interpolate total times linearly.
The linear retention index is **840**.

```json
{"method":"linear_retention_index","lower_carbon":8,"alkanes_min":[3,8],"retention_min":5}
```

## System suitability

Check repeatability of replicate reference peak areas, symmetry at 5% height
and resolution of a critical pair using full widths at half height.
Supply the limits and injection count required by your own procedure.
The example uses illustrative limits. RSD **1%**, symmetry **1** and
resolution **2.95** meet all three. This partial check cannot certify compliance
with [Ph. Eur. 2.2.46](https://www.edqm.eu/en/-/general-chapter-2.2.46.-chromatographic-separation-techniques-now-published-in-ph.-eur.-11th-edition)
or a specific monograph.

```json
{"method":"system_suitability","areas":[99,100,101],"max_rsd_pct":1,"width_5_min":0.4,"front_5_min":0.2,"symmetry_limits":[0.8,1.5],"retention_min":[3,4],"half_widths_min":[0.2,0.2],"min_resolution":2}
```
