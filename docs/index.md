# SpectraSherpa documentation

!!! abstract "Summary"
    SpectraSherpa is a local workbench and Python SDK for spectroscopy and
    chemometrics. **New here?** [Get started](onboarding/index.md). **Know what
    you need?** Jump straight to a task below, or search (press `/`).

SpectraSherpa takes FTIR, NIR, Raman and UV-Vis spectra, or feature tables,
from import to a reviewable result. You can inspect samples and axes, build an
analysis on a visual canvas or in Python, compare validated results and export
a reproducible record. Local scientific work needs neither an account nor an
AI provider.

These guides describe **SpectraSherpa v0.7.8**. A source version alone does not
establish availability: check [PyPI](https://pypi.org/project/spectra-sherpa/)
for the published package and follow
[Install and first run](onboarding/local-30-minutes.md) for the matching
installation route. The 0.7.8 desktop release includes signed
installers for Windows and Apple Silicon Macs, plus an unsigned Ubuntu 24.04
AppImage with build provenance.
[Desktop app](support/local_install.md) explains how to find, verify and
install them.

<figure class="ss-hero-figure">
  <img src="assets/workflow-canvas-hero.png" alt="Connected data, analysis, plot, and table nodes in the workflow canvas." />
</figure>

## How these docs are organized

Each section answers a different kind of question. Pages open with a short
summary, so you can tell within a few lines whether you are in the right place.

| Section | Read it when you want to… | Start with |
| --- | --- | --- |
| **[Get started](onboarding/index.md)** | Install, run a first analysis and learn the basic loop | [Install and first run](onboarding/local-30-minutes.md) |
| **[User guide](workflows/index.md)** | Do a specific job in the Workbench: import, build, compare, report | [Projects, datasets and runs](workflows/projects-datasets-runs.md) |
| **[Methods](chemometrics/index.md)** | Choose and interpret a chemometric method, and design its validation | [Quick reference](chemometrics/quick-reference.md) |
| **[Templates](workflow-templates/index.md)** | Begin from a ready-made workflow, including re-run published studies | [PCA starter](workflow-templates/pca.md) |
| **[Reference](reference/index.md)** | Look up an exact fact: a node parameter, a file format, a command, a term | [Node library](nodes/index.md) |
| **[Releases](releases/index.md)** | See what changed and how to upgrade | [SpectraSherpa 0.7.8](releases/0.7.8.md) |
| **[Developers](developers/index.md)** | Extend, embed or contribute to the package | [Custom nodes](developers/custom-nodes.md) |

## Common tasks

| I want to… | Go to |
| --- | --- |
| Install the local Workbench | [Install and first run](onboarding/local-30-minutes.md) |
| Describe my goal and get a suggested analysis | [Start from a goal](onboarding/starter.md) |
| Load spectra and reference values | [Import your first dataset](onboarding/import-first-dataset.md) |
| Check whether my instrument file can be read | [Supported file types](introduction/file-types.md) |
| Find the starter, nodes and metrics for a task | [Chemometrics quick reference](chemometrics/quick-reference.md) |
| Explore structure and unusual samples | [PCA](chemometrics/pca.md) |
| Build and validate a calibration | [Your first calibration](onboarding/first-calibration.md) |
| Compare preprocessing or model settings fairly | [Compare calibration workflows](workflows/optimize-saved-result.md) |
| Re-run a published chemometric study | [Published studies re-run](workflow-templates/publications.md) |
| Let Claude or ChatGPT read my project | [Connect Claude or ChatGPT](onboarding/connect-claude.md) |
| Add my own Python function as a node | [Custom nodes](developers/custom-nodes.md) |
| Share results or continue in Python | [Reports and exports](workflows/reports-exports.md) |
| Work from a notebook or script | [Python and notebooks](onboarding/python-canonical-workflows.md) |
| Upgrade an existing 0.6 installation | [Upgrade from 0.6 to 0.7](onboarding/upgrade-to-0.7.md) |

## What is included

The local Workbench provides projects, datasets, visual workflows, saved runs,
model application, tables, plots and reports. Scientific methods include
preprocessing, PCA, PLS and PCR, classification, variable selection, calibration
transfer, cross-validated calibration curves, per-group calibration and
peak/library comparison. EFA, MCR-ALS and SIMPLISMA require the optional
SpectroChemPy runtime.

Use [Current capabilities](introduction/capabilities.md) and
[Supported file types](introduction/file-types.md) to check prerequisites.
Optional reference acquisition, AI chat and the read-only MCP connection need
explicit configuration. Managed Advisor and Optimize services are not included
in OSS; see [Local OSS and hosted boundaries](introduction/cloud-vs-local.md).

## Interpret and document the result

Keep the evaluated population, units, preprocessing and validation design with
every reported metric. A successful run does not establish predictive
performance or laboratory qualification. See
[Validation and model application](chemometrics/validation-application.md).

Cite the methods and [upstream resources](attributions/index.md) used in your
analysis. The [developer guides](developers/index.md) describe the checked-out
source; they do not announce released features.
