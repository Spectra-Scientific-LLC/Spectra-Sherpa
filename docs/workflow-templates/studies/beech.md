# Beech leaf disease

**Does averaging leaves change the PCA?**

[Frontiers in Forests and Global Change (2026) 9:1782331](https://doi.org/10.3389/ffgc.2026.1782331) · [Method guide](../../chemometrics/pca.md)

## What the paper studied

SNV, SG second derivative (11, 2), spectra averaged per tree and symptom type, centred and scaled PCA.

## What Sherpa runs

Fit four components to the supplied second derivatives. The analysis unit is a spectrum. Each tree contributes in proportion to how many spectra it supplied.

### Beech leaf disease 2026 · NIR second-derivative PCA

**Comparison differs** · [Beech leaf second derivative](https://doi.org/10.5061/dryad.m37pvmdgv) · 449 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| PC1 variance | 47.8 % | 42.2 % (bundle) · 47.82 % (tree averages) |
| PC2 variance | 9.0 % | 8.0 % (bundle) · 9.03 % (tree averages) |

The bundled view keeps individual spectra without tree and symptom identifiers, so the paper's tree-level averages cannot be formed from it.


## What to inspect and why it matters

Compare the first two variance shares. The tree-average figures come from a separate calculation. Averaging suppresses within-tree variation and changes the weights. Applying a second derivative again would change the input further.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
