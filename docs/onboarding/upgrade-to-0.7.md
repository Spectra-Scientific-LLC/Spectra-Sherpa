# Upgrade from 0.6 to 0.7

!!! abstract "Summary"
    For 0.6.x users: back up your data directory, install 0.7.9 into a fresh
    Python 3.11.5–3.14 environment, open your projects and check a saved run.
    Then read the short list of behavior changes below.

The 0.7 series adds a read-only MCP connection, custom nodes, a single
Workbench sidebar, measurement-step import and new calibration operations.
On first start, 0.7 backs up and upgrades the local database before it opens
your projects. An older version refuses a database that a newer one has
upgraded, so keep your own backup if you may need to go back. For everything
that changed, see
[SpectraSherpa 0.7.9](../releases/0.7.9.md).

## Apply a shared project

Opening a shared `.sherpa` archive checks its contents. Applying its model
also checks the numerical libraries required by its saved workflow.
An ordinary installation with newer libraries can pass the first check
and stop at the second. For v0.7.9, use the desktop installer or create
a separate Python 3.11.5–3.12 environment. Once the Workbench release is
available, install these versions there and reopen the original archive.

```bash
python -m pip install "spectra-sherpa==0.7.9" "numpy==1.26.4" "scipy==1.17.1" "scikit-learn==1.9.0"
```

Python 3.13 and 3.14 require NumPy 2. Keep those environments for local
analysis. Saved models and shared project archives have separate checks.

## 1. Check the requirements

- **Python 3.11.5 through 3.14.x.** 0.7 raises the minimum from 3.11 to
  3.11.5. Python 3.13 and 3.14 need NumPy 2.
- **Node.js 22**, only if you build the Workbench from a Git source checkout.
- Desktop users: a desktop installer exists for a version only when its
  release lists one. See [Desktop app](../support/local_install.md).

## 2. Back up

1. Quit every running SpectraSherpa process.
2. Copy the complete data directory. Its default is `~/.spectra_sherpa`
   (`%USERPROFILE%\.spectra_sherpa` on Windows):

   ```bash
   cp -a "$HOME/.spectra_sherpa" "$HOME/.spectra_sherpa.pre-0.7-backup"
   ```

3. Keep the backup until you have reopened and checked your saved work in 0.7.

## 3. Install

Install only a published version from PyPI, and only after checking that it is
available there. Substitute that version for `VERSION`:

```bash
python3.12 -m venv .venv-sherpa-0.7
source .venv-sherpa-0.7/bin/activate   # Windows PowerShell: .venv-sherpa-0.7\Scripts\Activate.ps1
python -m pip install "spectra-sherpa==VERSION"
spectra-sherpa
```

Name the extras you use in the same command, for example
`"spectra-sherpa[scp,hitran,nist,mcp]==VERSION"`. The new `mcp` extra adds the
adapter for [Connect Claude](connect-claude.md). For an exact
reviewed source checkout or wheel before publication, follow
[Install and first run](local-30-minutes.md).

## 4. Check your work

1. Open the Workbench and wait for the first start to finish preparing the
   database.
2. Open a project you care about, then a saved run. Check that its dataset,
   workflow version and metrics are the ones you expect.
3. Apply a saved model to a small file whose predictions you already know.
4. If a project does not open, stop and restore the backup. Do not edit the
   SQLite database or a project archive by hand.

## What behaves differently

| Area | In 0.7 | What to do |
| --- | --- | --- |
| Navigation | One sidebar holds pages, sections and retained views, on the web and in the desktop app. The desktop app has no native menu bar. | Look for former menu items in the sidebar. |
| Guided PLS calibration | Refuses data with several spectra per specimen when it starts, rather than after the development run. | Fit PLS, connect **Regression Evaluator** and choose **Whole groups** as its fold design. |
| Applied-model results | Results and report exports of a model applied to new data say the predictions are prediction-only. | Quote held-out metrics from the evaluation run, not from the application. |
| Starter catalog | **New Analysis** lists the same starters on every site, including 40 published-study starters. | See [Templates](../workflow-templates/index.md). |
| Reference catalog | The UVSpectra10 OES reference dataset is withdrawn. A saved reference to it fails with an unknown-dataset error. | Use the Eigenvector `metal_etch_oes` example or your own OES files. |
| AI chat model | Named providers no longer fix the model. A saved model that its provider has shut down, such as `deepseek-chat`, is replaced. | Check the model in **Settings → API keys**. For Ollama, choose one that you have installed. |
| AI indicator | The top bar shows where AI runs: Local, Hosted or Off. | Check it before you share project content with a chat provider. |

## New things to try

- [Connect Claude](connect-claude.md) to read one project without
  letting the AI change anything.
- Turn a Python function into a node with [Custom nodes](../developers/custom-nodes.md).
- Prepare one measurement step with separate reference values:
  [Import a measurement step](../workflows/import-measurements.md).
- Explore material, batch, step, tool and time groups during import:
  [Explore process groups](../workflows/process-selection.md).
- Re-run a published study: [Published studies re-run](../workflow-templates/publications.md).
