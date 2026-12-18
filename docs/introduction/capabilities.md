# Current Capabilities

!!! abstract "Summary"
    What v0.7.8 can do, organized by scientific task, with what
    to check before interpreting each result. Also lists the optional extras and
    what the local package does not include.

This page describes **SpectraSherpa OSS v0.7.8**.
Source availability, Python-package publication and desktop-installer publication
are separate. See [installation](../onboarding/local-30-minutes.md).

## Scientific work

| Task | Available path | Check before interpreting |
| --- | --- | --- |
| Import and inspect | Qualified native readers, matrix preview, axes, source metadata, sample tables, measurement-step import and process-group selection | Format variant, row order, missing values, axis quantity and units |
| Preprocess spectra | Smoothing/derivatives, baseline correction, normalization, scatter correction, scaling, even-grid resampling and region selection | Whether each transform is appropriate and where its fitted state was learned |
| Explore data | PCA, clustering, peak finding and library comparison | Sample structure, residuals and chemical plausibility; similarity is not identification |
| Calibrate | PLS and PCR regression, cross-validated calibration curves, per-group calibration, band areas, metadata covariates, variable selection, calibration transfer and saved-model application | Target alignment, component selection, instrument compatibility and validation design |
| Classify or screen | KNN, PLS-DA and SIMCA | Class order, class balance, rejection behavior and held-out evidence |
| Resolve mixtures | EFA, MCR-ALS and SIMPLISMA with the optional SCP extra | Rank, constraints, initialization and solution ambiguity |
| Analyze multiway data | Native PARAFAC on explicitly modeled supported multiway inputs | Mode meaning and missing-data contract; no guided imaging/ROI workflow is included |
| Reproduce a study | 30 publication starters that re-run published studies on their bundled data | Each starter's stated agreement and the reason when a study is not reproduced |
| Record and share | Saved runs, short/detailed reports, table/plot exports, supported Python/notebook exports and project packages | Retained result scope, source availability and recipient runtime requirements |

Use the [scientific guides](../chemometrics/index.md) for interpretation and the
[node reference](../nodes/index.md) for the source version's exact parameters
and ports. A template is a starting recipe, not a validated analytical method.

## Data and optional capabilities

The base installation includes the local Workbench, Python SDK and native
readers listed in [Supported file types](file-types.md). Reader support is
limited to documented variants, not every file with the same extension.

- **SCP extra:** EFA, MCR-ALS and SIMPLISMA. It adds no file readers or dataset catalog.
- **NIST extra:** configured WebBook acquisition; previously acquired local data
  can be used without a new network request.
- **HITRAN extra:** configured line-data acquisition and gas-phase synthesis.
  A personal key and permitted network access are also required.
- **MCP extra:** the adapter that lets an AI client read one project through a
  read-only connection. See [Connect Claude or ChatGPT](../onboarding/connect-claude.md).
- **Provider teaching data:** obtain files such as Corn directly from the
  provider, then import them. A catalog listing does not redistribute the data.

## Validation and reports

Calibration, cross-validation, held-out evaluation and application are distinct
result populations. Read the retained split/fold evidence and target units
alongside the metrics. Repeated validation measures sensitivity to partitions
of the same data; it does not create additional independent specimens.

Reports present saved results. They do not fit a missing model, invent missing
units or establish regulatory compliance. See
[Validation and model application](../chemometrics/validation-application.md)
and [Reports and exports](../workflows/reports-exports.md).

## AI and hosted-product boundary

Local OSS offers optional basic chat through a configured provider, and a
read-only MCP connection through which an AI client you choose can inspect one
project. Neither is the project-aware managed Advisor or hosted Optimize
service. Computation does
not require AI, a subscription, or a hosted account. See
[Product boundaries](cloud-vs-local.md) and
[Scientific assistance](../onboarding/scientific-assistance.md).

## Limits

The installed Workbench executes its shipped canonical nodes and, only when you
turn them on in local Workbench, your own [custom nodes](../developers/custom-nodes.md).
It does not run arbitrary workflow code; see
[Code execution boundary](../architecture/code-execution-boundary.md). Export support is contract-specific,
not a promise that every graph becomes a standalone script.

General hyperspectral-image analysis, unlisted vendor formats, laboratory
certification, and guaranteed predictive performance are not implied by the
available numerical methods. Check a representative file and a small workflow
before committing a full study.
