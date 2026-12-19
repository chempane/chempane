# Endpoints and reaction rates

Pass one object as `analysis` to `calculate_lab`. The examples use synthetic data.

## First derivative

The steepest interval spans 3 to 3.2 mL. Its midpoint estimates the endpoint at 3.1 mL. Use window_ml to isolate a transition.

```json
{"method":"titration_derivative","volumes_ml":[0,3,3.2,5],"signals":[0,6,8,9]}
```

## Second derivative

Estimate the inflection between two neighboring second differences of opposite sign.
The example gives 24.05 mL. Supply at least five increasing volumes with paired signals.
For several jumps, select a single transition with `window_ml`. Unequal steps use
midpoint differences. Inspect the spacing and noise before interpreting the estimate.

```json
{"method":"titration_second_derivative","volumes_ml":[23.8,23.9,24,24.1,24.2,24.3],"signals":[200,210,240,330,360,370]}
```

## Line intersection

Fit two linear regions away from the break. The lines meet at 3 mL. Supply initial_ml only for raw signals that need dilution correction.

```json
{"method":"titration_intersection","volumes_ml":[0,1,2,3,4,5,6],"signals":[7,6,5,4,5,6,7],"first_ml":[0,2],"second_ml":[4,6]}
```

## Gran extrapolation

Select the linear region before equivalence. Here the strong acid branch extrapolates to about 10 mL. Other branches are strong_base and weak_acid.

```json
{"method":"gran_titration","branch":"strong_acid","volumes_ml":[1,4,7],"ph":[1.367977,1.60206,1.954243],"window_ml":[1,7],"initial_ml":20}
```

## Integrated rate laws

Choose order 0, 1 or 2 from the reaction model. Here a first-order reactant halves every 10 seconds.

```json
{"method":"kinetics","order":1,"time_s":[0,10,20],"concentration_mol_l":[1,0.5,0.25]}
```

## Arrhenius fit

Use rate constants in identical units for one mechanism. The third temperature lets you check how closely the three points follow a straight line in a plot of ln(k) against 1/T.

```json
{"method":"arrhenius","temperature_k":[300,330,350],"rate_constants":[0.01,0.04,0.09]}
```
