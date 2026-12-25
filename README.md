# Spectra Sherpa by [Spectra Scientific LLC](https://spectrascientific.ai)

[![PyPI](https://img.shields.io/pypi/v/spectra-sherpa)](https://pypi.org/project/spectra-sherpa/)
[![Python](https://img.shields.io/pypi/pyversions/spectra-sherpa)](https://pypi.org/project/spectra-sherpa/)
![Platform](https://img.shields.io/badge/platform-linux%20%7C%20macOS%20%7C%20windows-lightgrey)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-green)](LICENSE)
[![CI](https://github.com/Spectra-Scientific-LLC/Spectra-Sherpa/actions/workflows/ci.yml/badge.svg)](https://github.com/Spectra-Scientific-LLC/Spectra-Sherpa/actions/workflows/ci.yml)
[![Docs](https://img.shields.io/badge/docs-spectrascientific.ai-blue)](https://docs.spectrascientific.ai)

**Spectra Sherpa** is an open-source workbench for spectroscopy and chemometrics.
Start with a published study or your own measurements. Inspect the spectra,
build a model visually, and trace a prediction back to the samples, preprocessing
and settings that produced it. The Workbench and Python SDK use the same
scientific operations.

## Try a published study

1. Open **New Analysis** or **Analysis Starters** and choose the Öland grassland
   reflectance study. Sherpa pairs the workflow with the study data.
2. Run the principal component analysis (PCA) in the Workbench. Compare the
   variance explained by each of the first ten components with the paper.
3. Reopen the saved run in **Runs**. Inspect the steps and results, then
   change the workflow and run it again to see what changes.

[Published studies](docs/workflow-templates/publications.md) shows where the
results agree, where they differ and which parts of each study were tested.

## Find data for your analysis

In **Example Datasets**, search by keyword or filter by technique and target
availability. The v0.7.9 reference pack contains **72 entries across 83 CSV files**
covering Raman, NIR, VIS–SWIR reflectance and FTIR. One study can contribute
several entries, such as spectra collected on different instruments.

- [Dataset index and licenses](NOTICE.md#example-and-reference-datasets) lists
  the prepared datasets and additional samples, including Lavender FTIR.
- [Author credits and preparation notes](src/spectra_sherpa/data/release_reference_datasets/ATTRIBUTION.md)
  and [study citations](src/spectra_sherpa/data/release_reference_datasets/CITATIONS.md)
  identify the original sources. [RamanBench](https://github.com/ml-lab-htw/RamanBench)
  helped us find Raman studies.
- For provider downloads such as Eigenvector Corn, Diesel and NIR Shootout,
  [obtain the files from the provider](docs/workflows/datasets-and-providers.md).
  These files are separate from the bundled pack.

## Getting started

- **Desktop** — [Download a published installer](https://github.com/Spectra-Scientific-LLC/Spectra-Sherpa/releases)
  for your platform and [verify it](docs/support/local_install.md).
- **Browser** — [Try the hosted Demo](https://demo.spectrascientific.ai) with
  reference data. [Demo limits](https://docs.spectrascientific.ai/cloud/demo-access/) apply.
- **Local v0.7.9** — Follow the [source setup](docs/onboarding/local-30-minutes.md)
  for the features described above. Check the [release notes](docs/releases/0.7.9.md)
  against your installed version. Desktop and PyPI releases can lag this branch.

To install the latest [published Python package](https://pypi.org/project/spectra-sherpa/)
in a Python 3.11 (3.11.5 or later) or 3.12 virtual environment, run

```bash
python -m pip install spectra-sherpa
spectra-sherpa
```

Open `http://localhost:8000`. Local analysis needs no cloud account or AI service.
Optional extras include `scp` for EFA, MCR-ALS and SIMPLISMA, and `hitran` and
`nist` for reference-data integrations.

## Ask about a saved result

For example, ask *“Which samples entered calibration, which were excluded,
and which error was measured on held-out data?”* The project keeps the
scientific record when you switch assistants.

- **Claude Desktop** — In **Settings → Integrations**, choose a project,
  access level and expiry. [Connect Claude Desktop](docs/onboarding/connect-claude.md)
  and restart Claude. Local Model Context Protocol (MCP) access is read-only
  over stdio. You edit and run the workflow in the Workbench.
- **In-app chat** — Configure a supported local model or bring your own
  provider key. External providers receive permitted context and may charge
  for usage. [Local setup](docs/onboarding/local-30-minutes.md) covers configuration.

## Chemometric toolkit

| Task | Methods and tools |
| --- | --- |
| Prepare spectra | Smoothing and derivatives, baseline correction, MSC, SNV, OSC, normalization, scaling |
| Explore mixtures and populations | PCA, MCR-ALS, SIMPLISMA, EFA, hierarchical clustering |
| Calibrate and classify | PLS regression, PLS-DA, SIMCA, KNN |
| Select variables and transfer calibration | iPLS, CARS, SPA, MC-UVE, VIP, PDS, direct standardization |
| Evaluate and apply | Cross-validation, nested CV, selection stability, model comparison, batch prediction |

A **Project** holds datasets, workflows, saved runs, models, and reports.
**Workflows** describe the analysis; **runs** retain its recorded results.
Sample labels are distinct from observation identities, and calibration,
cross-validation, and held-out evaluation have different meanings.

The included **Python SDK** lets you compose and run typed workflows in code
using the same operations as the GUI. Supported workflows can be exported to
Python or notebooks. Start with [Python workflows](docs/onboarding/python-canonical-workflows.md);
consult the [Node Library](docs/nodes/index.md) and
[capability boundaries](docs/introduction/capabilities.md) for supported methods.

## Documentation

Full docs at **[docs.spectrascientific.ai](https://docs.spectrascientific.ai)**.

- **Get started:** [Demo, Pro and local OSS](docs/introduction/cloud-vs-local.md) · [Local onboarding](docs/onboarding/local-30-minutes.md) · [Import Your First Dataset](docs/onboarding/import-first-dataset.md)
- **Workflows:** [Data Import](docs/workflows/data-import.md) · [Projects, Datasets, and Runs](docs/workflows/projects-datasets-runs.md) · [Reports and Exports](docs/workflows/reports-exports.md)
- **Reference:** [Supported File Types](docs/introduction/file-types.md) · [Node Library](docs/nodes/index.md) · [Templates](docs/workflow-templates/index.md)
- **Develop:** [Architecture](docs/architecture/index.md) · [Contributing](docs/developers/contributing.md) · [Developer Setup](docs/developers/setup.md)

## Contributing and acknowledgements

Help improve readers, scientific methods, workflow examples, documentation, and
regression tests. For a scientific issue, include the data shape, processing
steps, and expected result, using shareable data where possible. See
[Contributing](CONTRIBUTING.md); code contributions require a signed CLA.

SpectraSherpa builds on work by the wider spectroscopy community:

- **[SpectroChemPy](https://www.spectrochempy.fr/)**, by Arnaud Travert and Christian Fernandez: optional EFA, MCR-ALS, and SIMPLISMA through a matrix adapter. Upstream readers and datasets are not exposed by this integration.
- **[HITRAN / HAPI](https://hitran.org/)**: molecular line data and tools for spectral synthesis.
- **[Eigenvector Research (EVRI)](https://eigenvector.com/resources/data-sets/)**: chemometrics teaching and research datasets, obtained by users directly rather than redistributed here.
- **[NIST](https://webbook.nist.gov/)**: Chemistry WebBook (SRD 69) and Quantitative Infrared Database (SRD 79) reference spectra.

Credit the methods and data you use. See [Attributions](docs/attributions/index.md)
and [Reference Libraries and Synthesis](docs/workflows/references-synthesis.md)
for citations and provider terms.

## License and warning

Copyright © 2026 [Spectra Scientific LLC](https://spectrascientific.ai).
Licensed under [AGPL-3.0](LICENSE); commercial licensing is available.
Third-party terms, including SpectroChemPy’s CeCILL-B license, are listed in [NOTICE](NOTICE.md).

> [!WARNING]
> Provided “AS IS,” without warranty. AI suggestions and model outputs require
> scientific review; successful execution does not establish analytical validity
> or fitness for a particular use. See [DISCLAIMER](DISCLAIMER).
