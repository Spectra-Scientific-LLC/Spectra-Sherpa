# Soil nitrogen

**Can the same fit look convincing and fail under validation?**

[Munawar et al. (2020) Data in Brief](https://doi.org/10.1016/j.dib.2020.105469) · [Method guide](../../chemometrics/pls.md)

## What the paper studied

The paper reports calibration statistics on 40 soils in the 1000–2500 nm region using seven PLS factors. It gives no cross-validation score.

## What Sherpa runs

Compare the seven-factor fit on 40 soils with the separate ten-fold contiguous validation at the same count. Both branches use raw spectra.

### Munawar 2020 · Soil nitrogen (PLSR calibration)

**Partially reproduced** · [Agricultural soil fertility · NIR](https://data.mendeley.com/datasets/h8mht3jsbz/1) · 40 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Calibration RMSEC | 0.04 | 0.0427 |
| Calibration R² | 0.87 | 0.9092 |
| Cross-validated Q² (7 components) | not reported | −0.2778 |


## What to inspect and why it matters

Read RMSEC beside calibration R², then Q² from out-of-fold predictions. Negative Q² indicates more squared error than the mean reference used in its denominator. Check reference ranges by fold for an ordering effect before interpreting this as a model defect.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
