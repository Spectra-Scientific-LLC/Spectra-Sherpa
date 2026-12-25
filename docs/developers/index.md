# Developers

!!! abstract "Summary"
    For people who extend, embed or contribute to SpectraSherpa. Pick your
    goal below; each path starts with one page. These guides describe the
    checked-out source, not a released feature set.

## Pick your path

| I want to… | Start with | Then |
| --- | --- | --- |
| Automate analyses in Python | [Python installation](../onboarding/local-30-minutes.md) | [Python and notebooks](../onboarding/python-canonical-workflows.md) |
| Add my own Python function as a node, without forking | [Custom nodes](custom-nodes.md) | [`nodes check`](../reference/cli.md#commands) |
| Drive analyses from scripts or notebooks | [Python and notebooks](../onboarding/python-canonical-workflows.md) | [Portable workflow contract](sdk-workflow.md), [Workflow capsules](workflow-capsule.md) |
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
