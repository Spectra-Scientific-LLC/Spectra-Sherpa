# River water nitrogen

**Can the published nitrogen score be repeated from the authors' split?**

[Wu et al. (2026) UV-Vis surface-water dataset, Zenodo](https://doi.org/10.5281/zenodo.24392503) · [Method guide](../../chemometrics/pls.md)

## What was published

Two in-situ UV-Vis sensors in a river, each spectrum matched to the nearest reading of a public monitoring station. The authors report R² for total nitrogen on a random 70/30 split.

## What Sherpa runs

Use 200–349 nm and both sensors. Fit autoscaled PLS with ten factors on 2,084 spectra and score the other 894. The split is stored in the dataset because it depends on the authors' random seed.

### Wu 2026 · River total nitrogen (UV-Vis PLS)

**Partially reproduced** · [River water nitrogen](https://doi.org/10.5281/zenodo.24392503) · 2978 bundled rows before selection

| Measure | Published | Sherpa |
| --- | --- | --- |
| Total nitrogen R², random split | 0.86 | 0.8585 |

## Assumptions we made

- Spectra with any missing absorbance or no nitrogen value were left out, which gives 2,978 rows.
- Ten factors come from the authors' five-fold cross-validation. The starter does not repeat that search.
- The authors' cross-sensor transfer and permanganate results are not in this starter.

## What to inspect and why it matters

Of the 894 test spectra, 560 share a station time with a training spectrum. The published score therefore describes interpolation within the sampled period. Holding out whole periods with the same model gave R² 0.70 in a separate check.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
