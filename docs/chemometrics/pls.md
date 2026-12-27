# PLS Calibration

!!! abstract "Summary"
    PLS regression: the default method for predicting a number (moisture, concentration) from spectra. Covers choosing latent variables, reading validation metrics, and avoiding overfitting.

Partial Least Squares regression models the relationship between spectra and quantitative targets. It is the default calibration method for spectroscopy because it tolerates strongly collinear spectral channels and small sample counts better than ordinary regression.

## Use PLS For

- concentration calibration
- property prediction
- multi-target regression
- comparing full-spectrum and selected-region models

## When PLS Is the Wrong Tool

- The relationship is strongly nonlinear and no preprocessing linearizes it: consider SVR or another nonlinear method, with extra validation care.
- You need class membership, not a number: use [classification](classification.md).
- Your reference values are imprecise relative to the variation you want to predict — no algorithm repairs a noisy target. PLS extracts the spectral components correlated with *your measured* target, including its errors.

## Choosing Settings

Open **PLS Regression Calibration** in Analysis Starter and bind the spectra
and numeric response. For repeat scans, bind a specimen group and choose a
group-aware split such as Random before running. Kennard–Stone works on
individual observations and refuses grouped input.

### Choose latent variables

In the PLS Inspector, check **Choose latent variables**. A new calibration
starter and a PLS node added separately can start in different modes.

| Mode | What to set | What happens when you run |
| --- | --- | --- |
| **Automatic · one-standard-error** | Set **Maximum LV in component curve** and **Component curve CV folds** for a single response. | Training folds determine the count. Sherpa refits on all training samples and saves that count. |
| **Manual** | Enter **Latent Variables** for a fixed method or a joint multi-response fit. | Sherpa fits that count. **Component choice basis** records your rationale. Changing the rationale alone leaves the count unchanged. |

Open **PLS Component Selection**. For example, suppose a concentration model
gives these development results in mg/L.

| Latent variables | 1 | 2 | 3 | 4 | 5 |
| --- | --- | --- | --- | --- | --- |
| Mean fold RMSE | 1.20 | 0.84 | 0.66 | 0.62 | 0.64 |

If the standard error at the minimum is 0.06 mg/L, the cutoff is
0.62 + 0.06 = 0.68 mg/L. **Three** is the smallest count at or below the
cutoff. The rule uses the mean of the individual fold errors. Pooling all
out-of-fold predictions into a single RMSECV can give a different number.

If automatic selection stops, check the number of independent groups against
the requested folds and inspect upstream preprocessing. For example, use
**Autoscale** inside PLS when you need fold-specific scaling. A scaler fitted
once on all development rows has already seen every validation fold.

### Decide which responses to fit together

PLS1 fits one response. PLS2 uses a shared set of latent variables for several
responses. Both use SIMPLS. If moisture levels off at three variables but
protein still improves at five, compare the errors against each property's
tolerance. Choose a shared count manually or fit separate models. Keep errors
in their own units.

Start with **Autoscale** off for spectra measured in the same units. Compare
scaling on the same folds when weak bands may carry information. Inspect
whether noisy low-intensity regions gain excessive weight.
With autoscaling on, a wavelength with no resolvable variation in a training
fold gets zero weight in that fold. Its position stays on the spectral axis.
Variation in validation samples cannot change that decision.

## When to compare with principal component regression

PCR compresses the spectra by their own variance, then regresses the target
on the retained PC scores. PLS uses the response when finding directions.
A weak concentration band can predict well even if a strong scattering trend
explains most spectral variance. A 95% cumulative variance cutoff can miss that band.

For method development, use the same specimens and folds for both methods.
For each candidate PC count, fit centering, scaling, PCA and regression inside
each training fold. Project the omitted spectra using that fold’s transformation.
Compare prediction errors and bias across folds. Prefer a stable small count
when extra PCs improve only one fold. Keep the test set outside this choice.

For a paper replay, keep the specified count even if another count looks better.
In the [fruit water study](../workflow-templates/studies/kusumiyati.md), five PCs
reproduce the provider’s settings. Compare the pooled prediction error with a
commodity-only baseline before inferring sensitivity to moisture within a fruit type.

## Outputs to Inspect

- predicted vs measured values
- RMSEP, SEP, bias, R2, and CV metrics
- CV predictions when available
- VIP scores
- regression coefficients by spectral variable
- X and Y scores/loadings

![Predicted versus measured values](../assets/pls-predicted-vs-measured.png)

*Illustrative synthetic data. Cross-validation predictions for the calibration
samples in one color, predictions for a held-out test set in another, against
the ideal line. Cross-validation predictions come from models that did not see
each predicted sample; a calibration fit (predicting the samples the model was
trained on) is a different, more optimistic population and is not shown. The
two clouds need not match: test scatter can differ because of overfitting, but
also because the test samples cover a different range, batch, instrument
condition or reference-value precision. Compare errors for the population each
one describes, and keep that population with the metric.*

### Read departures from the ideal line

| Pattern in validation predictions | Check next |
| --- | --- |
| Predictions run high across the range | Check the signed bias, reference method and any instrument change. A small SEP can coexist with a large offset. |
| Low values run high and high values run low | Check the slope and representation of both ends in training. Inspect fold errors before adding latent variables. |
| One batch forms a separate band | Compare batch spectra and reference measurements. Assess a whole-batch holdout if future batches are the intended use. |

**VIP scores** highlight influential variables. VIP above 1 is a common
screening rule. A region may correct scatter or track an interferent. If you
use VIP to remove wavelengths, repeat selection inside each training fold and
compare with the full-spectrum model on the same validation specimens.

**Regression coefficients** should be interpreted alongside preprocessing, correlated bands, and known interferents. Their signs are not direct band assignments. Unstable, high-frequency coefficients can indicate sensitivity to noise; compare them across defensible validation fits.

## Validation Caution

Calibration metrics are only meaningful when the target values are aligned to the correct spectra and validation respects sample structure. Replicates, time series, and batches can inflate random cross-validation if they leak across folds. See [Designing Validation](validation-design.md) before quoting any number, and [Validation and Model Application](validation-application.md) for how saved results are reported.

## Further reading

- S. de Jong, *SIMPLS: an alternative approach to partial least squares regression*, Chemometrics and Intelligent Laboratory Systems 18 (1993) 251–263 — the algorithm Sherpa's PLS implements.
- P. Geladi and B. R. Kowalski, *Partial least-squares regression: a tutorial*, Analytica Chimica Acta 185 (1986) 1–17.
- S. Wold, M. Sjöström, and L. Eriksson, *PLS-regression: a basic tool of chemometrics*, Chemometrics and Intelligent Laboratory Systems 58 (2001) 109–130.
- H. Martens and T. Næs, *Multivariate Calibration*, Wiley, 1989.
- I.-G. Chong and C.-H. Jun, *Performance of some variable selection methods when multicollinearity is present*, Chemometrics and Intelligent Laboratory Systems 78 (2005) 103–112 — source of the VIP &gt; 1 rule of thumb.
