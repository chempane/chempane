# Distribution and physical measurements

Pass one object as `analysis` to `calculate_lab`. The examples use synthetic data.

## Distribution ratio

Use equilibrium concentrations at the same pH. Here D = 0.1 and log₁₀ D = −1.

```json
{"method":"partition","organic_mg_l":2,"aqueous_mg_l":20}
```

## Liquid extraction

Each portion is fresh solvent. With constant D and unchanged aqueous volume, two washes recover 15 of 20 mg.

```json
{"method":"extraction","distribution_ratio":4,"aqueous_ml":100,"initial_mg":20,"portions_ml":[25,25]}
```

## Solubility product

For a 1:2 salt in pure water, Ksp ≈ 4s³ = 4 × 10⁻⁹. Supply ksp instead of solubility_mol_l to solve for s. Assumes complete dissociation and ideal behaviour.

```json
{"method":"solubility_product","cations":1,"anions":2,"solubility_mol_l":0.001}
```

## Gas volumetry

Subtract the vapour pressure from the absolute pressure. The ideal gas law gives about 0.1 mol.

```json
{"method":"gas_volumetry","total_kpa":102,"vapor_kpa":2,"gas_ml":2494.34,"temperature_k":300,"mass_g":3.2}
```

## Calorimetry

The solution and vessel gain 2.1 kJ. With no other heat transfer, the reaction releases 21 kJ per mole.

```json
{"method":"calorimetry","solution_g":100,"specific_heat_j_g_k":4,"calorimeter_j_k":20,"initial_c":20,"final_c":25,"reaction_mol":0.1}
```

## Freezing point depression

Use the solvent mass and the van ’t Hoff factor for the dilute solution. The inferred molar mass is 100 g/mol.

```json
{"method":"cryoscopy","solvent_c":0,"solution_c":-0.372,"constant_k_kg_mol":1.86,"solvent_g":100,"solute_g":1,"vant_hoff":2}
```

## Boiling point elevation

Measure at the same pressure. A nonvolatile solute raises the boiling point by 0.052 K in this dilute example.

```json
{"method":"ebullioscopy","solvent_c":100,"solution_c":100.052,"constant_k_kg_mol":0.52,"solvent_g":100,"solute_g":1,"vant_hoff":1}
```

## Osmotic pressure

Use absolute temperature. For an ideal dilute solution these values give 0.01 mol/L.

```json
{"method":"osmometry","osmotic_kpa":49.886775708,"temperature_k":300,"vant_hoff":2,"mass_concentration_g_l":1}
```

## Density

Use net mass. Here 9 g in 10 mL gives 0.9 g/mL.

```json
{"method":"density","mass_g":9,"volume_ml":10}
```

## Pycnometry

Weigh the same vessel empty and filled to the same mark at the same temperature. The result is 0.9 g/mL.

```json
{"method":"pycnometry","empty_g":15,"with_reference_g":25,"with_sample_g":24,"reference_g_ml":1}
```

## Capillary viscosity

Use the same capillary at constant temperature with negligible kinetic corrections. The dynamic viscosity is 2.7 mPa·s.

```json
{"method":"viscosity","sample_s":60,"reference_s":30,"sample_g_ml":0.9,"reference_g_ml":1,"reference_mpa_s":1.5}
```
