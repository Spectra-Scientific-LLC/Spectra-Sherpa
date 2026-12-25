# Locust rearing phase

**How much does sharing technical repeats change classification?**

[Holman et al. (2026) Journal of the Royal Society Interface](https://doi.org/10.1098/rsif.2026.0471) · [Method guide](../../chemometrics/classification.md)

## What the paper studied

928–1630 cm⁻¹; SG (7, 2); weighted-least-squares baseline; area normalization; PLS-DA 4 LV; ten 50:50 sample-level splits.

## What Sherpa runs

Crop to 928–1630 cm⁻¹, smooth with a seven-point quadratic filter, correct the baseline, normalize area and fit four-factor PLS-DA. The worksheet divides spectra equally across two sets.

### Holman 2026 · Locust rearing phase (Raman PLS-DA)

**Comparison differs** · [Locust phase hemolymph](https://doi.org/10.5281/zenodo.19653302) · 600 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Macro F1 (I vs C) | 91.6 (3.2) over 10 sample-level splits | 86.6 (2.2) over 10 sample-level splits · 88.7 this spectrum-level split |

The bundle keeps 3 of the 25 technical spectra per sample and the paper's baseline penalty and bootstrap LV procedure are not reported.


## What to inspect and why it matters

Use the sample-level macro F1 distribution for the paper comparison. The single spectrum-level split can share information between replicates. Inspect errors separately for isolated and crowded insects.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
