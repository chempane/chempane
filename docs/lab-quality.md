# Precision and uncertainty

Pass one object as `analysis` to `calculate_lab`. The examples use synthetic data.

## Replicates

Use independent replicates in one unit. The sample SD is 1 and the bias against 8 is +2. The 95% mean interval assumes normal errors.

```json
{"method":"replicate_stats","values":[9,10,11],"reference":8}
```

## One-sample t-test

Compare a mean with a fixed reference. The two-sided test gives t ≈ 5.20 for two degrees of freedom.

```json
{"method":"one_sample_t","values":[9,10,11],"reference":7}
```

## Paired t-test

Keep pairs in matching order. The 95% interval for the mean difference includes zero.

```json
{"method":"paired_t","values":[1,3,5],"other":[0,1,2]}
```

## Welch t-test

Use independent samples with approximately normal errors. Equal variance is unnecessary. The estimated mean difference is −5.

```json
{"method":"welch_t","values":[1,2,3],"other":[5,7,9]}
```

## Grubbs test

Screen a normal sample for one possible outlier. Review the fifth observation before deciding how to handle it.

```json
{"method":"grubbs","values":[10,11,12,9,100]}
```

## Control limits

Supply a previously established target and standard deviation. Values outside 4 to 16 are flagged.

```json
{"method":"control_chart","values":[3.9,4,10,16,16.1],"target":10,"control_sd":2}
```

## Uncertainty budget

Supply independent standard uncertainties and matching sensitivity coefficients. First-order propagation gives 5 and the chosen coverage factor gives an expanded uncertainty of 10. The coverage probability depends on the model.

```json
{"method":"uncertainty_budget","estimate":50,"standard_uncertainties":[1,2],"sensitivities":[-3,2],"coverage_factor":2}
```
