# Cocoa bean moisture

**Can the published calibration be obtained on all 72 samples?**

[Agussabti et al. (2020) Data in Brief](https://doi.org/10.1016/j.dib.2020.105251) · [Method guide](../../chemometrics/pls.md)

## What the paper studied

72 samples, 1000–2500 nm; PLSR, 7 LV chosen by minimum cross-validated RMSE.

## What Sherpa runs

Hold the published choice of seven latent variables fixed. Inspect the ten contiguous folds and compare the calibration error with the cross-validated error.

### Agussabti 2020 · Cocoa bean moisture (PLSR)

**Comparison differs** · [Cocoa bean moisture and fat · NIR](https://data.mendeley.com/datasets/7734j4fd98/1) · 72 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Moisture RMSE | 0.42 | RMSECV 0.71 · RMSEC 0.53 |
| R² | 0.88 | Q² 0.69 |

The authors removed Hotelling-T² outliers without listing them, so the published sample set cannot be re-created.


## What to inspect and why it matters

Look for influential scores and residuals on the same specimens. Deleting the most influential points after reading their prediction errors would create a new population. The paper’s omitted specimens are unknown.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
