# Fresh and thawed chicken

**Is freshness distinguished across acquisition modes?**

[Parastar et al. (2020) Food Control 112:107149](https://doi.org/10.1016/j.foodcont.2020.107149) · [Method guide](../../chemometrics/classification.md)

## What the paper studied

DUPLEX 70/30 split by fillet; SNV + mean-centring; best model random subspace discriminant ensemble (RSDE).

## What Sherpa runs

Normalize by SNV and fit six-factor PLS-DA on the bundled modes. Compare fresh samples predicted as thawed with thawed samples predicted as fresh.

### Parastar 2020 · Chicken fillet fresh vs thawed (PLS-DA)

**Comparison differs** · [Chicken meat authenticity · handheld NIR](https://data.mendeley.com/datasets/cp2hdhkys3/6) · 258 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Fresh vs thawed test accuracy | 85.2 % (RSDE, OM) | 76.6 % (PLS-DA, all modes) |

Sherpa has no random subspace discriminant ensemble, the paper's classifier; the bundled view also lacks the recording-mode label.


## What to inspect and why it matters

Inspect whether one direction dominates the errors. The published freshness result uses a different classifier and a particular recording mode. Isolating either effect requires that mode label.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
