# Fruit water content

**Does an accurate pooled model predict water within one fruit type?**

[Kusumiyati et al. (2021) Data in Brief 39:107458](https://doi.org/10.1016/j.dib.2021.107458) · [Method guide](../../chemometrics/pls.md)

## What the paper studied

Raw absorbance, 381–1065 nm. The provider project RAW_PRED_WC uses mean-centered PCR with five PCs, 200 calibration fruits and 100 prediction fruits.

## What Sherpa runs

Use the provider’s 200 calibration and 100 prediction fruits. Regress water on the first five PCs of centered raw spectra. PCR chooses directions of spectral variance without using water content.

### Kusumiyati 2021 · Cucurbitaceae water content (PCR)

**Partially reproduced** · [Cucurbitaceae fruits · Vis–NIR](https://data.mendeley.com/datasets/k55b8mvs84/1) · 300 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Water R² (prediction) | 0.82 | 0.824974 |
| Water RMSEP (%) | 0.89 | 0.894086 |

The [provider project](https://data.mendeley.com/datasets/k55b8mvs84/1) identifies RAW_PRED_WC. Its correlation rounds to 0.91 against 0.90 in Table 1. The R² convention remains unresolved.

## What to inspect and why it matters

Compare errors by commodity. A predictor using just each commodity’s calibration mean achieved R² 0.870 and RMSEP 0.771 percentage points. Only chayote had positive within-commodity R² (0.12). Sample SD divided by RMSEP or corrected SEP gives 2.40 after rounding, so rounding cannot identify the RPD formula.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
