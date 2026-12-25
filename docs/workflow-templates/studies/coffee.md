# Coffee drying

**How much information is lost without drying time?**

[Data in Brief (2025) 59:111436](https://doi.org/10.1016/j.dib.2025.111436) · [Method guide](../../chemometrics/pls.md)

## What the paper studied

Moisture = b0 + b1·time + b2·PC1 + b3·time² + b4·PC1·time, fitted on all samples.

## What Sherpa runs

Fit one-component PCR on a random 75% training subset. Inspect PC1 against measured moisture on the remaining quarter.

### Coffee drying 2025 · Wet-basis moisture (PCR)

**Comparison differs** · [Coffee drying moisture · FT-NIR](https://data.mendeley.com/datasets/7c6gx7rr6d/1) · 73 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Moisture R² | > 0.98 | 0.58 (PC1 only) |
| RMSE (% w.b.) | < 3.4 | 11.4 (PC1 only) |

Drying time is not in the bundled dataset, so the published covariate model (now expressible with Metadata Covariates) cannot be fitted.


## What to inspect and why it matters

The paper includes time, squared time and its interaction with PC1. That interaction allows the slope to change over time. Changing the number of PCs cannot test that mechanism.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
