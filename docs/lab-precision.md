# Variance comparison and purity

Pass one object as `analysis` to `calculate_lab`. Both examples use synthetic data.

## Comparing variances

Use two independent samples in the same unit from approximately normal populations.
Each sample takes 2 to 100 readings. Set `alpha` to 0.05 (default) or 0.01.
The larger sample variance is divided by the smaller. The two-sided F-test uses
the smaller of the two tail probabilities twice. The example gives F ≈ 7.619
and p ≈ 0.04377. Non-rejection does not establish equivalent precision.
See the [NIST description of the F-test](https://www.itl.nist.gov/div898/handbook/eda/section3/eda359.htm).

```json
{"method":"f_test","values":[10.1,10.3,9.9,10.2,10.0,10.4],"other":[10,10.6,9.5,10.8,9.7,10.4],"alpha":0.05}
```

## Purity by mass balance

Enter non-overlapping mass percentages of the same sample. Include up to 50
entries in `organic_impurities_pct`. The example gives
98.7% as received. Use `organic_fraction` only if the organic impurities are
specified relative to the remaining organic mass. Raw peak areas alone do not
establish mass fractions. Omitted contributions count as zero.

```json
{"method":"mass_balance_purity","water_pct":0.5,"solvents_pct":0.3,"residue_pct":0.1,"organic_impurities_pct":[0.2,0.15,0.05],"organic_basis":"as_is"}
```
