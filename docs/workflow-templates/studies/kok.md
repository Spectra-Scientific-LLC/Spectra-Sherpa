# PHBV fermentation

**How closely can a published fructose model be repeated on the authors' own test batch?**

[Kok et al. (2026) Analytica Chimica Acta, dataset on Zenodo](https://doi.org/10.5281/zenodo.23724434) · [Method guide](../../chemometrics/pls.md)

## What was published

The authors compared 120 preprocessing and PLS pipelines for reading fructose, propionic acid and ammonium chloride from ATR-FTIR spectra of fed-batch fermentations. They publish the settings and errors of every pipeline.

## What Sherpa runs

Keep 700–3000 cm⁻¹, take the Savitzky–Golay second derivative (11 points, quadratic), apply SNV, then fit autoscaled PLS with three factors on batch DB. Predict batch DD. The 19 spectra of batch DC, the authors' validation batch, stay out of both sets.

### Kok 2026 · PHBV fermentation fructose (ATR-FTIR PLS)

**Partially reproduced** · [PHBV fermentation](https://doi.org/10.5281/zenodo.23724434) · 163 bundled rows before selection

| Measure | Published | Sherpa |
| --- | --- | --- |
| Fructose RMSE, test batch DD | 1.2360 g/L | 1.2363 g/L |
| Fructose R², test batch DD | 0.9751 | 0.9751 |

## Assumptions we made

- The authors call the region "full" without giving its limits. 700–3000 cm⁻¹ was inferred from the training error of one model. The validation and test errors then agreed.
- The region is cut before the derivative is taken.
- In a separate replay with SciPy and Sherpa's PLS routine, six full-region pipelines, each with and without a log transform, agreed with all 108 published errors within 0.1 %. Baseline, EMSC and OSC pipelines were not tried.

## What to inspect and why it matters

The test is one fermentation. Compare the residuals over time in batch DD: spectra taken close together are not independent.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
