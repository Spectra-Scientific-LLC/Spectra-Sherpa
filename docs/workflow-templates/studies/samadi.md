# Fibre in animal feed

**Is neutral detergent fibre predictable on the retained feeds?**

[Samadi, Wajizah & Munawar (2020) Data in Brief](https://doi.org/10.1016/j.dib.2020.105211) · [Method guide](../../chemometrics/pls.md)

## What the paper studied

1000–2500 nm; PCR on raw and corrected spectra; cross-validation.

## What Sherpa runs

Start with the five-component PCR worksheet and its 80/20 split. The separate comparison below summarizes calibration on 25 feeds. Keep the worksheet’s test error separate.

### Samadi 2020 · Feed neutral detergent fibre (PCR)

**Comparison differs** · [Animal feed quality · NIR](https://data.mendeley.com/datasets/r6fjtx943d/1) · 25 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| NDF R² (raw PCR) | 0.757 | ≤ 0.45 (calibration) |
| NDF RMSE | 3.665 | ≥ 4.35 |

Hotelling-T² outlier removal is described but the removed samples are not listed.


## What to inspect and why it matters

With only five test feeds, inspect each residual alongside the reference range. Even the calibration comparison differs. Matching the published mean and range cannot establish which outliers the authors excluded.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
