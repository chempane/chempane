# Instrumental analysis

Use each JSON object below as the `analysis` argument of `calculate_lab`. Values are numbers in the units given by the field names. The calculations start from readings or integrated peaks. They assume that the instrument response and measurement conditions are suitable for the chosen model.

## Quantitative NMR

Determine a mass fraction using a weighed internal standard. The sample mass excludes the added standard. The standard purity is a percentage from 0 (excluded) to 100. Count the contributing nuclei in the **selected** signal of each compound.

```json
{"method":"qnmr","sample_mg":100,"standard_mg":10,"standard_purity_pct":99,"analyte_integral":3,"standard_integral":2,"analyte_nuclei":1,"standard_nuclei":3,"analyte_molar_mass_g_mol":200,"standard_molar_mass_g_mol":100}
```

Divide each integral by its nucleus count. The normalized integral ratio is 4.5, the analyte-to-standard molar mass ratio is 2 and the pure standard weighs 9.9 mg. Multiplication gives 89.1 mg of analyte, or **89.1%** of the sample. Use one isotope and one integral scale under quantitative acquisition conditions. Overlap, incomplete relaxation or different response factors can bias the ratio. See the [qNMR purity study](https://pmc.ncbi.nlm.nih.gov/articles/PMC11085218/).

## Beer–Lambert concentration

Give the measured absorbance and optional blank absorbance. Alternatively give both as percent transmittance with `transmittance_pct` and `blank_transmittance_pct`. Omit the blank for a baseline-corrected reading. Use molar absorptivity in L/(mol cm) and path length in cm.

```json
{"method":"beer_lambert","transmittance_pct":8,"blank_transmittance_pct":80,"epsilon_l_mol_cm":5000,"path_cm":1,"dilution_factor":5,"molar_mass_g_mol":50}
```

The corrected absorbance is log₁₀(80/8) = 1. Dividing by ε times the path gives 0.0002 mol/L. A fivefold dilution implies **0.001 mol/L** in the original sample, equivalent to **50 mg/L**. Both the dilution factor (default 1) and molar mass are optional. If the calibration comes from measured standards, use `generate_calibration_curve`.

## Two-wavelength UV–Vis mixture

Enter the absorptivities of each component (A and B) at each wavelength (1 and 2) in L/(mol cm). Each wavelength has an independent optional absorbance blank. All absorbances refer to the same diluted solution.

```json
{"method":"uv_mixture","absorbance_1":0.51,"absorbance_2":0.35,"blank_1":0.01,"blank_2":0.05,"path_cm":1,"epsilon_a1":3000,"epsilon_a2":1000,"epsilon_b1":1000,"epsilon_b2":1000,"dilution_factor":10}
```

Solve the two linear equations with corrected absorbances 0.5 and 0.3. The original concentrations are **0.001 mol/L A** and **0.002 mol/L B**. This assumes independent, additive absorbance from exactly two solutes. Nearly proportional response vectors give unstable solutions. The numerical conditioning check is a warning aid, not a validation of wavelength selection. See [UV–Vis spectroscopy and mixture analysis](https://chem.libretexts.org/Courses/Northeastern_University/CHEM_1000%253A_General_Chemistry/10%253A_Spectroscopic_Methods/10.3%253A_UV_Vis_and_IR_Spectroscopy).

## Polarimetry

Subtract the optional blank angle, then divide the signed rotation by the path in **dm** and concentration in **g/mL**. Convert concentrations reported in g/100 mL before entering them. Use a signed pure-enantiomer specific rotation in ° mL/(g dm) under matched conditions.

```json
{"method":"polarimetry","rotation_deg":-3,"path_dm":2,"concentration_g_ml":0.05,"pure_specific_rotation":-60}
```

The specific rotation is −30 ° mL/(g dm), giving **50% signed enantiomeric excess** relative to the reference, or 75% reference and 25% opposite enantiomer. The sign of rotation alone cannot identify absolute configuration. Omit the reference to obtain only specific rotation. Omit concentration to infer it for a pure reference enantiomer. See [polarimetry and enantiomeric excess](https://chem.libretexts.org/Courses/Purdue/Chem_26505%3A_Organic_Chemistry_I_%28Lipton%29/Chapter_5._Spectroscopy/5.5_Polarimetry).

## Nernst potential

Use a positive dimensionless reaction quotient formed from activities, with the same reaction direction as the standard potential. Both electrode potentials must use the same reference scale if calculating a cell potential. Temperature defaults to 298.15 K.

```json
{"method":"nernst","standard_v":0.2,"electrons":2,"reaction_quotient":10,"temperature_k":298.15}
```

The potential E° − RT ln(Q)/(nF) is **0.17042 V**. See the [Nernst equation](https://chem.libretexts.org/Courses/University_of_Wisconsin_Oshkosh/Chem_370%3A_Physical_Chemistry_1_-_Thermodynamics_%28Gutow%29/03%3A_Ions_and_Electrochemistry/3.06%3A_Cell_potentials_under_non-standard_conditions_%28Nernst_equation%29).

## Ion-selective electrode

Use a standard and sample at matched temperature and ionic strength, assuming equal activity coefficients. Supply the measured signed slope in mV per decade. For an ideal response use signed integer `ion_charge` instead, with optional `temperature_k` (default 298.15). Anions have negative ideal slopes.

```json
{"method":"ion_selective","standard_mv":100,"sample_mv":42,"standard_mol_l":0.01,"slope_mv_decade":-58}
```

The log₁₀ concentration ratio is (42 − 100)/(−58) = 1. The measured concentration is **0.1 mol/L**. An optional dilution factor converts this to the original concentration. A single standard cannot establish linearity or exclude interferences. See [potentiometric calibration](https://chem.libretexts.org/Courses/Northeastern_University/CHEM_1000%3A_General_Chemistry/11%3A_Electrochemical_Methods/11.2%3A_Potentiometric_Methods).

## Coulometry

Supply integrated charge in C or constant current in mA and duration in s. Use magnitudes and specify electrons transferred per analyte unit. The optional blank charge is subtracted before applying the current efficiency (default 100%). Avoid correcting the same loss twice.

```json
{"method":"coulometry","current_ma":100,"time_s":1939.7066424,"blank_c":1,"electrons":2,"efficiency_pct":80,"molar_mass_g_mol":100,"volume_ml":10}
```

The analyte amount is (Q − Qblank)η/(zF) = **0.0008 mol**. Optional molar mass and original aliquot volume give **80 mg** and **0.08 mol/L** respectively. This assumes quantitative conversion of the analyte in that aliquot. See [coulometry](https://chem.libretexts.org/Bookshelves/Analytical_Chemistry/Instrumental_Analysis_%28LibreTexts%29/24%3A_Coulometry/24.01%3A_Current-Voltage_Relationships_During_an_Electrolysis).

## Conductivity

Enter a calibrated cell constant in cm⁻¹ and either resistance in Ω or `conductance_ms` in mS. The optional blank is a conductivity in mS/cm. Temperature must match the cell calibration and blank.

```json
{"method":"conductivity","cell_constant_cm_inv":0.5,"resistance_ohm":500,"blank_ms_cm":0.1,"concentration_mol_l":0.01}
```

The cell conductance is 2 mS, giving **0.9 mS/cm** after correction. The optional electrolyte concentration yields **90 S cm²/mol**. Conductivity alone does not distinguish ions in a mixture. See [IUPAC cell constant](https://goldbook.iupac.org/terms/view/C00918) and [molar conductivity conversions](https://chem.libretexts.org/Bookshelves/General_Chemistry/Chem1_%28Lower%29/08%3A_Solutions/8.10%3A_Ions_and_Electrolytes/8.10.9B%3A_8.10.9B%3A_The_nature_of_ions_in_aqueous_solution).

## Instrument-specific calibration

For each method, pair at least three distinct concentration levels in mg/L with
signals on a common scale. Fit signal = slope × concentration + intercept by
ordinary least squares. The intercept accounts for a constant background.
The sample must fall within the calibrated range after inversion. A vial below the estimated quantitation limit (10 times the
residual standard deviation divided by the slope) gets no reported content,
even after dilution correction. An exact fit cannot estimate this limit. Inspect
linearity separately with `generate_calibration_curve` before using the result.

### Fluorimetry

Use fluorescence intensities at fixed excitation and emission wavelengths.
Work in the dilute linear range to avoid quenching and inner-filter effects.
The vial gives 1.5 mg/L and the undiluted sample **3 mg/L**.

```json
{"method":"fluorimetry","standards_mg_l":[0,1,2],"signals":[5,15,25],"sample_signal":20,"dilution_factor":2}
```

### Atomic absorption (AAS)

Match matrix and atomization conditions. The absorbance of 0.21 gives **2 mg/L**.

```json
{"method":"aas","standards_mg_l":[0,2,4],"signals":[0.01,0.21,0.41],"sample_signal":0.21}
```

### Flame photometry

Use emission intensities measured under identical flame conditions.
The sample gives **4 mg/L**.

```json
{"method":"flame_photometry","standards_mg_l":[0,3,6],"signals":[10,25,40],"sample_signal":30}
```

### Quantitative IR

Use baseline-corrected absorbance or integrated absorbance over the same
isolated band at fixed path length. The sample gives **5 mg/L**.

```json
{"method":"quantitative_ir","standards_mg_l":[0,4,8],"signals":[0,0.2,0.4],"sample_signal":0.25}
```

## Multi-component UV/Vis

Supply one row per wavelength, one column per component and blank-corrected
absorbances in the same row order. Use at least as many wavelengths as
components. The least-squares fit assumes additive absorbance. Here the original
concentrations in column order are **0.001, 0.002 and 0.003 mol/L**.
Check residuals and component spectra for interference.

```json
{"method":"uv_multicomponent","epsilon_l_mol_cm":[[100,0,0],[0,100,0],[0,0,100],[50,50,50]],"absorbances":[0.1,0.2,0.3,0.3],"path_cm":1}
```

## Derivative spectroscopy

Use three consecutive, increasing wavelengths. The local quadratic gives
the first and second derivatives at the middle wavelength. Here they are
**0.2 nm⁻¹** and **0.2 nm⁻²** at 251 nm. Differentiation amplifies noise.
Use a separately calibrated derivative signal for quantification.

```json
{"method":"derivative_spectroscopy","wavelengths_nm":[250,251,252],"absorbances":[0.1,0.2,0.5]}
```
