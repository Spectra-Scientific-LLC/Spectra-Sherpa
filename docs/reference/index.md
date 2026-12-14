# Reference

!!! abstract "Summary"
    Exact facts to look up rather than read through: what the package can do,
    which files it reads, every node's ports and parameters, commands and
    environment variables, terms, citations and licenses.

| Look up… | Page |
| --- | --- |
| What this version can do, and its limits | [Current capabilities](../introduction/capabilities.md) |
| Whether a file format or variant is read natively | [Supported file types](../introduction/file-types.md) |
| What the local package includes and what the hosted services add | [Local OSS and hosted boundaries](../introduction/cloud-vs-local.md) |
| A node's ports, parameters, defaults and options | [Node library](../nodes/index.md) |
| A `spectra-sherpa` command, option or environment variable | [Command line and environment](cli.md) |
| The meaning of a term used in the app | [Glossary](../concepts/glossary.md) |
| The task-to-starter-to-metric map | [Chemometrics quick reference](../chemometrics/quick-reference.md) |
| Literature behind preprocessing and validation choices | [Scientific references](../scientific-references/index.md) |
| How to credit upstream software and data | [Attributions](../attributions/index.md) |
| License terms | [License](../introduction/license.md) |

## Node library by category

| Category | Covers |
| --- | --- |
| [Data](../nodes/data.md) | Loading files and collections, attaching targets, filtering samples, train/test splits, synthesis and NIST libraries |
| [Preprocessing](../nodes/preprocessing.md) | Smoothing, derivatives, baselines, normalization, scatter correction, resampling, calibration transfer and time series |
| [Exploratory](../nodes/exploratory.md) | PCA, clustering, curve resolution, PARAFAC, peaks and library comparison |
| [Regression](../nodes/regression.md) | Linear, PLS, PCR and SVR regression, per-group calibration and saved-model application |
| [Classification](../nodes/classification.md) | KNN, PLS-DA and SIMCA, their application and permutation tests |
| [Selection and validation](../nodes/selection-validation.md) | Cross-validation, nested CV, calibration curves, evaluators, outliers, variable and band selection, metadata features |
| [Output](../nodes/output.md) | Plots, tables and exports |
| [Optional SpectroChemPy](../nodes/spectrochempy.md) | EFA, MCR-ALS and SIMPLISMA with the `scp` extra |
