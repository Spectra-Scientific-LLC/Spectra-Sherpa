# Stream dissolved organic carbon

**Can in-stream absorbance replace a laboratory carbon measurement?**

[Gaviria Salazar et al. (2023) Limnology and Oceanography: Methods 21:478–494](https://doi.org/10.1002/lom3.10559) · [Method guide](../../chemometrics/pls.md)

## What was published

UV-visible probes and other sensors ran in two streams. The authors calibrate a PLS model against 139 laboratory measurements of dissolved organic carbon and study how to tell when the model no longer applies.

## What Sherpa runs

Fit autoscaled PLS with eight factors on the authors' 85 predictors: absorbance at 250–450 nm, two spectral slope values, specific conductance and water level. Score it by random ten-fold cross-validation.

### Gaviria Salazar 2023 · Stream dissolved organic carbon (UV-Vis PLS)

**Partially reproduced** · [Stream dissolved organic carbon](https://zenodo.org/records/8015198) · 139 bundled rows before selection

| Measure | Published | Sherpa |
| --- | --- | --- |
| DOC RMSE, cross-validated | 0.50 mg/L | 0.49 mg/L |
| DOC RMSE, fitted | 0.34 mg/L | 0.38 mg/L |

## Assumptions we made

- The predictor called HOBOSPCFix in the model table was read as the HOBOSPC column. With it, our fitted predictions equal the authors' printed equation. The same holds for their two single-site models.
- Their equation gives a fitted RMSE of 0.38 mg/L on the deposited samples, not 0.34. The paper does not say how 0.34 was computed.
- The published folds are not deposited. With 100 random ten-fold assignments our mean error was 0.48 mg/L.
- The later-year test, with a published error of 2.43 mg/L, uses data that are not deposited.

## What to inspect and why it matters

Storm samples were taken in quick succession, so random folds place near-identical water in both training and test sets. The authors' later-year error is much larger. Treat the cross-validated error as a best case.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
