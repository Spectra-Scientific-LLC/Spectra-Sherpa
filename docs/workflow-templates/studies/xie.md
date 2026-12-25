# Individual nanoplastics

**Can five polymer types be distinguished after resampling?**

[Xie et al. (2023) Environmental Science & Technology](https://doi.org/10.1021/acs.est.3c03210) · [Method guide](../../chemometrics/classification.md)

## What the paper studied

PEER and baseline correction, first derivative, random forest (100 trees).

## What Sherpa runs

Resample linearly at 2 cm⁻¹ intervals from 500 to 1798 cm⁻¹. Take an 11-point quadratic first derivative. Use three nearest neighbors on a stratified 80/20 split.

### Xie 2023 · Individual nanoplastics (first derivative + kNN)

**Comparison differs** · [Nanoplastics individual](https://doi.org/10.6084/m9.figshare.22682512.v2) · 1,000 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Identification accuracy | 98.8 % (random forest) | 90.0 % (kNN, k = 3) |

Sherpa has no random forest classifier, the paper's method.


## What to inspect and why it matters

Inspect the confusion matrix and the original traces for confused polymers. A derivative can amplify noise at weak bands. The classifier and feature processing both differ, so the accuracy gap cannot isolate the effect of either change.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
