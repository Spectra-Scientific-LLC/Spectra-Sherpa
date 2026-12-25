# Walnut moisture

**Does the water band predict moisture on other kernels?**

[Peng et al. (2021) Journal of Spectroscopy 2021:9986940](https://doi.org/10.1155/2021/9986940) · [Method guide](../../chemometrics/pls.md)

## What the paper studied

136 kernels, random 3:1 split (102/34); 1349–1490 nm; SNV + first derivative; PLS.

## What Sherpa runs

Clip to 1349–1490 nm, apply SNV and take the first Savitzky–Golay derivative with 11 points and a quadratic polynomial. Fit three PLS factors on 102 kernels and score the other 34 using seed 42.

### Peng 2021 · Walnut kernel moisture (1349–1490 nm, SNV + derivative)

**Partially reproduced** · [Walnut moisture](https://doi.org/10.5061/dryad.xksn02vfp) · 136 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Moisture R² (prediction) | 0.9865 | 0.9900 (seed 42) |
| RMSEP | 0.17 % | 0.1666 % (seed 42) |


## What to inspect and why it matters

Inspect the prediction residuals near the wettest kernels. Across seeds 0–29 median RMSEP was 0.1325 percentage points and median R² was 0.9909. These allocations overlap. Repeating until the paper matches would select the test set.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
