# Pharmaceutical peak positions

**How many reference peaks can be located?**

[Flanagan & Glavin (2025) Scientific Data](https://doi.org/10.1038/s41597-025-04848-6) · [Method guide](../../chemometrics/peaks-library.md)

## What the paper studied

Tables 2 and 3 list Raman peak positions for ingredients and solvents. The recovery fractions below measure how well a peak finder locates those positions.

## What Sherpa runs

Scale each spectrum separately to zero through one. Screen for prominence of at least 0.01 with peaks at least ten points apart. The matching window is in Raman shift, whereas the spacing setting counts points.

### Flanagan & Glavin 2025 · Pharmaceutical Raman peak table

**Partially reproduced** · [Pharmaceutical ingredients Raman reference library](https://doi.org/10.6084/m9.figshare.27931131.v1) · 31 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Peaks matched (±3 cm⁻¹) | 394 listed | 370 / 394 |
| Distinct peaks matched | 192 listed | 186 / 192 |


## What to inspect and why it matters

Inspect unmatched shoulders on the original trace. Count listed occurrences separately from unique positions. A peak repeated across compounds contributes more than once to the first count. The historical match used manual inspection.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
