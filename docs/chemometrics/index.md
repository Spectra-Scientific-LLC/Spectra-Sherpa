# Methods

!!! abstract "Summary"
    A practical map of the chemometrics in SpectraSherpa: what each method
    family answers, which page explains it, and how to validate it. Need an
    answer now? Use the [Quick reference](quick-reference.md). New to
    chemometrics? Do [Your first calibration](../onboarding/first-calibration.md) first.

## Three ways to read this section

| You need… | Read | Depth |
| --- | --- | --- |
| The starter, nodes, settings and metrics for a task, in one row | [Quick reference](quick-reference.md) | One table |
| How to choose, run and interpret a method | The method pages below | A few minutes each |
| The exact ports, parameters and defaults | The [Node library](../nodes/index.md) | Reference |

## Which method answers my question?

| Question | Method | Page |
| --- | --- | --- |
| What structure, groups, drift or outliers are in my spectra? | PCA | [PCA and exploratory analysis](pca.md) |
| Which peaks or regions matter, and do they match a reference? | Peak finding, library comparison | [Peak finding and library comparison](peaks-library.md) |
| Can I separate overlapping mixture components? | MCR-ALS, SIMPLISMA, EFA | [MCR-ALS and curve resolution](mcr-als.md) |
| Can spectra predict a concentration or property? | PLS; PCR, SVR and per-group calibration in the [regression nodes](../nodes/regression.md) | [PLS calibration](pls.md) |
| Can spectra assign a known class? | KNN, PLS-DA, SIMCA | [Classification](classification.md) |
| Is a sample consistent with a reference material? | SIMCA | [SIMCA QC](simca.md) |
| Is my data genuinely multiway, such as excitation–emission or image cubes? | PARAFAC (expert node, no starter) | [Exploratory nodes](../nodes/exploratory.md) |

## Validate before you believe

Every quantitative claim stands or falls on its validation design. Read these in
order before you quote an RMSEP or an accuracy:

1. [Designing validation](validation-design.md): grouped splits, fold-local
   preprocessing, nested selection and the metric definitions this release uses.
2. [Validation and model application](validation-application.md): reading
   validation results, prediction intervals and applying a model to new data.
3. [Compare results and review a model](comparison-and-promotion.md): comparing
   runs fairly and deciding when a model is ready.

For replicate spectra of one specimen, choose **Whole groups** as the fold
design on **Regression Evaluator**; see [Selection and validation nodes](../nodes/selection-validation.md).

## Start with PCA

For most new datasets, PCA is the first serious model. It reveals clustering,
outliers, drift, preprocessing effects, and whether labels or targets plausibly
align with spectral variation.

## Learn from published studies

[Published studies re-run](../workflow-templates/publications.md) shows each
study's reported numbers beside what SpectraSherpa produces on the bundled
data, and why some studies cannot be reproduced. It is a practical way to see
how protocol details, such as splits, outlier removal and folds, move a metric.
