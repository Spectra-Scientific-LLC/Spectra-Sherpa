# Audit and extend Sherpa

Give your coding agent one behavior to explain before asking it to edit code.
You decide what would count as a correct result. The agent traces where Sherpa
makes that decision and finds a test that could prove your interpretation wrong.

- **Inspect an existing result.** Follow the Öland example below for a saved
  claim, or the PLS example for a model fitted during validation.
- **Extend Sherpa.** Start with [custom nodes](custom-nodes.md) for a local
  function. For a shared operation, [compare existing nodes and design a
  test before implementation](adding-a-node.md).

## Trace a saved claim with a coding agent

Why does Öland say **Partly reproduced** when all ten PCA values match?
Try this prompt from the public repository root.

> Work read-only at the current revision. Read AGENTS.md and docs/AUTHORITIES.md.
> Trace the Öland PCA status from the published claim through execution and
> storage to report export and AI inspection. For each step cite the file and
> symbol, the field it reads or writes, and who calls it. Identify where the
> status is decided and where it is checked again. Predict what both readers
> return if a saved source digest changes. Point to a test for that prediction.
> Separate observations from inferences and flag any missing link.

### Check the trace yourself

Paths beginning with `app/` and `data/` are under `src/spectra_sherpa/`.

1. **What was promised?** Compare `data/release_reference_datasets/expected-results.json`
   with `data/templates/oland-grassland-pca.yaml`. The workflow covers PCA on
   104 plots and 317 bands. Matching those values cannot establish that the
   study's species-distribution analysis was reproduced.
2. **Who decides?** In `app/services/reproduction_evidence.py`,
   `capture_oland_comparison` checks the graph and population before comparing
   explained variance. Follow `capped_reproduction_status` to see how the
   declared scope limits even a perfect match.
3. **What survives a save?** Find the call in `app/api/v1/routes/workflows/_helpers.py`.
   Follow the output `__workflow__/reproduction` into `read_checked_comparison`
   in `app/services/inspection_reproduction.py`. Check its caller
   `retained_reproduction` there and `_saved_report_reproduction` in
   `app/api/v1/routes/workflow_export.py`.
4. **Can you disprove the explanation?** Open `test_saved_report_and_inspection_agree`
   in `tests/test_workflow_oland_reproduction.py`. The legacy case reads an
   overbroad saved label as **Partly reproduced** without rewriting the record.
   The altered source case yields **Unverified** and no component rows in
   either reader. A rounding change in `frontend/src/utils/reportReproduction.ts`
   cannot fix a disagreement between these readers.

## Why can the PLS settings say three while the fitted model uses five?

A manual count can be saved while automatic selection is active. The stock
`data/templates/pls_calibration.yaml` selects by the one-standard-error rule.
Three is the stored manual value. The fitted count depends on the training data.

Here the question is which rows influenced the fit. Ask the agent to trace
one fold all the way to its fitted state.

> Follow component_fit_mode through app/services/dag/nodes/modeling/fitted_pls_node.py
> and app/services/dag/fold_graph_executor.py. Show the training and held-out
> specimen identities for one outer fold in a test fixture. Where can a response
> enter component selection? Compare the manual setting, curve, final refit and
> saved diagnostics in app/services/inspection_science.py. Cite tests for a
> manual fit, grouped selection and refusal of held-out responses. Make no edits.

Check `test_one_se_refits_exact_selected_count_and_reuses_its_curve` in
`tests/test_pls_automatic_selection.py`. Its independent choice must differ
from three, so a silent fallback fails. In
`test_real_fold_executor_keeps_specimens_disjoint_inside_selection`, verify
that only the first 45 of 60 rows enter selection and that each specimen
stays together. The right count alone cannot rule out leakage.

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

## Audit a published performance claim

> Trace the olive oil accuracy from Figure 3 to the held-out decisions. Show me
> where each oil's two scans are excluded from both fitted steps. Explain why
> the worksheet alone cannot certify this result. Report evidence before editing.

Use the [olive oil study](../workflow-templates/studies/tapp.md) and download
the [original archive](https://csr.quadram.ac.uk/example-datasets-for-download/).
From the repository root run the independent check.

```bash
PYTHONPATH=src python scripts/verify_tapp.py /path/to/FTIRSpectraOliveOils.zip
```

Check the input identity, both refits in each of 60 folds, the 120 decisions
and the two factor curves. An unchanged aggregate count could hide a different
set of mistakes. Ask for the first differing oil and the fitted sample IDs.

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
