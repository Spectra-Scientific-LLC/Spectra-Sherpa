# Find an analysis by application

[First time in Sherpa? Run a complete example](../onboarding/index.md).
For a specific question, find the closest measurement problem below.
Each entry tells you what to bring and what to inspect first.

## Explore spectra

| Question | Start with | Look for |
| --- | --- | --- |
| Which samples look unusual? | [PCA](../chemometrics/pca.md) on spectra with a shared axis | Select a distant point in the scores plot and inspect its spectrum. A distant point may represent a real sample type. |
| Is background hiding my Raman bands? | [Preprocessing](preprocessing.md) on the original spectra | Compare the same spectrum before and after correction. Check whether narrow peaks survived. |
| Which compound might explain this peak? | [Peak and library comparison](../chemometrics/peaks-library.md) with a compatible reference | Compare several bands and inspect unexplained peaks. |
| Can I separate overlapping signals? | [Curve resolution](../chemometrics/mcr-als.md) on a series of mixtures | Inspect component spectra, concentration trends and what remains unexplained. |

## Predict a property or class

### Concentration, moisture or composition

Use [PLS calibration](../chemometrics/pls.md) with a reference value for each
specimen. Select the measured property as the target and check its units.
Start with the predicted-versus-measured plot. A consistent offset suggests
bias. A widening spread at high concentrations points to a different problem.

[Follow a corn moisture example](../onboarding/first-calibration.md) ·
[Choose an evaluation split](../chemometrics/validation-design.md)

### Material identity

Use [classification](../chemometrics/classification.md) when the question is
*which known material is this?* Supply a class label for each specimen.
Read the confusion matrix by class to see which materials are confused.

### Incoming-material quality control

Use [SIMCA](../chemometrics/simca.md) when the question is *does this sample fit
our reference material?* Start with representative accepted lots. Check how
often known good samples are rejected and how often other materials are accepted.

## Validate and reuse a model

| Question | Check first | Guide |
| --- | --- | --- |
| Are repeated scans inflating accuracy? | Keep scans of a specimen together when splitting the data. | [Grouped validation](../chemometrics/validation-design.md) |
| Did a derivative improve my calibration? | Compare the same response, units, specimens and evaluation role. | [Compare workflows](optimize-saved-result.md) |
| Can I predict on another instrument? | Check spectral coverage and inspect paired measurements of the same specimens. | [Corn instrument transfer](projects-datasets-runs.md#corn-instrument-transfer) |
| Can I apply this model to a new batch? | Check that the inputs match the training measurements and review applicability. | [Apply a model](../chemometrics/validation-application.md) |
| How close am I to the paper? | Match the population, preprocessing and metric before comparing numbers. | [Study comparisons](../workflow-templates/publications.md) |

## Work with data

- **My files** — [Import spectra](data-import.md#upload-your-own-files), [attach reference values](import-measurements.md) or [select samples by batch, tool or time](process-selection.md).
- **Reusable selections** — [Save a Data Portfolio](data-import.md#build-a-portfolio-in-my-dataset) or [reopen a saved run](projects-datasets-runs.md#run).
- **Reference data** — [Find a dataset](datasets-and-providers.md), [prepare a Raman example](ramanbench-pilot.md) or [work with NIST, HITRAN and synthetic spectra](references-synthesis.md).
- **Plate measurements** — [Plan a multi-well experiment](multi-well.md).

## Explain and share

[Report a result](reports-exports.md) · [Ask in-app chat](../onboarding/scientific-assistance.md) ·
[Connect Claude](../onboarding/connect-claude.md) · [Review privacy](../support/privacy.md)

[Method settings](../chemometrics/quick-reference.md) · [Glossary](../concepts/glossary.md)
