# Glossary

!!! abstract "How to use this page"
    Start with **Basic** for the words you see in the Workbench. Use **Advanced**
    when you need to check a result, a file or a connection.

[Installation](#installation) · [Operating modes](#operating-modes) ·
[Projects and data](#projects-and-data) · [Workflows and models](#workflows-and-models) ·
[Validation](#validation) · [AI and MCP](#ai-and-mcp) · [Reproducibility](#reproducibility)

## Installation

[Choose a desktop download](../support/local_install.md) for the computer where you will analyze your data.

### Basic

| Term | What it means |
| --- | --- |
| **Installer** | A download that sets up Sherpa on your computer. The desktop app includes the software needed to run an analysis. |
| **Windows EXE** | The installer you run after downloading the Windows version from GitHub. |
| **Microsoft Store** | A separate way to install and update the Windows app. Windows manages the installation for you. |
| **Mac disk image (DMG)** | Open this file and drag Spectra Sherpa into Applications. Launch the copy in Applications. |
| **Linux AppImage** | A single application file. On Ubuntu, allow it to run as a program, then open it. |
| **Version** | The release you are using. Check it when instructions or results differ between computers. A Store package may have its own version number. |

### Advanced

| Term | What to check |
| --- | --- |
| **Architecture** | The processor family a download supports. The Mac build targets Apple Silicon (arm64). The Windows and Ubuntu builds target x64 (x86-64). |
| **Signature and notarization** | A signature identifies the publisher and detects changes after signing. Apple also checks a submitted Mac app for known malicious content. |
| **Checksum (SHA-256)** | A fingerprint of a file. Compare it with the published value in `SHA256SUMS` to check that you have the expected download. |
| **Build provenance** | A record connecting a build to its source and build process. The Ubuntu AppImage has build provenance and is unsigned. |

## Operating modes

[Compare local and hosted use](../introduction/cloud-vs-local.md). A browser window alone does not tell you where the analysis runs.

### Basic

| Term | Where the work happens |
| --- | --- |
| **Workbench** | The visual workspace for loading measurements, building workflows and inspecting results. |
| **Local OSS** | The open-source edition runs on your computer. Core calculations work offline without an account or AI provider. |
| **Hosted Demo** | An online workspace for exploring Sherpa with example data. A Demo project stays in that service. |
| **Hosted Pro** | A separate managed service for working with your own data. Available actions depend on your account and project access. |

### Advanced

| Term | What it means |
| --- | --- |
| **Local server (localhost)** | Your browser can display a Workbench running on the same computer. A local address such as `localhost` points back to that computer. |
| **Online services** | Retrieving a reference spectrum or asking a remote AI provider needs a connection even when the calculation runs locally. |
| **Runtime** | The software available to perform a calculation. Two installations can offer different optional methods or file readers. |

## Projects and data

[Import a dataset](../onboarding/import-first-dataset.md) or [build a portfolio](../workflows/data-import.md#build-a-portfolio-in-my-dataset).

### Basic

| Term | What it means |
| --- | --- |
| **Project** | One workspace for your datasets, workflows, saved runs, models and reports. |
| **New Analysis** | Start a project from the Dashboard with a study, a dataset and starter, or a blank workspace. |
| **Dataset** | The measurements and their labels, axes and associated information. A spectrum might have a wavelength axis and a moisture measurement. |
| **Data Portfolio** | A saved choice of files, target, groups and included samples. **Save portfolio** lets you reuse a selection while preserving the source measurements. |
| **Target** | What the model predicts, such as moisture content or a material class. |
| **Specimen and observation** | A specimen is the physical sample. Three scans of one specimen give three observations of that specimen. |
| **Saved location** | A link back to a project, section and view. |

### Advanced

| Term | What it means |
| --- | --- |
| **Experiment** | An import record that keeps related files, specimen information, metadata and versions together inside a project. |
| **Sample mask** | A record of included and excluded rows. You can review a suspected outlier without deleting its measurements. |
| **Multi-well acquisition plan** | The planned samples, factors, wells and measurement order. The [measured sample table](../workflows/multi-well.md) records what was actually collected. |
| **Admitted** | A file or dataset has passed the applicable input checks. For example, a reader recognizes the file structure and can interpret its contents. |

## Workflows and models

[Build a workflow](../workflows/build-a-workflow.md) or [reopen a saved run](../workflows/projects-datasets-runs.md).

### Basic

| Term | What it means |
| --- | --- |
| **Starter** | A ready-to-run starting point for a task such as exploring spectra with PCA. |
| **Analysis Starter** | Add a starting workflow to the current project using your selected data. |
| **Workflow** | The sequence of steps from measurements to results. |
| **Workflow sheet** | The canvas where you arrange and connect the steps of one workflow. |
| **Node** | One step, such as correcting a baseline or fitting a regression. |
| **Runs** | The saved history of executions. A run records what happened with the data and settings used that time. |
| **Models** | Where you find fitted models to inspect or apply to new measurements. |
| **Application** | A fitted model prepared for predictions in Deploy, either interactively or through a watched folder. |

### Advanced

| Term | What it means |
| --- | --- |
| **Template** | The versioned recipe behind a starter, including the [data it requires](../workflow-templates/index.md). |
| **Fitted state** | Values learned from the training data and needed again for prediction, such as centering values and PCA loadings. |
| **Model ID** | The identifier for a particular saved model. Use it to distinguish models with similar names. |

## Validation

[Design a validation](../chemometrics/validation-design.md) or [compare a study with its paper](../workflow-templates/publications.md).

### Basic

| Term | What it means |
| --- | --- |
| **Calibration** | Fitting a relationship between measurements and known target values. |
| **Cross-validation (CV)** | Repeatedly fit on part of the development data and evaluate on the portion left out. Each portion is a fold. |
| **Group** | Rows that should stay together when splitting the data, such as repeated scans of one specimen. |
| **Held-out group** | A whole group kept out of model fitting and selection for a separate evaluation. |
| **Evidence** | A record you can inspect to check a claim, such as the sample assignments behind a reported test error. |

### Advanced

| Term | What to look for |
| --- | --- |
| **RMSECV and RMSEP** | Root mean squared error from cross-validation and from prediction, respectively. Check the evaluation samples, target and units before comparing them. |
| **Structural compatibility** | The data provide the fields a method needs. For example, PLS regression requires a numeric response. |
| **Scientific sufficiency** | Whether the data support the claim. A compatible dataset can still contain too few independent specimens to estimate performance reliably. |
| **Qualification** | A documented check against a stated expectation, such as whether a method returns known values and rejects invalid inputs. |

## AI and MCP

[Connect Claude Desktop](../onboarding/connect-claude.md) or [use in-app chat](../onboarding/scientific-assistance.md).

### Basic

| Term | What it means |
| --- | --- |
| **AI assistant** | A tool that can explain a workflow or discuss a saved result. Sherpa performs the scientific calculations. |
| **Bring your own key (BYOK)** | Configure in-app chat with your chosen provider. Its data terms and usage charges apply. |
| **Model Context Protocol (MCP)** | A standard way for an assistant to ask Sherpa for information. For example, it can request the settings used for a saved run. |
| **Client and server** | The client, such as Claude Desktop, asks a question through a tool. The Sherpa MCP server returns the information it is allowed to share. |
| **Read-only access** | The local OSS connection can inspect permitted information. You edit and run the workflow in the Workbench. |
| **Project access** | Choose the project, what the assistant can read and when access ends. For a question about run metrics, include results access. |

### Advanced

| Term | What to check |
| --- | --- |
| **Tool** | A specific request an assistant can make, such as listing runs or comparing two saved results. |
| **Scope** | The actions and information a connection permits. Methods-only access lets an assistant explain algorithms without reading a project. |
| **Expiry and revocation** | Expiry ends access at the chosen time. Revocation ends it early. Neither withdraws information already sent. |
| **Coded names** | Local Claude connections can replace sensitive labels with codes. Use **Find observation** in Sherpa to locate a reported code. |
| **stdio** | A local communication channel between the client and Sherpa. A cloud-based assistant can still send the responses to its provider. |
| **HTTPS connector** | A client connects to a remote service over an encrypted web connection. The service determines which tools and projects are available. |

## Reproducibility

### Basic

| Term | What it means |
| --- | --- |
| **Provenance** | The history of the source and the changes made to it, such as the spectral region retained for a model. |
| **Source identity** | The specific file or source record behind a measurement, even if you rename the dataset. |
| **Custody** | Who holds the data or model and for how long. A trial workspace may have a retention limit. |

### Advanced

| Term | What it means |
| --- | --- |
| **Content identity** | A fingerprint of the scientific content that stays the same when you edit the display name. |
| **Digest-bound** | Linked to a particular fingerprint. Replacing the file can invalidate the link even when the filename stays the same. |
| **Implementation identity** | A fingerprint of the code and rules used for a calculation. A change can require fresh qualification. |
| **Projection** | A selected view of a larger record, such as a run summary containing metrics without the raw spectra. |

For **authority**, **canonical** and **closed contract**, see the [developer terminology](../developers/repository-governance.md#developer-terminology).
