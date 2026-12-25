# Lead chromate in turmeric

**Are similar error values measuring the same thing?**

[Erasmus et al. (2021) Food Control 121:107714](https://doi.org/10.1016/j.foodcont.2020.107714) · [Method guide](../../chemometrics/pls.md)

## What the paper studied

The authors used linear baseline correction, normalization and two-factor PLS on turmeric samples containing 0–10% lead chromate by weight. The study covers 1750–200 cm⁻¹.

## What Sherpa runs

For the 70 sample means the replay assumes a lower convex hull baseline followed by SNV. Hold two PLS factors fixed and leave one sample out at a time.

### Erasmus 2021 · Lead chromate in turmeric (FT-Raman PLSR)

**Partially reproduced** · [Turmeric lead chromate](https://doi.org/10.5281/zenodo.6014148) · 70 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Error (% w/w) | RMSE 0.993 | RMSECV 1.008 |
| Explained variation | R² 0.913 | Q² 0.911 |

The paper describes a linear baseline and normalization without naming the anchors or the method. It does not specify the validation split or R² formula, so the scores may measure different things.


## What to inspect and why it matters

Overlay the baseline on spectra at low and high concentration. If it crosses an analyte band, its subtraction changes the modeled signal. The 0.015 difference in error cannot be assigned to baseline choice alone. The paper’s scoring design is unspecified.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
