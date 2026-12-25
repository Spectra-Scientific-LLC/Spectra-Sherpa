# Tobacco leaf pH

**How sensitive is a high-factor model to the test split?**

[Chen et al. (2025) Data in Brief 64:112418](https://doi.org/10.1016/j.dib.2025.112418) · [Method guide](../../chemometrics/pls.md)

## What the paper studied

4000–10 000 cm⁻¹; SG first derivative (17, 2); 70/30 split stratified by response range; PLS with 15 LV.

## What Sherpa runs

Use a 17-point quadratic first derivative, then stratify the 70/30 split by pH quantiles. Fit 15 PLS factors. This preserves broad coverage but does not identify the authors’ specimens.

### Chen 2025 · Tobacco leaf pH (first derivative + PLS)

**Partially reproduced** · [Tobacco leaf chemistry · NIR](https://data.mendeley.com/datasets/9z7dgdtggk/1) · 347 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| pH validation RMSE | 0.0386 | 0.0442 this run · 0.034–0.045 over 10 splits |
| pH validation R² | 0.871 | 0.864 this run · 0.84–0.92 |


## What to inspect and why it matters

Look at prediction errors at both pH extremes. Compare the fixed run with the spread across splits before attributing the gap to the derivative. A split range is not a confidence interval.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
