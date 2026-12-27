# Kelp composition

**Can mid- and near-infrared spectra grade kelp for phlorotannins?**

[Nepper-Davidsen et al. (2024) Algal Research 77:103352](https://doi.org/10.1016/j.algal.2023.103352) · [Method guide](../../chemometrics/pls.md)

## What was published

The authors measured 186 samples of the kelp Ecklonia radiata on two spectrometers and by wet chemistry. They publish PLS models for ten composition values on each spectrometer, tested on 24 separate samples.

## What Sherpa runs

Keep the published wavenumber ranges, apply SNV, take the second derivative within each range, join the ranges and fit PLS with the published number of factors. Fit on 161 calibration samples and predict 24 validation samples.

### Nepper-Davidsen 2024 · Kelp phlorotannins (mid-infrared PLS)

**Partially reproduced** · [Kelp composition, mid-infrared](https://doi.org/10.5281/zenodo.25598635) · 185 bundled rows before selection

| Measure | Published | Sherpa |
| --- | --- | --- |
| Phlorotannins RMSEP, validation | 0.834 % dry weight | 0.820 % dry weight |
| Phlorotannins R² (correlation), validation | 0.860 | 0.858 |

### Nepper-Davidsen 2024 · Kelp phlorotannins (near-infrared PLS)

**Partially reproduced** · [Kelp composition, near-infrared](https://doi.org/10.5281/zenodo.25598635) · 185 bundled rows before selection

| Measure | Published | Sherpa |
| --- | --- | --- |
| Phlorotannins RMSEP, validation | 0.587 % dry weight | 0.592 % dry weight |
| Phlorotannins R² (correlation), validation | 0.920 | 0.921 |

## Assumptions we made

- The authors do not state the order of steps. Cutting the ranges, then SNV, then the derivative gave the closest agreement.
- One of the 186 samples has no phlorotannin value and is left out, as in the paper.
- The published R² is the squared correlation. The evaluation in the worksheet shows 1 − SSE/SST, which is lower: 0.828 for mid-infrared and 0.911 for near-infrared.
- In a separate replay of all 20 models, most errors were close to the published ones. The largest relative gap was the M:G ratio in mid-infrared, 0.098 against 0.080. Glucose, alginate and fucose needed a unit factor that the deposit does not mention.

## What to inspect and why it matters

Compare calibration and validation ranges. The wavenumber ranges were selected by the authors on the calibration samples, and the starter does not repeat that search.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
