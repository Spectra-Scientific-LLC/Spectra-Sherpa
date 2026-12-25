# Nitrate in water

**Can a calibration made on single solutes predict mixtures?**

[Nocera et al. (2026) Measurement 265:120429](https://doi.org/10.1016/j.measurement.2026.120429) · [Method guide](../../chemometrics/peaks-library.md)

## What the paper studied

arPLS baseline; SNV; SG (5, 3); 1000–1080 cm⁻¹ fingerprint; linear model on the peak trained on single-analyte solutions, tested on mixtures.

## What Sherpa runs

After arPLS, SNV and five-point cubic smoothing, integrate the 1000–1080 cm⁻¹ band above a line. The starter fits a straight line on a random 70/30 split.

### Nocera 2026 · Nitrate in water (Raman band calibration)

**Comparison differs** · [Water quality ions](https://data.mendeley.com/datasets/cxf3zxsc3k/3) · 70 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Nitrate MAPE (mixtures, averaged spectra) | 7.5 % | not comparable |
| Band-area line on a random split | — | RMSE 378 mg/L, R² 0.995 |

The bundled view does not record which solutions are single-analyte and which are mixtures, so the paper's train-on-singles, test-on-mixtures design cannot be formed.


## What to inspect and why it matters

A high random-split R² can coexist with interference from other ions. Inspect residuals against concentration. Without solution identities, neither training on singles nor computing the paper’s mixture-only percentage error is possible.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
