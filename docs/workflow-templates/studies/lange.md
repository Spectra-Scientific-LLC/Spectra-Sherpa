# Glucose across Raman instruments

**Does agreement survive a change of instrument or fold assignment?**

[Lange et al. (2025), Spectrochimica Acta Part A, Table 2](https://doi.org/10.1016/j.saa.2025.125861) · [Method guide](../../chemometrics/pls.md)

## What the paper studied

Table 2 compares instrument-specific PLS calibrations using five-fold cross-validation, multiplicative scatter correction (MSC) and instrument-specific Savitzky–Golay filters. The authors fit glucose, acetate and magnesium sulfate together (PLS2). Only the Anton 532 starter replays a joint fit. The other seven starters fit glucose alone (PLS1), selecting the minimum cross-validation error over up to 12 factors. Kaiser agrees numerically at the printed precision. Its model and folds differ from the paper’s.

## What Sherpa runs

Read each device separately. A Savitzky–Golay (SG) setting such as (11, 2) means an 11-point window with a quadratic polynomial. For Anton 532, fit MSC within each publisher fold, take a 25-point first derivative of order one and fit eight scaled PLS2 factors. Pool out-of-fold predictions before computing R² for each analyte.

### Anton 532 · Publisher-fold PLS

**Partially reproduced** · [Bioprocess analytes · Anton Paar 532 nm](https://huggingface.co/datasets/chlange/RamanSpectraBioprocessAnalystesAnton532/tree/84761d16f33c086e7127f5162f5dcc9b72b3ad87) · 270 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Glucose R² | 0.87 | 0.86786 |
| Magnesium sulfate R² | 0.87 | 0.87099 |
| Sodium acetate R² | 0.43 | 0.42484 |

#### Why arithmetic precision matters here

During 0.7.9 qualification we replayed the same 270 spectra with the same
five publisher folds, SG settings and eight PLS factors. A change in how
NumPy combines scalar values with arrays changed the MSC fit. The difference
was large enough to change the interpretation of the glucose result.

| Pooled out-of-fold R² | NumPy 1.26.4 reference | NumPy 2.5.5 before correction | NumPy 2.5.5 corrected |
| --- | ---: | ---: | ---: |
| Glucose | 0.86786 | 0.83431 | 0.86786 |
| Magnesium sulfate | 0.87099 | 0.88545 | 0.87099 |
| Sodium acetate | 0.42484 | 0.44223 | 0.42484 |

MSC penalizes each corrected intensity below zero. Rounding near zero can
change the penalty and send the optimizer toward a different solution.
Sherpa now preserves the original 32-bit spectral arithmetic and adds the
penalty in double precision. The regression checks cover the MSC calculation
and the retained R² for all three responses.

Glucose moved from 0.03569 below the paper to 0.00214 below it, back
inside Sherpa’s ±0.03 comparison criterion. Sodium acetate still rounds to
0.42 versus the published 0.43. Numerical agreement on these folds does
not establish performance on independent cultivations.

### Lange 2025 · Glucose on Anton Paar 785 nm (MSC + SG + PLS)

**Comparison differs** · [Bioprocess analytes · Anton Paar 785 nm](https://huggingface.co/datasets/chlange/RamanSpectraBioprocessAnalystesAnton785/tree/ad5a3c7de8d4009e74d4d4623e53906daec8839c) · 270 bundled rows before selection

Fold-local MSC, SG first derivative (11, 2), scaled PLS and five contiguous folds. The SG setting was selected from six on these data. The original folds are absent. Load Data also excludes the provider’s validation rows, reducing the population.

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Glucose R² (5-fold CV, PLS) | 0.64 | 0.707 |

### Lange 2025 · Glucose on Kaiser RXN1 (MSC + SG + PLS)

**Agrees with the reported result** · [Bioprocess analytes · Kaiser RXN1](https://huggingface.co/datasets/chlange/RamanSpectraBioprocessAnalystesKaiser/tree/416eb7cad1592298c4500e70ef7d7e57b6829135) · 134 bundled rows before selection

Fold-local MSC, SG smoothing (11, 2), scaled PLS and five contiguous folds. The SG setting was selected from six on these data. The original folds are absent.

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Glucose R² (5-fold CV, PLS) | 0.91 | 0.908 |

### Lange 2025 · Glucose on Metrohm i-Raman Plus (MSC + SG + PLS)

**Comparison differs** · [Bioprocess analytes · Metrohm i-Raman Plus](https://huggingface.co/datasets/chlange/RamanSpectraBioprocessAnalystesMetrohm/tree/0dbc22c3a06ab1f743a4fecdec4877a9b36cd6f3) · 399 bundled rows before selection

Fold-local MSC, SG smoothing (11, 2), scaled PLS and five contiguous folds. The SG setting was selected from six on these data. The original folds are absent. Load Data also excludes the provider’s validation rows, reducing the population.

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Glucose R² (5-fold CV, PLS) | 0.85 | 0.963 |

### Lange 2025 · Glucose on Mettler Toledo ReactRaman (MSC + SG + PLS)

**Comparison differs** · [Bioprocess analytes · Mettler Toledo ReactRaman](https://huggingface.co/datasets/chlange/RamanSpectraBioprocessAnalystesMettlerToledo/tree/2d474a03dc5a0bd9c753e39ae25abb6a347dc7fc) · 275 bundled rows before selection

Fold-local MSC, SG smoothing (31, 2), scaled PLS and five contiguous folds. The SG setting was selected from six on these data. The original folds are absent. Load Data also excludes the provider’s validation rows, reducing the population.

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Glucose R² (5-fold CV, PLS) | 0.67 | 0.546 |

### Lange 2025 · Glucose on tec5 MultiSpec (MSC + SG + PLS)

**Partially reproduced** · [Bioprocess analytes · tec5 MultiSpec](https://huggingface.co/datasets/chlange/RamanSpectraBioprocessAnalystesTec5/tree/440f59ed1bd93d57a6c712430030cd846159ddb1) · 315 bundled rows before selection

Fold-local MSC, SG first derivative (31, 2), scaled PLS and five contiguous folds. The SG setting was selected from six on these data. The original folds are absent.

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Glucose R² (5-fold CV, PLS) | 0.85 | 0.826 |

### Lange 2025 · Glucose on Timegate PicoRaman (MSC + SG + PLS)

**Partially reproduced** · [Bioprocess analytes · Timegate PicoRaman](https://huggingface.co/datasets/chlange/RamanSpectraBioprocessAnalystesTimegate/tree/4b1abd46446960db516e14219ba0c3cba0d92ad3) · 133 bundled rows before selection

Fold-local MSC, SG smoothing (21, 2), scaled PLS and five contiguous folds. The SG setting was selected from six on these data. The original folds are absent.

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Glucose R² (5-fold CV, PLS) | 0.88 | 0.860 |

### Lange 2025 · Glucose on Tornado HyperFlux (MSC + SG + PLS)

**Comparison differs** · [Bioprocess analytes · Tornado HyperFlux](https://huggingface.co/datasets/chlange/RamanSpectraBioprocessAnalystesTornado/tree/ced56e901a28244035e68be0ecccd0fbe703b336) · 285 bundled rows before selection

Fold-local MSC, SG first derivative (21, 2), scaled PLS and five contiguous folds. The SG setting was selected from six on these data. The original folds are absent. Load Data also excludes the provider’s validation rows, reducing the population.

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Glucose R² (5-fold CV, PLS) | 0.87 | 0.828 |


## What to inspect and why it matters

For Anton 532, round once to the paper’s precision. Sodium acetate gives 0.42 against 0.43. The 54 acquisition wells identify folds, not independent cultivations. For Kaiser, agreement at two decimals cannot establish that the same samples were withheld. Do not rank devices across different populations.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
