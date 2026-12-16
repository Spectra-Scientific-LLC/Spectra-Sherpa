# User guide

!!! abstract "Summary"
    Task guides for the Workbench, arranged in the order you meet them in the
    sidebar: Project, Data, Workflow, Runs and Report. Find your task in the
    table, then follow one page.

New to the Workbench? Do [Get started](../onboarding/index.md) first. For why a
method behaves as it does, see [Methods](../chemometrics/index.md); for exact
node parameters, see the [Node library](../nodes/index.md).

## How work is organized

A **project** holds datasets, workflows and runs. A **workflow** is a graph of
nodes on the canvas. A **run** is one execution of a saved workflow version on a
named dataset, and keeps its settings, metrics and outputs.
[Projects, datasets and runs](projects-datasets-runs.md) explains the model in
full.

```mermaid
flowchart LR
    P[Project] --> D[Data: import and select]
    D --> W[Workflow: build on the canvas]
    W --> R[Runs: review and compare]
    R --> O[Report and export]
```

## Find your task

| Sidebar | I want to… | Guide |
| --- | --- | --- |
| Project | Understand projects, versions and runs | [Projects, datasets and runs](projects-datasets-runs.md) |
| Project | Describe a goal and get a suggested plan | [Start from a goal](../onboarding/starter.md) |
| Data | Upload files, import reference datasets or build a portfolio | [Data import](data-import.md) |
| Data | Import one measurement step with separate reference values | [Import a measurement step](import-measurements.md) |
| Data | Choose rows by material, batch, step, tool or time | [Explore process groups](process-selection.md) |
| Data | Know where a dataset came from and who may redistribute it | [Datasets and providers](datasets-and-providers.md) |
| Data | Search NIST or HITRAN, or synthesize gas-phase spectra | [Reference libraries and synthesis](references-synthesis.md) |
| Data | Lay out 6- to 1536-well plates | [Multi-well experiments](multi-well.md) |
| Data | Try the RamanBench pilot | [RamanBench pilot](ramanbench-pilot.md) |
| Workflow | Place, connect and run nodes | [Build a workflow on the canvas](build-a-workflow.md) |
| Workflow | Choose scatter correction, derivatives and normalization | [Preprocessing spectra](preprocessing.md) |
| Workflow | Start from a ready-made recipe | [Templates](../workflow-templates/index.md) |
| Runs | Compare preprocessing or model settings fairly | [Compare calibration workflows](optimize-saved-result.md) |
| Runs | Decide whether a model is ready to use | [Compare results and review a model](../chemometrics/comparison-and-promotion.md) |
| Report | Share a report, figures, tables or a project package | [Reports and exports](reports-exports.md) |
| Settings | Ask an AI provider about a result | [Scientific assistance](../onboarding/scientific-assistance.md) |
| Settings | Let Claude or ChatGPT read a project | [Connect Claude or ChatGPT](../onboarding/connect-claude.md) |
| Settings | Check what leaves your computer | [Privacy statement](../support/privacy.md) |

## Working in Python instead

Every Workbench analysis can also be driven from a script or notebook with the
same nodes. See [Python and notebooks](../onboarding/python-canonical-workflows.md)
and the [portable workflow contract](../developers/sdk-workflow.md).
