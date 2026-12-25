# Adenine by SERS

**Can laboratories recover adenine concentration with a single band?**

[Fornasaro et al. (2020) Analytical Chemistry 92:4053–4064](https://doi.org/10.1021/acs.analchem.9b05658) · [Method guide](../../chemometrics/peaks-library.md)

## What the paper studied

Integrated 715–750 cm⁻¹ band area above a linear baseline; inverse least-squares straight line per laboratory on its calibration set; test predictions averaged per laboratory and level; RMSEP normalized to the calibration range.

## What Sherpa runs

Separate colloidal and solid gold. Fit a line per laboratory using the baseline-corrected area from 715 to 750 cm⁻¹. Average predictions within each laboratory and level before normalizing RMSEP by calibration range.

### Fornasaro 2020 · Adenine SERS cAu@785 (per-lab band area)

**Partially reproduced** · [Adenine colloidal gold](https://doi.org/10.5281/zenodo.3572359) · 225 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Normalized RMSEP | 13 % | 13.3 % |
| Test points (lab × level) | 25 | 25 |

### Fornasaro 2020 · Adenine SERS sAu@785 (per-lab band area)

**Partially reproduced** · [Adenine solid gold](https://doi.org/10.5281/zenodo.3572359) · 810 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Normalized RMSEP | 28 % | 27.7 % |
| Test points (lab × level) | 25 | 25 |

The cell count agrees. No acceptance tolerance was established for the error difference.


## What to inspect and why it matters

Inspect the 25 laboratory–level cells per substrate. Pooling scans first would give extra weight to laboratories with more repeats. Separate observations for colloidal and solid silver at 532 nm gave normalized RMSEP of 24% and 29%, respectively, against 20.6% and 28.1% in the paper. Silver preparations use multiple acquisition files and are outside these two starters.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
