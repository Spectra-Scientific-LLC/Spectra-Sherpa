# Yeast fermentation and ethanol

**Does the model transfer to a fresh fermentation batch?**

[Klaverdijk, Ottens & Klijn (2025) Analytical and Bioanalytical Chemistry 417:1873–1884](https://doi.org/10.1007/s00216-025-05768-5) · [Method guide](../../chemometrics/pls.md)

## What the paper studied

Fingerprint 450–1800 cm⁻¹; EMSC (quadratic, mean reference); mean-centred PLS, 2 LV; three calibration batches (38 samples), Venetian-blind 7-fold cross-validation. The paper also predicts batch B4 (13 samples).

## What Sherpa runs

Use the 450–1800 cm⁻¹ region and two factors. In each of seven interleaved folds estimate the mean reference and quadratic EMSC from training data. Only 38 of the 65 bundled rows enter the starter, all from B1–B3.

### Klaverdijk 2025 · Yeast ethanol (EMSC + PLS)

**Partially reproduced** · [Yeast bioreactor fermentation](https://doi.org/10.4121/4fbcf35e-1954-48a4-a2a3-693e19c753e7) · 65 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Ethanol RMSECV (venetian 7) | 4.34 mM | 4.15 mM |
| Ethanol RMSEC | 3.67 mM | 3.67 mM |
| Ethanol RMSEP · Exploratory B4 (previously exposed) | 4.36 mM | 4.36 mM (separate replay) |


## What to inspect and why it matters

Inspect residuals by batch and sampling time. Nearby time points can appear on opposite sides of a fold. B4 contains 13 previously examined observations. Its separate replay is exploratory and does not run with the starter.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
