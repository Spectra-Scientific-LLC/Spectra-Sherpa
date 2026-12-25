# Audit and extend Sherpa

A useful review starts with a scientific claim that could be wrong. Follow the
claim from the input through the calculation to the value a user or assistant
sees. The paths below are relative to the public repository. In a development
checkout, use the same revision for the code, data and tests.

## Why does Öland say partial when every number matches?

The workflow reproduces the PCA in a wider study. Its ten successful checks
cannot establish that the species-distribution analysis was reproduced.
This distinction must survive a saved run, a report export and a question
from an AI client.

### What did the authors report?

The source, 104 plots, 317 bands, printed precision and claim scope are fixed before running.

Inspect `src/spectra_sherpa/data/release_reference_datasets/expected-results.json` and `data/templates/oland-grassland-pca.yaml` under the same package.

### Did the run actually use those inputs?

A changed selection or preprocessing breaks the comparison even if the output looks similar.

Inspect `app/services/reproduction_evidence.py` in `src/spectra_sherpa`, especially `oland_graph_issue`, `oland_population_issue` and `capture_oland_comparison`.

### What was saved?

The report travels with the run. Editing the live sheet cannot update that historical comparison.

Inspect `app/api/v1/routes/workflows/_helpers.py` and the saved output `__workflow__/reproduction`.

### Can a stale result reach the reader?

Both paths check the stored evidence against the claim. Neither substitutes the starter's expected result for missing observations.

Inspect `app/services/inspection_reproduction.py` in `read_checked_comparison`, called by `retained_reproduction` and the report reader in `app/api/v1/routes/workflow_export.py`.

### Who decides the wording?

Display rounding and the human-readable label preserve the stored decision. Never recompute pass or fail from rounded text.

Inspect `frontend/src/utils/reportReproduction.ts` and `scientificReportSummary.ts`.

### How to audit a proposed change

Ask the agent to identify the first point
where the observed and expected values diverge. Check a matching run and a run
with one additional sample source. The latter must lose the claim. In
`tests/test_workflow_oland_reproduction.py`, the independent calculation
diagonalizes the sample Gram matrix. That check catches errors that copying
the production function into the test would miss.

## Why can the PLS settings say three while the fitted model uses five?

A manual count can be saved while automatic selection is active. The stock
`data/templates/pls_calibration.yaml` selects by the one-standard-error rule.
Three is the stored manual value. The fitted count depends on the training data.

1. Trace `component_fit_mode` into `app/services/dag/nodes/modeling/fitted_pls_node.py`.
   Compare the selected count with the final refit and retained curve.
2. Inspect `app/services/dag/fold_graph_executor.py`. Repeated scans from one
   specimen must stay together. An outer test row must never select the count.
3. Check `app/services/inspection_science.py` and the saved diagnostics.
   An assistant must distinguish the requested settings from the actual fit.
4. Require a manual-fit control, a grouped automatic fit and a refusal with
   held-out responses. A silent fallback to three would make the reported
   validation describe a different procedure.

## Verify an agent's patch

From a [configured checkout](setup.md) with the reference data hydrated, run

```bash
python -m pytest -q tests/test_workflow_oland_reproduction.py tests/test_pls_automatic_selection.py
```

Ask for the exact revision, a failing example before the change, the smallest
change that fixes it, and the before-and-after scientific values. Review a
saved run after reopening it. When changing a reader or a fitted operation,
also check historical models and [generated contracts](generated-contracts.md).
A change to how a number is displayed should leave the saved number intact.

## Other engineering tasks

| I want to… | Start with | Then |
| --- | --- | --- |
| Automate analyses in Python | [Python installation](../onboarding/local-30-minutes.md) | [Python and notebooks](../onboarding/python-canonical-workflows.md) |
| Add my own Python function as a node, without forking | [Custom nodes](custom-nodes.md) | [`nodes check`](../reference/cli.md#commands) |
| Move a workflow between environments | [Python and notebooks](../onboarding/python-canonical-workflows.md) | [Portable workflow contract](sdk-workflow.md), [Workflow capsules](workflow-capsule.md) |
| Rely on SDK metrics and split identities | [SDK validation contract](sdk-validation.md) | [Scientific result surface contract](scientific-result-surface-contract.md) |
| Connect an AI provider to a deployment | [LLM provider extension](llm-provider.md) | [Tool contracts](tool-contracts.md) |
| Contribute a first-party scientific node | [Developer setup](setup.md) | [Adding a scientific node](adding-a-node.md), [Contributing](contributing.md) |
| Understand how the system fits together | [System overview](../architecture/index.md) | [Module map](../architecture/module-map.md), [Workflow execution](../architecture/workflows.md) |
| Find which file is the authority for a fact | [Where truth lives](../AUTHORITIES.md) | [Repository governance](repository-governance.md), [Generated contracts](generated-contracts.md) |
| Build, sign or accept a desktop release | [Testing and release hygiene](testing-release.md) | [Windows and macOS signing](native-desktop-release.md), [Ubuntu desktop release](ubuntu-desktop-release.md) |

## Custom node or first-party node?

| | Custom node | First-party node |
| --- | --- | --- |
| Where it lives | Your My nodes folder or your own package | This repository |
| Review | You | Maintainers, with qualification tests |
| Runs in | Local Workbench only | Workbench, SDK and, when admitted, hosted sites |
| Fitted models, reference values or groups | Not yet | Yes |
| Start with | [Custom nodes](custom-nodes.md) | [Adding a scientific node](adding-a-node.md) |

## Ground rules for contributions

- Scientific behavior is defined by nodes and their execution contracts. The
  Workbench, SDK and exports project those contracts; they do not re-implement
  the calculation. See [Code execution boundary](../architecture/code-execution-boundary.md).
- Generated reference sections and API types are regenerated, never edited by
  hand. See [Generated contracts and references](generated-contracts.md).
- Documentation pages are listed in `docs-publication.json` after an audience
  review; `scripts/check_public_docs.py` refuses unlisted pages.
- A change that alters a result surface must keep its population, units and
  validation design visible. See the
  [Scientific result surface contract](scientific-result-surface-contract.md).
