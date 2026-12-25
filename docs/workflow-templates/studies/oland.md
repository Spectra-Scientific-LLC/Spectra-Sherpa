# Grassland reflectance

**How much variation lies in the first ten components?**

[Löfgren et al. (2026) Applied Vegetation Science](https://doi.org/10.1111/avsc.70060) · [Method guide](../../chemometrics/pca.md)

## What the paper studied

Sections 2.3 and 2.4.1 describe PCA on standardized reflectance spectra. The opening paragraph of Section 3 gives the variance shares. The paper also investigates species distributions.

## What Sherpa runs

Standardize the 317 bands across 104 plots and fit ten PCs. Compare individual shares before looking at cumulative variance. PC1 and PC2 together explain about 89% of the variation, but the paper reports ten separate numbers.

### Öland Grassland PCA

**Partially reproduced** · [Öland grassland reflectance · HySpex](https://doi.org/10.5061/dryad.cfxpnvx9w) · 104 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Variance shares within tolerance | 10 | 10 / 10 |

[Follow this example in the Workbench](../../onboarding/index.md#4-read-the-comparison). The saved example below uses all plots. Differences are in percentage points.

| PC | Paper (%) | Sherpa (%) | Allowed difference |
| --- | ---: | ---: | ---: |
| 1 | 65.5 | 65.484887 | ±0.05 |
| 2 | 23.5 | 23.500011 | ±0.05 |
| 3 | 8.12 | 8.118899 | ±0.005 |
| 4 | 1.40 | 1.403091 | ±0.005 |
| 5 | 0.53 | 0.525661 | ±0.005 |
| 6 | 0.49 | 0.490425 | ±0.005 |
| 7 | 0.19 | 0.190617 | ±0.005 |
| 8 | 0.10 | 0.098573 | ±0.005 |
| 9 | 0.04 | 0.038794 | ±0.005 |
| 10 | 0.03 | 0.030952 | ±0.005 |

## What to inspect and why it matters

In Report, open Published PCA variance shares. Compare the unrounded difference in percentage points with half the last printed digit. A sign reversal in a loading changes neither the variance share nor the fitted subspace. Species distribution would require a different analysis.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
