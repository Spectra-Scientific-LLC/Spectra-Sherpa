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
and settings that produced it.

[Use the Workbench](#use-the-workbench) · [Glossary](docs/concepts/glossary.md) · [Develop with Python](#develop-with-python)

## Use the Workbench

- **On your computer** — [Choose a desktop installer](docs/support/local_install.md)
  for Windows, Apple Silicon Mac or Ubuntu. Local analysis needs no cloud
  account or AI service.
- **In your browser** — [Try the hosted Demo](https://demo.spectrascientific.ai)
  with reference data. [See Demo limits](https://docs.spectrascientific.ai/cloud/demo-access/).

This guide describes [v0.7.9](docs/releases/0.7.9.md). Check the version on
the [download page](https://github.com/Spectra-Scientific-LLC/Spectra-Sherpa/releases)
to see which features are available in your installer.

## Try a published study

[Follow the desktop walkthrough](docs/onboarding/index.md) from installation to a saved result.
If Sherpa is already open, start here.

1. In **Dashboard → My Project**, choose **New Analysis → Partially reproduced**.
2. Select **Start** on **Öland Grassland PCA**, then **Run** in **Workflow**.
3. Open **Report** for that run. The first two components explain about
   65.5% and 23.5% of the spectral variation. The study also examined species
   distributions, which this workflow leaves untested.

[Find an analysis for your application](docs/workflows/index.md) ·
[Compare other studies with their papers](docs/workflow-templates/publications.md)

## Find data for your analysis

In **Example Datasets**, search by keyword or filter by technique and target
availability. The v0.7.9 reference pack contains **81 entries across 92 CSV files**
covering Raman, NIR, VIS–SWIR reflectance, UV-Vis and FTIR. One study can contribute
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

## Ask about a saved result

For the Öland study, ask *“How much of the variation do the first two
components explain?”* For a calibration, ask *“Which samples were held out?”* The project keeps the
scientific record when you switch assistants.

- **Claude Desktop** — In **Settings → Integrations**, choose a project,
  access level and expiry. [Connect Claude Desktop](docs/onboarding/connect-claude.md)
  and restart Claude. Local Model Context Protocol (MCP) access is read-only. You edit and run the workflow in the Workbench.
- **In-app chat** — Configure a supported local model or bring your own
  provider key. External providers receive permitted context and may charge
  for usage. [Explore AI assistance](docs/onboarding/scientific-assistance.md).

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

[Import your first dataset](docs/onboarding/import-first-dataset.md) ·
[Build a calibration](docs/onboarding/first-calibration.md) ·
[Inspect saved runs](docs/workflows/projects-datasets-runs.md) ·
[Export a report](docs/workflows/reports-exports.md) ·
[Full user guide](docs/workflows/index.md)

## Develop with Python

Choose the installation that fits your work. These commands refer to the
0.7.9 packages once published. Check [release availability](docs/onboarding/local-30-minutes.md)
before installing.

| Goal | Install |
| --- | --- |
| Build and inspect a workflow locally | `pip install spectra-sherpa` |
| Let an external assistant read saved evidence over local MCP (stdio) | `pip install "spectra-sherpa[mcp]"` |
| Use numerical methods in a notebook or another application | `pip install spectra-sherpa-sdk` · [Source installation and example](sdk/README.md) |

For either Workbench installation, run `spectra-sherpa` and open
`http://localhost:8000`. Use the [workflow SDK](docs/onboarding/python-canonical-workflows.md)
to script full workflows. The separate [numerical SDK](sdk/README.md) imports
as `spectra_sherpa_sdk` and runs without the Workbench or a web server.

Python 3.11.5 through 3.14 is supported. For NumPy 1.26.4 use Python 3.11
or 3.12. Newer interpreters require NumPy 2. Both the local Workbench and
the numerical SDK accept SciPy 1.13 or later in the 1.x series and
scikit-learn 1.6 or later in the 1.x series. To apply a shared `.sherpa` project,
use the [pinned application environment](docs/onboarding/upgrade-to-0.7.md#apply-a-shared-project).
You can inspect a verified archive on a different runtime.

Optional Workbench extras
include `scp` for EFA, MCR-ALS and SIMPLISMA, and `hitran` and `nist`
for reference data.

[Developer setup](docs/developers/setup.md) · [Architecture](docs/architecture/index.md) ·
[Custom nodes](docs/developers/custom-nodes.md) · [Developer guides](docs/developers/index.md)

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
