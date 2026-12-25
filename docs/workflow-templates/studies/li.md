# Organic compounds by Raman

**Can a nearest-neighbor search replace a learned representation?**

[Li, Schmidt & Alstrøm (2022) Analyst 147:2238–2246](https://doi.org/10.1039/d2an00403h) · [Method guide](../../chemometrics/classification.md)

## What the paper studied

Contrastive representation learning on raw spectra; one reference spectrum per class.

## What Sherpa runs

Find the nearest training spectrum for each query in a random 20% test subset. The published network instead learns a representation for matching against one reference per class.

### Li 2022 · Organic compound Raman matching (kNN)

**Comparison differs** · [Organic compounds · raw Raman](https://doi.org/10.11583/DTU.20222331.v1) · 216 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Matching accuracy | reported in paper (contrastive network) | 55 % (1-NN, random split) |

Sherpa has no contrastive neural network, the paper's method.


## What to inspect and why it matters

Inspect pairs of confused compounds and compare their nearest spectra. A classification rate on the raw measurements cannot estimate the advantage of a learned representation on a different split.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
