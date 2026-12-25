# Drosophila chemistry and species

**Can a score plot establish metabolite prediction or species identity?**

[Aw et al. (2019) Ecology and Evolution 9:1336–1343](https://doi.org/10.1002/ece3.4847) · [Method guide](../../chemometrics/pca.md)

## What the paper studied

Triglyceride PLS (R² 0.73 / 0.70) and species identification (> 80 %) with SG first-derivative spectra.

## What Sherpa runs

Apply SNV to each spectrum and examine the PCA scores and loadings. These axes describe variation in the measurements alone.

### Aw 2019 · Drosophila NIR spectra (PCA)

**Comparison differs** · [Drosophila NIR spectra](https://doi.org/10.5061/dryad.324ch00) · 111 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Triglyceride R² (independent set) | 0.70 | not available |
| Species accuracy | > 80 % | not available |

The bundled view carries no triglyceride values or species labels.


## What to inspect and why it matters

Inspect the spectra at opposite ends of PC1. A cluster cannot be scored as a species without a reference identity. A triglyceride calibration also needs measured concentrations paired to the spectra.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
