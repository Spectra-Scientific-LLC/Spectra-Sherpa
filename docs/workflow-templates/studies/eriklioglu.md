# Beet or cane sugar

**Do five UV wavelengths separate beet sugar from cane sugar?**

[Eriklioglu et al. (2023) Journal of Food Science 88:3274–3286](https://doi.org/10.1111/1750-3841.16674) · [Method guide](../../chemometrics/classification.md)

## What was published

Sucrose from nine countries, dissolved at 25 % and measured from 200 to 1380 nm. The authors classify the plant source and, separately, quantify mixtures.

## What Sherpa runs

Split the data, then keep 230, 250, 255, 270 and 320 nm. Sherpa lists them as columns 31, 51, 56, 71 and 121, counted from 200 nm. Fit linear discriminant analysis on the authors' 85 training spectra and classify their 39 test spectra.

### Eriklioglu 2023 · Beet or cane sugar (UV-Vis LDA)

**Partially reproduced** · [Beet or cane sugar](https://doi.org/10.5281/zenodo.8279071) · 124 bundled rows before selection

| Measure | Published | Sherpa |
| --- | --- | --- |
| Beet or cane test accuracy | 100 % | 100 % |

## Assumptions we made

- Class priors follow the training frequencies, because the priors are not stated in the data file.
- The number before the first underscore in a sample name was read as the sugar's identity.
- The published mixture error could not be checked. The file does not say which mixtures were held out.

## What to inspect and why it matters

The 124 spectra come from 12 sugars, and the test set from four. No sugar is in both sets. Read 100 % as four sugars identified correctly, not 39.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
