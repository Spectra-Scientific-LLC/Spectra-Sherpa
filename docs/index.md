# Spectra Sherpa documentation

!!! abstract "Start here"
    [Use the Workbench](onboarding/index.md) to explore spectra and build a model without writing code.
    [Develop with Python](developers/index.md) to automate an analysis or extend Sherpa.

## Use the Workbench

[Install the desktop app](support/local_install.md) or [open the Demo](https://demo.spectrascientific.ai).
Start with a [published study](workflow-templates/publications.md) to compare
your results with the paper, or [import your own measurements](onboarding/import-first-dataset.md).
Local analysis needs no cloud account or AI service.

<figure class="ss-hero-figure">
  <img src="assets/workflow-canvas-hero.png" alt="Connected data, analysis, plot, and table nodes in the workflow canvas." />
</figure>

## Common tasks

| I want to… | Go to |
| --- | --- |
| Look up an unfamiliar term | [Glossary by topic](concepts/glossary.md) |
| Install the local Workbench | [Desktop installation](support/local_install.md) |
| Describe my goal and get a suggested analysis | [Start from a goal](onboarding/starter.md) |
| Load spectra and reference values | [Import your first dataset](onboarding/import-first-dataset.md) |
| Check whether my instrument file can be read | [Supported file types](introduction/file-types.md) |
| Find the starter, nodes and metrics for a task | [Chemometrics quick reference](chemometrics/quick-reference.md) |
| Explore structure and unusual samples | [PCA](chemometrics/pca.md) |
| Build and validate a calibration | [Your first calibration](onboarding/first-calibration.md) |
| Compare preprocessing or model settings fairly | [Compare calibration workflows](workflows/optimize-saved-result.md) |
| Re-run a published chemometric study | [Published studies re-run](workflow-templates/publications.md) |
| Let Claude read my project | [Connect Claude](onboarding/connect-claude.md) |
| Share results | [Reports and exports](workflows/reports-exports.md) |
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
analysis.

## Develop with Python

[Install Python dependencies and build from source](onboarding/local-30-minutes.md) ·
[Script a workflow](onboarding/python-canonical-workflows.md) ·
[Create a node](developers/custom-nodes.md) · [Developer guides](developers/index.md)

## Version and availability

These guides describe **SpectraSherpa v0.7.9**. A source version alone does not
establish availability. Check [PyPI](https://pypi.org/project/spectra-sherpa/)
for the published package and follow
[Install and first run](onboarding/local-30-minutes.md) for the matching
installation route. The 0.7.9 desktop build includes signed
installers for Windows and Apple Silicon Macs, plus an unsigned Ubuntu 22.04
AppImage with build provenance.
[Desktop app](support/local_install.md) explains how to find, verify and
install them.
