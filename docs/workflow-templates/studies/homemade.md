# Soil organic matter

**How stable is a low-cost NIR calibration?**

[Data in Brief (2025) 61:111840](https://doi.org/10.1016/j.dib.2025.111840) · [Method guide](../../chemometrics/pls.md)

## What the paper studied

190 soils, 900–1700 nm; 70/30 split (method not stated); PLS, 9 LV (raw).

## What Sherpa runs

Fit nine PLS factors without autoscaling. The worksheet uses random seed 42 for its 70/30 split. Compare raw and transformed results only on matching specimen sets.

### Homemade NIR soil 2025 · Soil organic matter (PLS)

**Comparison differs** · [Soil organic matter and total carbon · homemade NIR](https://data.mendeley.com/datasets/yt78nwnhbd/1) · 190 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| RMSEP (raw) | 0.712 | 0.917 this run · 0.75–1.03 over 30 splits |
| R² prediction | 0.78 | 0.80 this run · 0.57–0.78 |
| RMSEC | 0.618 | 0.575 (median) |

The authors do not specify the sample allocation. Their prediction statistics sit near the favorable end of the split distribution.

## What to inspect and why it matters

Check the spread of prediction errors over allocations. A low RMSEP on one favorable partition says little about transfer to soils from a new location.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
