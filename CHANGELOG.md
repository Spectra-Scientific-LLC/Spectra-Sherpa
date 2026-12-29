# Changelog

All notable changes to SpectraSherpa will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.7.9] - 2026-12-28

### Claude Desktop

- Reset also cleans up old Claude Desktop project entries with no active local permission, even when Project access is empty. Use **Remove old connections** to clean them up separately. Unrecognized project connections launched by other installations are preserved.
- An empty `env` object no longer blocks a matching local connection. Reset a conflicting entry from **Settings → Integrations** without editing JSON, then choose what to share again.

### Local dataset inspection

- Use recorded CSV columns for grouping without losing them when selecting a response.
- Ask a connected local assistant to check repeated specimens, fold overlap, target extremes, batch association and unusual spectra, or to compare groups without sending spectra.

### Local Python compatibility

- Support Python 3.11.5 through 3.14 with NumPy 2, plus NumPy 1.26.4 on
  Python 3.11 and 3.12. The Workbench and standalone numerical SDK support
  SciPy 1.13–1.x and scikit-learn 1.6–1.x. The SDK builds from source.
- Preserve the Anton 532 MSC fit across NumPy versions, KNN text labels
  and tied hierarchical clustering cuts across older library versions,
  and pooled LDA covariance after scikit-learn 1.10 changed its scaling.
- Shared project application still checks the exact numerical runtime.
  See the [upgrade guide](docs/onboarding/upgrade-to-0.7.md#apply-a-shared-project).

### Fixed

- AI chat works again with the default provider. DeepSeek shut down `deepseek-chat` in July 2026, so new setups use a current model, and a saved model that its provider has shut down is replaced at that provider only.
- AI chat no longer lets Ollama drop the start of a long question without warning. Sherpa assumes a 4,096-token context until you set `SPECTRA_BYOK_CONTEXT_TOKENS`, and says when a question does not fit.
- A Virtual Fab version 2 wafer keeps its identity when it changes lots, slots or chambers between steps. The lot is no longer part of a die's or a target's identity. A package that records one wafer, step, die, target, site and repeat twice is refused, which also catches slot numbers used as wafer IDs.
- The Run page names the number of components each PLS model was fitted with, not the number set before cross-validation chose another. Claude receives the same number.
- A dataset or portfolio name that repeats one of its file names reaches Claude only as a code, like the file name itself.
- When saving the target and groups fails, My Dataset says so and offers **Try again**. Previously Build workflow stayed unavailable without a reason.
- Merge Features and Select Columns keep the validation groups of their input, so a grouped split works on the result.
- When the responses in one table have different units, the selected response keeps its own unit.
- Short and all-digit identities, such as sample 7 or lot 123, no longer reach an assistant inside labels, warnings, links, errors or curation reasons. Text that contains one is withheld whole; counts and metrics sent as numbers are unchanged.
- The assistant's dataset description handles class labels: it reports categorical responses and counts their missing values without treating labels as numbers.
- Virtual Fab version 2 target definitions can be scoped to a lot, wafer or die, so the same target name can have its own design or location there.
- An LDA model trained on PLS or PLS-DA scores accepts only scores from the same fitted model. Scores from another projection share the LV names but are refused instead of silently changing predictions. Apply Fitted PLS now returns labelled scores that record their projection. Apply Saved Model applies such an LDA model to scores, and an LDA trained on a matrix without a feature axis is refused rather than applied unchecked. The Tapp starter now says that its worksheet fits all 120 spectra and points to the study card for validation.
- Saved model applications, deployments and Runs keep working after PLS, PLS-DA and the other classifiers gained projected scores. Sherpa reads each saved application with its exact earlier definition.
- VIP-assisted PLS now runs on a Data Portfolio with validation groups. Variable selection kept the earlier receipt for its target and groups, so the model fitted on the selected variables refused to run.
- My Dataset keeps the plotted dataset, the title and the workflow source together. Previously, with several datasets in one project, the plot could show one dataset while Build workflow sent another.
- Build workflow stays unavailable while the selected dataset is not previewed, and says how to continue.
- Choosing a different example dataset no longer keeps the first starter's name or selection. A library import opens the dataset it created.
- Opening an example again uses the original data. If the project's copy was edited or is missing, Sherpa imports a fresh copy and keeps the earlier one.
- Each workflow export gets its own folder and archive, so two exports with the same name cannot mix results.
- Publication starters say what was and was not reproduced. A study is Reproduced only when its values match the paper at printed precision. Yeast, Turmeric, both Adenine studies, Walnut, Fruit, Anton 532, Chen, Flanagan and Lange (tec5 and Timegate) are now Partially reproduced, with the reason shown.
- The Adenine starters calculate the published normalized RMSEP. Reports show it only when it agrees with the saved predictions.
- Naming or retrying a run no longer changes which run a model came from.
- Run comparisons say when settings evidence is incomplete instead of implying the settings match.
- Plots with several responses give each response its own axes and units.
- Reports recheck saved cross-validation scores and the Öland comparison before showing them, and say when evidence is unavailable.
- Held-out results include RPD, defined as the reference sample SD divided by RMSEP.
- Models and results saved with 0.7.8 stay readable after these changes.
- Dependency security: pypdf 7.2.0 or later is required, which fixes CVE-2026-150312 (memory use from a crafted PDF). Sherpa does not open PDFs with it.
- Revoking a project grant stops a read that is already in progress, including while saved evidence is being checked.
- AI connections set up with 0.7.8 keep working. Reconnect to see RPD, cross-validation scores and other new fields.
- AI chat explanations keep response units and study limits, withhold file fingerprints, and say when a question is too long for the model instead of failing silently.
- Diesel density now carries its unit (g/mL) and the provider's group names. Diesel data and projects saved with 0.7.8 still open.

### Added

- Nine publication starters from seven studies, with bundled FTIR, NIR and UV-Vis data: calibration transfer between ATR probes, freezing point and T10 of aviation fuel blends, dissolved organic carbon in streams, phlorotannins in kelp (mid- and near-infrared), fructose in PHBV fermentation, total nitrogen in river water, and beet or cane sugar. Each study page lists our assumptions and the remaining differences.
- **Spectral Space Transformation** (`transfer.sst`) moves spectra from one instrument or probe to another using a few shared samples.
- **Cross-Validated Model Blend** (`diagnostics.blended_cv`) scores a weighted average of two or three regression models. The weights are chosen inside each training fold.
- A bundled starter can name the column that defines its published split. Sherpa checks that repeated samples stay on one side of it.
- The local, Demo and Pro AI connections now have different names. Claude shows the one on your computer as Spectra-Sherpa-Local-MCP, and each server says what it can read.
- Settings → Integrations has three panels: Claude Desktop, Connected apps and Activity. State and actions are separate. Connecting Claude Desktop in one step is the only way to connect, so the ChatGPT plugin and the copy-and-paste setup are gone.
- Activity keeps requests from earlier sessions and deleted projects, and records requests refused because access was revoked or expired.
- A new project no longer starts with a blank sheet. Adding a step or opening a starter creates the first one, and the desktop app reopens the workflow you changed last.
- Claude can list and describe the datasets and Data Portfolios of a connected project: parsing, axes and units, responses, measurement identity, coordinates in their own frames, missing values, exclusions, curation decisions and whether a portfolio still matches its source.
- Sample, lot, wafer, target and measurement names, and grouping values, reach Claude only as codes that are fresh for each connection. You can untick attributes that are not sensitive. My Dataset shows each code. Connections made before 0.7.9 send no attribute values until you connect again.
- Each run reports how many lots, wafers, dies and targets its training and test sets shared, from the assignments it executed.
- Virtual Fab packages can record named physical targets with nominal geometry and die location, sites within a target, repeated acquisitions, and wafer diameter and notch. Version 1 packages read exactly as before.
- A guidance prompt helps Claude guide a scientist to save a Data Portfolio and check the result. Claude cannot create or change one.
- Claude can list the worksheets in a connected project, including ones never run, and read each saved design. The number of runs is shown only when you shared results. Otherwise it is marked as withheld.
- A saved design now says that it is the current design and carries no results. Access levels are named for what Claude can read: methods; project and designs; project, designs and results.
- Connect Claude Desktop in one step from Settings. Sherpa asks for consent, adds one entry to Claude's settings without a password, and shows when Claude has read the project. If setup cannot finish, no access is created and the settings file is left as it was. An existing entry that Sherpa cannot prove is its own is never changed or removed.
- The read-only AI connection lists the models fitted in a run, with their settings and the evaluations that belong to them. A run with more than 32 models lists the first 32, and any other model can be read by its identifier.
- It can read one model's results and compare two models of the same run. It says which has the lower held-out error only when both were scored on the same samples with recorded units, and otherwise says why not.
- The Run page lists each model fitted in a run with its method, preparation and held-out error, and Open model shows model names instead of identifiers. The scores under the title belong to the model named there, whatever the order of steps in the workflow.
- Held-out results after SNV or per-spectrum scaling on each side of a split are now tied to the model they scored.

### Changed

- **Settings → API keys** offers every provider's current models in one editable list, with a button to read the provider's own list. Google Gemini is available for local chat. A local OpenAI-compatible server that you allow needs no key.
- AI chat asks each model for its lightest reasoning setting and leaves room for models that always reason, so that short answers are not cut off.
- **Cross-Validated Calibration Curve** is no longer in the step library. Choose the fold design on **Regression Evaluator** instead. Saved workflows that use the step still open and run.
- The Linux application is built for Ubuntu 22.04. The 0.7.8 AppImage needed a newer system library and did not start there.
- The dataset list sits above the plots on My Dataset.
- The read-only AI connection reports each run's source digest and separates provider validation and quarantine samples from other exclusions. Assistants set up with v0.7.8 keep working and receive the earlier fields.

## [0.7.8] - 2026-12-16

### Added

- Explore recorded material, batch, step, tool and time groups in a native
  selection matrix during ZIP import and on My Dataset. Save selected rows with
  aligned spectra, targets and sample metadata; preserve specimen authority.
- Prepare a single measurement step with separate reference values using
  `spectra-sherpa prepare-measurements`. Exact measurement-ID joins preserve
  response units and explicitly map the chosen experimental unit to
  `specimen_id` for the existing grouped-validation guards. The portable dataset
  imports into the Workbench; this preparation does not qualify a measurement
  method or establish independent predictive performance.

- `desktop-installer-rehearsal.yml` installs, launches and uninstalls the unsigned macOS DMG and the Ubuntu AppImage, checks bundle symlinks and the macOS icon, and measures the eight wheel profiles on macOS. A signed and notarized macOS install runs on `desktop-rehearsal/signed/**` branches after environment approval. It never tags or publishes.
- Rehearse the signed and notarized macOS installer from a branch with `macos_rehearsal=true`, without a tag or release. The macOS release build now runs on `macos-26`.
- On Windows, the ChatGPT project plugin installer runs only the Codex CLI inside the Microsoft Store package. It no longer falls back to a `codex.exe` found on `PATH`.
- The macOS app now carries the Spectra Scientific / Spectra Sherpa logo as its icon instead of Electron's default. `desktop/create_macos_icon.py` rebuilds it from `frontend/public/logo.png`.
- Express more published chemometric protocols directly as workflows:
  - **Resample to Even Grid** (`preprocess.resample_grid`) puts spectra on an
    evenly spaced grid in any axis unit, so derivatives work on instruments
    with uneven wavelength spacing.
  - **Band Area** (`selection.band_area`) integrates fixed windows, optionally
    above a straight baseline between the window edges.
  - **Calibrate per Group** (`model.group_calibration`) fits one linear, PLS or
    PCR model per laboratory, instrument or batch and predicts each sample
    with its own group's model.
  - **Metadata Covariates** (`data.metadata_features`) turns numeric sample
    metadata into features, with powers and interactions.
  - **Weighted Band Summary** (`selection.weighted_band_summary`) gives
    weighted reflectivity, transmissivity and absorptivity over bands.
  - **Cross-Validated Calibration Curve** (`diagnostics.calibration_cv`)
    refits MSC, EMSC and other preprocessing inside every fold, and offers
    contiguous, venetian-blind, repeated random, leave-one-out and grouped
    folds with a fixed, minimum or one-standard-error LV choice.
  - Train/Test Split gains **Stratified by response range**
    (`stratified_quantile`) for continuous responses.

### Changed

- Corrected Raman dataset credits and source references. The Anton 532
  report distinguishes agreement within ±0.03 from rounding to the paper's
  printed precision (±0.005). Failed MSC fits no longer count as successful.
- The workbench uses one sidebar for pages, sections and retained views, on
  the web and in the desktop app, which no longer adds a native menu bar.
- Project, Data, Workflow and Runs show the active data and the next action.
  Runs keeps development, held-out evaluation and application evidence distinct.
- Report separates drafting from export and keeps the generated report while
  switching between them.

- Analysis starters whose bundled example is server-local (built-in prepared
  data, synthetic or scikit-learn references) now launch with their example on
  Demo and Pro, the same imports Data -> Example datasets already allows there.
  Provider examples (Eigenvector) remain unavailable on hosted sites.
- Pro qualifies ten more starters, each proven by a managed end-to-end run on
  its bundled example: the Öland PCA starter and the Aw, beech, Chen, coffee,
  Flanagan, homemade-soil, Kusumiyati, Peng and Samadi publication starters.
- The New Analysis starter catalog is the same on every site. On Pro, a
  starter whose operations are not yet qualified for managed projects is
  listed there as pending qualification with the reason, and cannot be opened
  or launched. Analysis Starters and MCP template listing still show only
  starters that can be launched on the site.
- Pro now qualifies the same runnable starters as Demo: 58 of the 61 ready
  starters, including all 30 publication starters. The in-memory nodes they
  use are admitted for managed projects. The three starters that need
  `output.export` (full-data egress) stay pending qualification on Pro.
- The EMSC Reference Correction starter takes the mean of its explicit
  reference input. With the single reference spectrum it expects, the result
  is identical, and managed projects accept it.
- Clearer reference dataset names (instrument, technique and SNR spelled out)
  and plain-language descriptions in place of internal review wording.
- The documentation is reorganized into Get started, User guide, Methods,
  Templates, Reference, Releases and Developers, each with an overview page.
  New pages cover upgrading from 0.6 to 0.7, the 0.7.8 release, and every
  `spectra-sherpa` command, option and environment variable. Every page is
  now reachable from the navigation.
- The code execution boundary describes opt-in custom nodes, and Current
  capabilities describes 0.7.8.

### Removed

- The UVSpectra10 OES reference dataset is withdrawn from the reference
  catalog and from the PCA, preprocessing and OES monitoring starters. A saved
  reference to `oes:uvspectra10` fails with the existing unknown-dataset error.
  Eigenvector `metal_etch_oes` remains the bundled OES example.

### Fixed

- Shorter bundled filenames prevent long Windows installation paths from
  blocking example launches. An unreadable dataset no longer blocks other starters.
- Workflow explanations can use permitted steps without exposing private folder paths.
- Metadata Covariates excludes responses and evaluation assignments. Weighted
  Band Summary requires unique sample IDs in matching order. Grouped validation
  and per-group calibration reject missing or invalid group identities.
- Updated frontend and desktop dependency locks to use patched semver versions.
- Saved PLS screening limits tolerate only platform floating-point roundoff
  during replay. Retained limits and predictions stay unchanged; materially
  inconsistent diagnostic state still refuses application.

- A Runs link to a specific run (`/runs/<id>`) opens Inspect at once instead of waiting for the project's run and model lists.
- The Anton 532 replay summary names its analytes (Glucose, Sodium acetate, Magnesium sulfate) instead of the publisher's column keys, which stay as tooltips.
- The node library lists the Anton 532 publisher-fold replay under Validation & Diagnostics instead of Feature Selection & Design.
- The Spectra Scientific Synthetic Benchmark starter runs. Its component
  library (`Library_atmospheric-9`) held molar absorption coefficients from a
  different HITRAN binning than the mixtures, so Compare vs. Library refused
  absorbance against L mol^-1 cm^-1, and the library's methane, carbon
  monoxide and nitrogen dioxide shapes did not match the mixtures. The library
  is now pure-component absorbance on the mixture grid, built from the
  mixtures' own pure spectra at each species' benchmark maximum (1000 ppm for
  ammonia, ozone and nitric oxide), 10 cm, 293 K and 1 atm, by
  `scripts/build_atmospheric_benchmark_library.py`. Every mixture is the
  concentration-weighted sum of library rows plus the recipe's 0.001 AU noise.
- Hosted held-out calibration recognises the specimens of bundled supervised
  reference datasets. Each dataset's curated specimen columns are recorded in
  `specimen_identity.json`, bound to the exact bundled file. Hosted
  preparation uses them in memory only; imported files and local workflows
  are unchanged. 22 bundles run directly (the hosted
  Kennard-Stone/DUPLEX/SPXY work limit is raised from 50 M to 500 M so the
  largest fit). 23 with repeated spectra per specimen ask for a grouped split.
  6 whose specimen structure is not recorded are refused with that reason.
- A refused hosted calibration now says why (no specimen identity, repeated
  specimens needing a grouped split, the specific independence rule, sample or
  work limits) instead of one generic message.
- The Öland reproduction starter runs on the bundled Öland dataset chosen in
  My Dataset, and a refusal names what differs.
- A reproduction run never reports more than its claim: a full Öland match
  reads "Partly reproduced", as the claim does, including in MCP results.
- The guided PLS calibration refuses data with several spectra per specimen
  when it is started, not after the development run, and says to use
  Cross-Validated Calibration Curve with group folds instead. It no longer
  points to a grouped split it cannot run.
- Runs of Cross-Validated Calibration Curve show their selected latent
  variables, RMSECV, Q² and fold design in the run Summary.
- Component choice reads as one sentence ("5-fold cross-validation.") and
  missing units read "units not recorded" everywhere.
- My Dataset shows its loading state while a dataset loads, and the Data
  Story no longer waits indefinitely when the tab is in the background.
- An example dataset added to My Dataset is unticked at once, so a reload does
  not offer to add it again.
- Publisher split bookkeeping columns (`source_partition`, `provider_phase`)
  are no longer offered as analysis targets.
- Every node in the workflow builder shows its category icon instead of a
  placeholder, and the top bar keeps the project name readable at mid widths.

### Read-only local MCP

- Install `spectra-sherpa[mcp]` and run `spectra-sherpa mcp` to let an AI client
  of your choice inspect one Workbench project. Create the connection in the
  Workbench; it is bound to one project, expires, can be revoked, and its calls
  are listed for review.
- The connection reads datasets, workflows, retained runs, diagnostics and
  comparisons. It never saves, runs, exports or applies anything: you build and
  run analyses in the Workbench or the SDK, and your AI inspects the results.
- Project summaries and retained results are shared only when you enable them
  for that connection. Per-data-type AI sharing rules still apply. In local mode,
  confirming the connection is the consent for its reads, so network egress does
  not have to be enabled globally.
- A refused call says why and where you can act instead (for example, "create a
  new connection in the Workbench").

### Custom nodes

- Turn your own Python function into a workflow node with one decorator,
  `@custom_node` from `spectra_sherpa.sdk.custom`. Put it in a subfolder of your
  My nodes folder, or share it as a package with a `spectra_sherpa.custom_nodes`
  entry point, then turn on custom nodes in Settings and restart.
- Custom nodes run in local Workbench only. They keep every sample, feature,
  axis and unit unless declared otherwise, and these defaults are checked on
  every run. Fitted nodes and nodes that read reference values or groups are not
  available yet.
- `spectra-sherpa nodes check <folder>` validates a source and runs each node on
  a bundled example dataset. Each output records the source, its file digest and
  the node's execution-contract digest.
- `make node-scaffold NAME=...` now runs without prompts and generates a
  first-party node with the current execution contract and qualification tests.
  See [Custom Nodes](docs/developers/custom-nodes.md).

### Procedures and templates

- A template is the single definition of its procedure. `pls_calibration`
  declares which parameters a guided journey may change; anything else is
  refused.
- Hosts that run a template as a guided journey show a Guided label on it. Local
  installs show no label.

### AI light and reports

- The top bar shows where AI runs: Local (on this computer), Hosted (data you
  share is sent to the provider) or Off.
- Results and report exports of a model applied to new data state that the
  predictions are prediction-only: held-out accuracy does not apply, and no
  instrument-transfer correction was made.
- Saved workflows keep exact registered dataset references and retained output
  scopes; compact layouts no longer clip reports or navigation.

### Requirements

- Python 3.11.5 through 3.12.x (`>=3.11.5,<3.13`).

### Known issues

- Walnut moisture (Peng, Dryad doi:10.5061/dryad.xksn02vfp) identifies samples as `source-averaged-column-N`, the column of the provider's workbook each averaged spectrum came from. Kernel labels need the provider's workbook, which could not be retrieved for this release. Results and the Peng reproduction are unaffected.

## [0.6.4] - 2026-11-01

Changes for `0.6.4` are listed below. Source version and date alone do not
establish publication or qualification; release receipts identify the exact
source revision and artifact hashes. Desktop packaging remains paused until
separately authorized.

### Reopened outlier review and baseline comparison

- Reopened T²/Q plots and tables load exact retained observation references,
  restoring workflow exclusion controls without using labels as identities.
  The retained companion is loaded even when the node declares non-default
  output ports; exclusions can be restored from the rerun diagnostic table.
- Registered-source run comparison follows a retained penalized baseline before
  the split back to its verified catalog source. Counts, units and metrics remain
  available; changed split membership still prevents a paired-population verdict.
  Curated runs verify the full retained catalog source and reproduce its exact
  workflow exclusions before binding the admitted split rows.

### Penalized-baseline automatic validation

- ALS, arPLS and airPLS baseline correction is now admitted as qualified
  sample-local preprocessing for automatic component CV. Iteration-limit warnings
  remain visible; no fixed-component fallback replaces an unavailable curve.
- Exact prior model/profile identities remain inspectable and existing fitted
  states remain applicable through reviewed directional readers. No historical
  fits or receipts are upgraded. The general safe-list refactor remains deferred.

### Catalog observation identity and review labels

- New Wine, Iris and Breast Cancer catalog imports carry typed observation IDs
  separately from readable sample labels. These IDs identify source rows; they
  do not establish independent specimens. Existing files, models and receipts
  are not rewritten. The table revision in each ID hashes canonical values,
  so it does not change with pandas or NumPy float formatting.
- Duplicating a sheet whose saved data selection is no longer available still
  fails closed, now with a message explaining how to reselect its data.
- New PCA/PLS review receipts can retain display labels while selections and
  requests continue to use full typed IDs. Older receipts fall back to their
  recorded IDs. The PLS-DA diagnostic correction also uses typed IDs rather than
  display labels.
- Application of affected existing models uses exact reviewed predecessor
  compatibility; unrecognized contracts remain refused.
  Supported older campaign profiles remain view-only, subject to retained
  evidence checks. New rounds require a new campaign under the current profile.

### Managed preprocessing and source custody

- Managed profile 9 adds Rubberband, Cosmic Ray Removal, Clip Feature Range
  and Clip Floor to validation, full refit and canonical application. These
  samplewise operations do not learn cohort state. Ordinary legacy Load & Apply
  replay is a separate support boundary; wavelength selectors are not promoted.
- Saved native-target selection verifies original registered source custody
  before binding its selected sample-table response. Native and table values
  must agree; original source identities are preserved. This does not admit
  curated subsets to the SDK without their own source-to-subset authority.
- Duplicating a revision-backed workflow creates a fresh selection revision for
  the new sheet after current source/project/view checks. Original receipts
  remain unchanged; an unbound source does not acquire invented custody.


### Staging GUI corrections

- Product labels follow the glossary: panels say workflow (not DAG) and model
  (not artifact), the node picker is the Node catalog, and the Python export is
  Workflow Python (.py). Managed-candidate sheets show Campaign candidate.
  Behavior and identifiers are unchanged.
- Local OSS fitted models can become applications without a formal promotion review.
  Technically ready imports open in Deploy; existing managed review remains unchanged.
- Manual-search model packages retain the explicit conclusion checkpoint separately
  from the original round settlement, supporting normal download, workflow import
  and model review. Existing package formats remain readable.
- Data comparison previews use signal labels rather than legacy sample-coordinate
  titles, preserving declared quantities, unit deduplication and compatibility checks.
- Signing in through a saved Optimize link waits for its add-on route and linked
  project to be ready, preserving the saved URL without a page reload. Unknown
  routes and inaccessible projects keep their normal refusals. Add-on import and
  registration have a 30-second deadline; a timed-out add-on cannot contribute later.
- Evaluator confusion tables and CSV exports show reference-class row names
  alongside prediction-class columns. Generic display axes use the declared
  confusion presentation; explicit axes, counts and retained records are unchanged.
- Runs Compare groups retained evidence into collapsible Summary, Results and
  Validation sections. Consistent numbered run headings align qualified metrics
  within calibration, training CV and held-out roles; workflow settings and raw
  node-specific measures remain inspectable. Summary starts expanded so population
  verification and scientific limitations stay visible alongside the results.
- Managed optimization verification reuses installed-package versions and frozen
  registry profiles without relaxing runtime-version or scientific contract checks.

- Starter proposes editable Data — Model — Purpose — Version project names.
  Suggested reference data and analysis templates now wait for explicit user
  actions instead of briefly opening and automatically advancing pages. Returning
  to Import preserves edits; the Workflow handoff retains the exact selection.
- My Dataset exposes native synthetic-FTIR concentration responses as a complete
  typed sample table, with recorded units and missing-value handling. Inspection
  uses the source's canonical stage for trial admission, without changing grants
  or scientific records.
- Workflow plot selections can exclude or partially restore observations at
  Load Data before every branch, with an inspectable Exclusion State map and
  Restore all action. Supported overlays apply the current fit to excluded
  observations without adding them to fitting or validation; unsupported
  overlays are explicit. Advisor and Guidance use bounded workflow counts.
  Editable workflow and active-result exports preserve their respective scope;
  executable Python/notebook export refuses source curation it cannot replay.
- Restore shared Color by and Symbol by controls for aligned sample metadata,
  classes and categorical responses without requiring display labels to be IDs.
  Filter Data View adds an exact input/result sample map and honors its Rows
  control; anonymous T²/Q labels distinguish result rows from source identities.
- Data source subtabs lead to My Dataset before Workflow. Synthesis Guide and
  Upload Load share the page header; reference previews align with the catalog
  and show their selected dataset title once in the context strip.
- Library keeps Guide in the header, Database beside the source selector and
  the filtered entry count in the subtitle.
- Source subtitles show the same dataset names used for saving. Multi-well
  reports configured wells in the subtitle and offers Save only after edits.
- Runs shares empty-state and action styling across its subtabs. Models separates
  local history, saved evidence and imported models into consistent collapsible
  sections without changing model actions or scientific evidence.
- Inspect opens the exact produced model under Models, where promotion is
  reviewed. Run navigation shares the Export header row; Summary, Results and
  Validation expand independently. Compact PCA context uses fitted-sample
  wording without empty pretreatment or held-out boilerplate; real limitations
  and retained metrics remain available.
- Scientific tables share declared feature/component/class headings with plots;
  peak-feature units and regression response units remain visible in tables and
  exports. Short reports omit fitted-state aliases and use scientific axis roles.
- Dataset inclusion and Analysis Starters preserve the selected dataset view and
  verified current-row identities, independently of editable display labels.
- New PCA starters perform role-appropriate scaling inside PCA, including each
  component-validation fold. Existing workflows are not rewritten; unsafe
  upstream fitted preprocessing still refuses automatic reconstruction CV.
- The preprocessing starter materializes source sample inclusion through the
  canonical Filter before baseline correction, smoothing and normalization.
  Empty active populations and unresolved variable exclusions still refuse.
- Intentional private-output omissions no longer appear as missing durable
  scientific evidence. Preview figures summarize population counts without
  printing row-identity arrays; full evidence and actionable warnings remain.

- Storage recovery moves from Dashboard to Settings; existing Dashboard Storage
  bookmarks redirect to the new subtab without reclaiming files automatically.
- Multi-well planning and measured-sample previews support 6-, 12-, 24-, 48-,
  96-, 384- and 1536-well formats from one registry. Plate maps pan in both
  directions with fixed-size text and persistent row/column headers. Saved
  plans retain their own format; legacy tables without a format remain 96-well.
- Plate-format changes validate retained acquisition matches as well as planned
  wells. Conflicts are separate from publishable measured-sample changes;
  malformed coordinates remain repairable and stale preferences cannot prevent
  opening a new plan or Settings.
- Data Story counts labelled feature axes correctly and retains parsed
  synthesis origin and recipe settings, distinct from laboratory acquisition.

- Dependency security: require nbconvert7.17.2 or later in the HITRAN extra,
  including pip upgrades; update the paused desktop shell's Electron dependency
  to44.9.1. No notebook stack is added to base installs; packaging remains paused.
- Patch Happy DOM to21.0.4 and the desktop downloader's Undici to7.30.1.
  CI and publication audit full frontend and desktop locks, including test and
  optional tooling; scanner errors and missing locks fail rather than skip.
- Batch preflight keeps internal HTTP and invalid-input exception details in
  server logs and returns recovery advice without interrupting other pairs.
  Legacy-model refusals retain the canonical exploratory-use warning.
- Advisor dataset descriptions include the recorded instrument and parsed
  acquisition settings, distinct from processing history. Mixed settings and
  bounded source-lineage/timestamp summaries remain explicit.
- Dependency security: require pypdf 6.21.4 or later in both pip and Poetry
  installations. Dependency audit policy remains a separate release gate.
- Quick Plot and Detailed View share declared scientific plots and controls,
  including PCA summaries, component-selection evidence and matrix slices.
  Saving a successful trial updates the workflow through normal retained node
  execution; changed workbooks and unrelated tabs cannot execute that trial.
- Same-account token renewal preserves workspace state. Logout and account
  changes still clear it, including across browser tabs.

- Concentration curve editors show the current sample-index range (0–49 for
  50 samples), without changing normalized curve shapes or saved recipes.
- NIST Quant IR reconciliation validates rounded steps and consistently aligned
  or one-sample-lagged checkpoints at recorded precision. Acetone and benzene
  variants no longer fail solely because a redundant rounded step accumulates
  drift. Original declarations and the versioned decision remain in provenance;
  ordinary JCAMP imports remain strict.

- Data Story retains verified complete-source facts across Data-page navigation,
  but invalidates them on account/session, project, or source-inventory changes.
  Reference imports select their dataset only after admission completes, avoiding
  premature Demo file-list requests before the dataset grant exists.

- Blank projects can be created before selecting data in every deployment
  profile, including Demo. Hosted goal planning offers “Choose data later”;
  upload restrictions, quotas and scientific execution admission are unchanged.

- Prepare Export defaults to plain CSV; portable CSV remains an explicit
  round-trip option. Format changes update the filename and require freshly
  prepared bytes; JDX exports all input spectra as a ZIP.
- Guidance preserves project/workflow context, opens the intended Data tab,
  never auto-submits imports, and refuses stale or unavailable action contexts.
- Concurrent experiment reads share a request. Expected cancellation no longer
  produces a background-network alert; interrupted workbook loads remain
  visible with a retry action rather than masquerading as empty sheets.
- Autosave refusals expose the actionable error while keeping the local draft.

### Cohesion and scientific evidence

- Identity and units: typed sample IDs remain separate from editable labels.
  Curation, split populations, target units and retained scientific presentation
  use shared authorities rather than consumer-specific inference.
- Visual consistency: semantic design tokens and a shared plot theme cover
  screen, downloads and reports. Categorical plots honor accessibility
  preferences; legacy server figures retain explicit scientific colors where
  their color roles were not recorded.
- Browser qualification: deterministic Iris and synthetic spectral/regression
  journeys independently check tables, plots, inclusion, persistence and
  exports. Provider datasets remain in a separate authorized qualification lane.
- Generated contracts: public API transport types, node reference tables and
  help destinations derive from the OSS authorities. The extension host contract
  is shared without publishing proprietary routes or implementations.
- Reproducible governance: the authority map links owners to enforcing checks;
  deterministic evidence generation retains implementation digests alongside
  semantic tests. Paired publication requires explicit reconciliation of
  independently changed public files.
- Scoped workspace state: request ownership separates current selections from
  retained run evidence. Read cancellation does not imply cancellation of an
  accepted server write; writes refresh inventories without restoring old
  selections.

### Fixes pending release qualification

- Prepare Export's JDX choice downloads a ZIP with one JCAMP-DX file per
  processed input spectrum and a row/identity manifest, including for a
  single spectrum. Values, measured axes and units remain node-owned; the
  workbench and generated scripts materialize the same digest-verified bytes.
- Prepare Export keeps the filename extension aligned when changing CSV,
  JSON or JDX (ZIP) format in the Inspector or trial editor. Downloads of a retained
  artifact are blocked when its filename or format differs from current
  settings, with an instruction to rerun the node. Serialization remains in
  the canonical workflow node.
- Dashboard Starter can use the configured local BYO chat endpoint, with the
  same validated analysis/dataset choices and rule-based fallback as hosted
  planning. Hosted planning no longer depends on the ambient Guidance switch.
- Local and hosted Data Story share a bounded projection of parsed source
  facts, including recorded acquisition settings, member variation and missing
  fields. Guidance's Data-to-Workflow action reuses the dataset handoff and
  Analysis Starter instead of navigating to a blank sheet.
- Data links honor their explicit project before restoring the linked dataset,
  including after reopening. A remembered different project no longer leaves
  My Dataset empty; invalid or unavailable project links report a refusal.
- Direct PLS starter requests without selected target authority are refused
  before managed-candidate persistence, rather than failing with a server error
  or leaving partial records (OSS #123 / monorepo #1336).
- Switching sheets during an accepted run no longer labels transport detachment
  as a failed computation. Synthesis saves retain their captured recipe through
  form edits and report partial or unknown acknowledgements explicitly.
- New PCA/PLS sample reviews and explanations require typed `sample_id` values;
  display labels are not identities. Existing review evidence remains readable,
  and historical exclusions remain restorable.
- Schema-only additions to diagnostic packets preserve existing Advisor
  conversation context without treating changed scientific facts as equivalent.

### Added

- A **Starter** tab, first on the Dashboard and opened automatically on first
  sign-in, turns a goal written in your own words into a plan: the kind of
  analysis, an available starter workflow, a compatible dataset to begin with
  (with the reason it was chosen) and the steps to follow. **Ready to Start**
  creates the project; the tab then tracks the plan as a checklist whose steps
  tick themselves off from observed progress (only completed runs count; a
  failed run offers recovery). Steps the app cannot observe, such as reviewing
  results, are marked done by the user. The planned starter template follows
  the user's data to the Workflow template picker. See
  [Start from a goal](docs/onboarding/starter.md).
- Projects record the goal and its Starter plan (`goal`, `goal_plan`). Both are
  part of the project API, project versions and project export and import.
- Deployments can register a model-backed goal classifier
  (`spectra_sherpa.app.contracts.starter_planning`). It may only choose among
  the offered analyses and datasets, and it reads the goal only with the
  user's `allow_llm_chat` consent.

### Upgrade notes

- Scientific presentation now uses explicit sample/response bindings. Renaming
  display labels preserves retained observation IDs and exclusions; malformed
  declared IDs and shuffled response datasets are refused. Legacy anonymous
  arrays remain positional, not identity-verified.
- My Dataset, starter admission and split execution share specimen-independence
  checks. Incomplete declared specimen IDs are now refused for supervised
  validation; correct the source metadata instead of silently dropping that
  identity column. Existing fitted-state schemas are unchanged.
- The database migration `n3o5p7q9r661` adds the nullable `project.goal` and
  `project.goal_plan` columns. Existing projects are unchanged.

## [0.6.3] - 2026-10-16

### Added

- Public CI runs the backend tests (default and PostgreSQL profiles) and the
  desktop shell tests on Linux, macOS and Windows for every pull request, every
  push to `main` and once a week.
- A saved-model compatibility check fits models with each reviewed earlier
  release, then applies them with the new code, and also fits and applies
  models with the new code alone. A model that stops applying fails the check
  unless the break is a recorded decision.

### Changed

- 0.6.1 and 0.6.2 were not tagged or uploaded to PyPI. 0.6.3 is the first
  tagged release since 0.6.0 and contains the 0.6.1 and 0.6.2 changes. It adds
  no application features beyond them.

### Dependencies

- Runtime ranges widen for FastAPI (`<0.144`), Starlette (`<1.8`), Uvicorn
  (`<0.55`) and asyncpg (`<0.33`); the lock moves to SQLAlchemy 2.1, Alembic
  1.20 and Pydantic 2.14 among other patch and minor updates (public #109).
- Frontend patch and minor updates, including KaTeX 0.19, Vue 3.5.43 and
  TanStack Vue Query 5.104 (public #100).
- The desktop build requires PyInstaller 6.22.3 or later (public #102).
- CI uses the v7 checkout, setup-python and setup-node actions (public #108).

## [0.6.2] - 2026-10-15

### Added

- Linked PCA and PLS diagnostic workbenches for reviewing components, samples,
  loadings, fitted-variable contributions, exclusions and restored results.
- Executed validation-design and component-selection evidence. Regression and
  classification use their own performance measures; unavailable cross-validation
  is stated instead of being replaced by a calibration-only ranking.
- Model-bound applicability evidence for single and batch predictions, reference-
  value quality context, and reproducible PLS-DA response-permutation evidence.
- A project-level saved-model comparison and a separate external-qualification
  dossier. Unsupported or incomparable metrics remain unavailable rather than
  being treated as zero or as independent confirmation.
- Cited Sherpa Advisor explanations of retained diagnostic evidence on managed
  deployments; local OSS retains the numerical workbench without a managed
  Advisor entitlement.

### Changed

- The `sherpaAgenticTools` capability is now `sherpaWorkflowGenerationRun`,
  joined by `sherpaCampaignGeneration`.

### Fixed

- Local Batch can apply eligible 0.6.0 PLS-DA, PCA, FastICA, KNN and SIMCA
  artifacts with exact retained feature axes only after an explicit
  exploratory-use acknowledgement. The warning is retained; missing signal identity is never
  silently treated as verified. KNN, SIMCA, PCA and FastICA models that 0.6.0 fitted on
  tabular (non-spectral) data recorded no column identity, so they cannot be
  verified and must be refit.
- Saved PLS-DA comparisons show their target and verified classification
  validation, without borrowing a result from another model in the workflow.
- Frontend unit tests reject unmocked Axios and fetch calls instead of
  contacting a developer's local server.

### Security

- Keep deployment and analysis-readiness exception details in server logs instead of API responses.
- Require Mako 1.4.2 or newer to address Windows template URI traversal.

## [0.6.1] - 2026-10-08

### Fixed

- Workflow editing has an explicit Save action and saves after a brief pause.
  Browser recovery drafts require a restore choice instead of replacing the
  saved graph silently. New nodes are placed clear of the existing graph.
- Invalid workflow preflight preserves displayed results and precedes demo quota
  consumption. Saved-model application admits source-bound response provenance
  emitted by the collection loader, while rejecting foreign or malformed authority.
- Batch hides internal candidate workflows and limits model application choices
  to fitted models, with retained run, component-count and date context.
- Reports disclose saved PLS scaling, deduplicate equivalent metric wrappers,
  omit fixed example values, and avoid rounding near-complete variance to 100%.
  Saved-run code-export limitations are visible. OSC starter text discloses its
  supervised fit and the need for fitting within training folds.
- Runs Inspect no longer requests an unsupported generic Advisor scope. Demo
  navigation hides operator logs from ordinary users; unknown URLs show a not-found
  page. Spectral ordinate labels no longer use the sample-axis title.


- Analysis Starter re-admits the target and grouping saved on Data, including
  source units, without changing existing workflow bindings. Response-table
  titles are no longer offered as extra target columns.
- Class readiness warns when fewer than three distinct validation groups
  represent a class; repeated acquisitions do not inflate this count.
- Saved-run optimization previews and admissions validate the actual training
  folds before execution. Empty stopped campaigns no longer claim retained scores.
- Scientific plots use light backgrounds and contrasting labels. Partial-run
  retention reasons are visible on Results as well as Summary.
- New PLS and PLS-DA calibration starters mean-centre spectra without
  variance scaling; KNN preserves spectral distances without autoscaling,
  and hierarchical clustering uses mean-centring. Feature-table bindings autoscale
  instead, including the bundled Wine example. Supervised scaling is fitted only
  on training rows. Saved workflows keep their recorded settings.
- An empty Deploy application list no longer triggers a demo-blocked legacy
  request. Loading failures preserve the server's explanation.
- Numeric table outputs open as tables. Retained peak records display in
  rows, Quick Plot exposes sample-metadata colour/style controls, and
  outlier plots label flagged samples.
- Reports distinguish RMSEC, RMSECV and RMSEP using retained population
  roles. Run inspection omits internal bookkeeping warnings; range labels
  use compact display precision without changing saved values.

- Saved-run inspection preserves the selected workflow/run context for hosted
  Advisor questions, including navigation and query changes.
- Hosted workflow explanations can retrieve retained results and calculate
  scoped statistics without rerunning the workflow.

## [0.6.0] - 2026-10-05

### Security

- Refreshed the core, optional, build-time, and frontend dependency locks to
  clear the current Python and npm advisory sets while retaining the exact
  SpectroChemPy 0.8.1 scientific-profile pin. Public CI now blocks on both
  all-extras Python findings and full frontend lockfile findings.

### Changed

- Desktop installers include HAPI and HAPI2, their upstream license notices
  and matching source archives. Builds qualify the frozen clients offline; live
  HITRAN requests still require a personal key and explicit network permission.

- SpectraSherpa no longer downloads Eigenvector Research datasets in any
  deployment. The runtime downloader and its `EGRESS_ENABLED` /
  `SPECTRASHERPA_EIGENVECTOR_DOWNLOADS` route are removed, along with the
  loaders' `downloads_enabled` argument. Users obtain the files from
  Eigenvector and place them locally; a registered archive or file is verified
  against its recorded size and SHA-256 before it is admitted.
- The desktop application is local-only: it cannot connect to Spectra
  Scientific hosted services, stores API keys encrypted with an
  OS-protected key, and adds **Application → Delete all local data…**.

- Multi-well experiments now use one complete acquisition-plan aggregate for
  planned samples, mixtures and components, factors, plate assignments, run
  levels, matching rules, and matched acquisitions. Existing DOE content and
  user presets migrate losslessly from the retained `retired_doe_*` namespace;
  rollback refuses after a plan changes rather than discarding newer intent.
  The mutable, experiment-owned `experiment_specimen` catalog is the specimen-
  metadata authority, with stable UUID identity and unique keys within each
  experiment. Acquisition plans retain immutable snapshots and optional typed
  specimen provenance without tracking later catalog edits.
- The default `spectra-sherpa` installation now formally comprises the full
  native Workbench and supported Python SDK. SpectroChemPy, HITRAN, and NIST
  acquisition remain independent opt-in capabilities.
- Workbench, SDK, managed Runner, export, import, and reproduction now share
  the one canonical typed-DAG registry and executor boundary.
- Native Sherpa SIMPLS is the shared PLS and PLS-DA linear-algebra authority;
  fitted artifacts use current, fail-closed serializer identities.

### Added

- Added the complete **Data → Multi-well** authoring and review workspace, a
  user-owned default plate format in Settings, and an explicit measured-sample
  synchronization lifecycle: preview a proposed table and its exact
  differences, then deliberately publish a new immutable version.

- Added native, checksum-qualified import of user-acquired registered reference
  datasets. Provider-hosted source bytes are not bundled or retrieved by
  Sherpa; portable workflow, Python, notebook, and project exports retain exact
  external identities and support explicit file/directory rebinding.
- Campaign Review reproduction can consume the scientist's exact provider-
  acquired registered-reference artifact directly. Sherpa derives campaign
  custody and axis authority from the signed package and qualified projection,
  so Spectra does not need to supply a data-bearing third-party fixture.
- Offline canonical-project inspection, comparison, byte-exact re-export, and
  four distinct evidence outcomes: integrity, publisher authentication,
  validation reproduction, and application reproduction.
- Renderer-neutral canonical plot specifications with the supported default
  Workbench and Python renderer.
- Release, migration, and choose-your-path guidance for local, hosted, and
  Hybrid use.

### Fixed

- SIMCA now uses stable row indices when optional sample-axis labels are absent,
  with the same behavior in interactive and generated-Python execution.
- Corrected legacy Eigenvector target labels: CGL now uses Casein, Glucose,
  Lactate, and Moisture; NIR Shootout now uses Weight, Hardness, and Assay.
  Pre-release CSV materializations are not silently rewritten; re-import the
  provider source to replace one of those files.
- Clarified that `applied_artifact_uids` is a deprecated compatibility mirror
  of `attempted_artifact_uids` and centralized all live assignments so the two
  columns cannot acquire different meanings.

### Removed

- Prototype workflow/capsule readers, schema-1 evidence compatibility,
  arbitrary-estimator SDK validation helpers, retired SDK exports, and
  deprecated import/configuration aliases. Current code never silently
  translates these retired authorities.

### Release Hygiene

- Stable PyPI publication now resolves one exact public tag, builds one
  SHA-256-bound wheel/source-distribution pair without upload authority,
  clean-installs those exact artifacts across Python 3.11/3.12 on Ubuntu,
  macOS, and Windows, and exposes OIDC only to the approval-gated upload job.
  Duplicate versions fail loudly, and the build backend is exactly pinned.

## [0.5.30] - 2026-06-26

### Stable Release

- Marked Spectra Sherpa OSS `0.5.30` as the stable public release, including
  the production/stable package classifier for PyPI metadata.

### Security

- Updated the optional HITRAN/Jupyter lockfile path to `jupyterlab` 4.5.9,
  fixing GHSA-vmhf-c436-hxj4 in the public OSS `poetry.lock` manifest.

### Release Hygiene

- Disabled automatic Dependabot version-update pull requests for the OSS
  Python, frontend, and GitHub Actions surfaces so dependency upgrades are
  handled through intentional compatibility-reviewed releases while GitHub
  Dependabot alerts can remain enabled for visibility.

## [0.5.29] - 2026-06-19

### Fixed

- Fixed workflow state retention so run readiness, Quick Plot outputs, and
  Save-and-Exit parameter edits survive sheet switches, reloads, trial closes,
  and popup detail edits.

## [0.5.28] - 2026-06-19

### Security

- Updated the optional HITRAN/Jupyter lockfile path to `jupyter-server` 2.20.0
  and made the public dependency audit hard-fail on vulnerable direct and
  frontend runtime manifests, with reviewed `pip-audit` suppressions and
  warning-mode coverage for optional all-extras dependency trees.

## [0.5.27] - 2026-06-17

### Added

- Added the public two-tier `spectra_sherpa.sdk` namespaces for data import,
  preprocessing, PCA exploration, and PLS regression, plus SDK-style Python
  workflow export with standalone export still available as an explicit mode.
  PCA and PLS wrappers are import-safe in base installs but require the
  optional `[scp]` extra at execution time.

## [0.5.26] - 2026-06-17

### Release Hygiene

- Published a fresh OSS package from the validated `0.5.25` repair baseline so
  the latest public tag, package metadata, and bundled frontend assets are
  aligned again.

## [0.5.25] - 2026-06-17

### Fixed

- Shipped the frontend binary download fix that copies typed-array response
  slices into fresh `ArrayBuffer` instances before `Blob` creation, preventing
  corrupt `.sherpa` archive downloads in Safari/WebKit-style implementations.

### Security

- Updated optional HITRAN transitive dependencies to patched `bleach` and
  `tornado` releases so users who install `spectra-sherpa[hitran]` receive
  the current advisory fixes.
- Forced the frontend OpenAPI generator toolchain to use patched `js-yaml`
  `4.2.x` without restoring a Redocly package override.

### Release Hygiene

- Split Dependabot OSS Python and frontend maintenance updates into
  patch/minor groups, held broad semver-major update groups for targeted
  migration work, and held Monaco versions that currently fail the runtime
  DOMPurify audit gate.

## [0.5.23] - 2026-06-16

### Release Hygiene

- Updated the standalone and monorepo Dependabot frontend policy to hold
  TypeScript major updates until the OpenAPI generator toolchain supports
  TypeScript 6.

## [0.5.22] - 2026-06-16

### Release Hygiene

- Rebuilt the bundled frontend static assets after the 0.5.21 package version
  bump so the committed bundle matches the public frontend source.

## [0.5.21] - 2026-06-16

### Release Hygiene

- Synchronized the public OSS test helper formatting with merged monorepo main
  so the public export matches the post-merge source tree.

## [0.5.20] - 2026-06-16

### Security

- Updated FastAPI, Starlette, and cryptography to patched ranges so the OSS
  dependency scan no longer relies on the previous Starlette Host-header
  mitigation exception.

## [0.5.19] - 2026-06-10

### Data Import

- Added a lightweight CSV import inspector for staged uploads that reports
  detected column roles, likely CSV layout, axis metadata, target candidates,
  confidence, and warnings before files are committed to My Dataset.
- Changed Upload CSV shape handling to default to auto-detect while keeping
  explicit Spectra / ordered-variable and Feature-table choices available as
  prepared-data metadata overrides.
- Recognized unit-only CSV axis headers such as `cm-1`, `cm^-1`, `cm⁻¹`,
  `nm`, and `ppm`, including files with a UTF-8 byte-order mark.

## [0.5.18] - 2026-06-08

### Documentation

- Clarified the distinction between `SherpaDataset` as the runtime and SDK data
  object and `SpectralDataset` as the semantic workflow-port contract for
  spectroscopy matrices.
- Expanded the custom plugin-node authoring guide with a step-by-step local
  plugin layout, SDK examples, tests, data-contract guidance, export notes, and
  review checklist.
- Improved the README description of My Dataset as the reusable workspace for
  imported files, reference/example data, pure-spectrum libraries, and
  synthesized FTIR time series.

## [0.5.17] - 2026-06-08

### Release Hygiene

- Excluded Vue single-file components from the OSS JavaScript/TypeScript
  CodeQL analyzer because CodeQL 2.25.6 reports false status-page syntax
  diagnostics on generated `*.vue.ts` work files. Frontend SFCs remain covered
  by `vue-tsc`, production build, and npm audit gates; CodeQL continues to scan
  the plain TypeScript frontend source.

## [0.5.16] - 2026-06-08

### Release Hygiene

- Split OSS CodeQL configuration by analyzer language so JavaScript/TypeScript,
  Python, and GitHub Actions scans each receive only their intended source
  paths. This keeps the public security gate from reporting parser diagnostics
  on files outside the analyzer's scope.

## [0.5.15] - 2026-06-08

### Release Hygiene

- Adjusted the OSS CodeQL advanced-setup path scopes to use directories only,
  avoiding Python extractor failures while preserving the generated-static
  JavaScript/TypeScript exclusions introduced in 0.5.14.

## [0.5.14] - 2026-06-08

### Release Hygiene

- Added an explicit OSS CodeQL advanced-setup workflow so public scans use the
  checked-in CodeQL configuration instead of GitHub's opaque default setup.
- Narrowed CodeQL's JavaScript/TypeScript surface to source, workflow, and
  frontend configuration files while excluding generated static bundles,
  vendored browser assets, tests, and dependency folders.

## [0.5.13] - 2026-06-08

### Packaging

- Restored the root `LICENSE` file to canonical AGPLv3 text so GitHub can
  recognize the public OSS repository license instead of reporting it as
  `NOASSERTION`/Other. Project-specific copyright, notice, and disclaimer text
  remain in `README.md`, `NOTICE.md`, and `DISCLAIMER`.

## [0.5.12] - 2026-06-08

### Security

- Made the OSS CodeQL policy explicit for SpectraSherpa's product model:
  default CodeQL scanning remains enabled, while the generic Python
  `py/path-injection` query is excluded because local/desktop SpectraSherpa
  intentionally accepts user-selected local files and multi-user API paths are
  separately contained under `DATA_DIR` with regression coverage.
- Removed ineffective inline CodeQL suppression markers from source so the
  security posture is controlled by the repository CodeQL configuration rather
  than comments that GitHub did not honor in default code scanning.
- Kept public OSS CI warning-mode mypy from surfacing as a failed GitHub
  annotation while the DAG-node type ratchet remains non-blocking.

## [0.5.11] - 2026-06-08

### Security

- Attempted to move remaining intentional local-file CodeQL suppressions to
  in-source comments for validated local spectroscopy file readers, builder
  import paths, batch folder discovery, and synthetic NPZ metadata replacement;
  v0.5.12 replaces this with an explicit CodeQL query policy after GitHub
  default code scanning continued to report the generic path-injection rule.
- Switched the API-key cache lookup digest to the cryptography HMAC primitive
  so the high-entropy API-key cache no longer triggers weak password-hashing
  findings in public CodeQL.

## [0.5.10] - 2026-06-08

### Security

- Removed persistent browser storage for API-key fallback credentials. Local
  and hybrid OSS sessions now keep the compatibility API key in runtime memory
  only, and stale `localStorage.api_key` entries are cleared when encountered.
- Switched API-key cache digests to keyed BLAKE2b so the high-entropy token
  lookup cache no longer resembles password hashing to CodeQL.
- Reworked prepared-data sidecar path normalization to avoid constructing
  filesystem paths from sidecar identifiers before hashing them.
- Tightened remaining builder and JSON-signature reader path handling so broad
  public CodeQL scans no longer report current path-injection findings.

## [0.5.9] - 2026-06-08

### Security

- Added the public CodeQL default-setup configuration so the OSS repository
  scans source files only and ignores tests, e2e fixtures, generated frontend
  bundles, and dependency directories.
- Consolidated frontend API-key storage behind a single audited helper and
  documented the local/hybrid compatibility boundary that still requires API
  key fallback credentials.
- Reworked metadata sidecar filenames to use deterministic SHA-256 identifiers
  instead of user-derived path/name segments, reducing path-taint noise and
  avoiding leakage of local filenames in sidecar paths.
- Switched API-key cache digests away from raw SHA-256 and tightened the BYO
  chat endpoint validator so outbound validation requests use only
  canonicalized, SSRF-checked URLs.
- Added precise CodeQL suppression comments at intentional local-file and BYO
  endpoint boundaries that remain protected by runtime containment or DNS/IP
  validation checks.

## [0.5.8] - 2026-06-08

### Security

- Added stable `.sherpa` archive inspect/validate `error_details` codes while
  preserving the existing public `errors` message list for compatibility. Raw
  parser exception text is no longer part of either API response shape.
- Added regression coverage asserting malformed `.sherpa` archives do not
  expose JSON parser line/column/detail text in response bodies.
- Added Dependabot grouping for OSS Python, frontend, and GitHub Actions
  updates so dependency security maintenance arrives as reviewable batches
  instead of many independent late-release PRs.

## [0.5.7] - 2026-06-08

### Security

- Removed the remaining exception-derived `.sherpa` validation response
  fragments so archive inspect/validate endpoints expose only stable public
  error text.
- Documented the trusted-local versus multi-user path-validation split inline
  for CodeQL, keeping local OSS file selection flexible while preserving
  `DATA_DIR` containment in multi-user deployments.

## [0.5.6] - 2026-06-08

### Security

- Tightened server-side path resolution for protected file readers so API-facing
  CSV, JCAMP-DX, synthetic NPZ metadata, and batch-prediction folder paths are
  resolved under `DATA_DIR` before strict filesystem access in multi-user
  deployments. Trusted local/OSS file workflows still support user-selected
  files outside `DATA_DIR`.
- Sanitized `.sherpa` archive inspection/validation at the service layer so raw
  JSON parser and ZIP parser exception details are not carried into HTTP
  inspect/validate responses before the route-level public-report sanitizer.
- Reaffirmed the Starlette Host-header advisory mitigation: SpectraSherpa keeps
  `TrustedHostMiddleware` active while FastAPI remains on the Starlette 0.49.x
  compatibility line, which is still below the advisory's patched 1.x release
  line.

## [0.5.5] - 2026-06-08

### Security

- Cleared the public OSS Bandit security scan by validating Eigenvector
  runtime-download URLs against the fixed HTTPS Eigenvector host allowlist and
  documenting that the default trusted-host list is an HTTP middleware allowlist,
  not a network bind address.

## [0.5.4] - 2026-06-08

### Added

- Added a beta `.sherpa` portable project object with a verifiable
  `sherpa-object.json` manifest, SHA-256 payload inventory, offline
  inspect/validate helpers, API export/import endpoints, and CLI wrappers.
  Imported `.sherpa` objects now recreate workflow sheets with nodes, edges,
  and project data-source links instead of storing only a passive snapshot.

### Security

- Sanitized public `.sherpa` inspect/validate API error payloads so archive
  parser details are not reflected to external users.
- Added a malformed-Host regression test for the Starlette Host-header advisory
  mitigation and kept the FastAPI-compatible Starlette pin documented until
  FastAPI supports the patched Starlette 1.x line.
- Refreshed OSS dependency metadata for `idna` and `js-cookie` so Dependabot
  can close stale alerts after the public mirror rescan.
- Suppressed a CodeQL false positive in the local-file path resolver with an
  inline explanation: multi-user callers still opt into resolved
  `settings.data_dir` containment before file access.

## [0.5.3] - 2026-06-06

### Security

- Centralized user-facing path resolution for batch prediction folders, CSV
  loading, JCAMP-DX loading, and synthetic NPZ metadata edits. Multi-user
  deployments now route these paths through one helper that enforces
  `settings.data_dir` containment before file access.
- Rewrote Host-header middleware tests to avoid URL-substring-style assertions
  that CodeQL reports as incomplete URL sanitization.
- Documented the temporary Starlette dependency-scanner exception in
  `SECURITY.md`: FastAPI 0.120/0.121 still constrains Starlette below the
  patched 1.x line, so SpectraSherpa relies on startup-installed
  `TrustedHostMiddleware` until the upstream dependency range moves.

## [0.5.2] - 2026-06-06

### Security and licensing

- Removed redistributed Eigenvector Research raw datasets from the OSS package
  and test fixtures. Eigenvector examples are now cataloged for runtime/local
  download instead of being bundled in the wheel or source distribution.
- Added runtime download/cache support for Eigenvector example datasets, gated by
  `EGRESS_ENABLED=true` or `SPECTRASHERPA_EIGENVECTOR_DOWNLOADS=true`, with clear
  errors when users need to download or supply the upstream files themselves.
- Added a publish guard that blocks `src/spectra_sherpa/data/eigenvector/**`
  from re-entering future OSS releases.
- Clarified `NOTICE.md` and documentation attribution for Eigenvector Research
  datasets and for bundled HITRAN-derived synthetic FTIR benchmark files.

### Packaging and release

- Bumped SpectraSherpa to `0.5.2` because `0.5.0` and `0.5.1` were already
  published to PyPI.
- Added `greenlet` and `jsonschema` to `requirements.txt` so source installs
  using the documented requirements path match the base wheel dependencies.
- Changed the public PyPI workflow to manual dispatch with an explicit
  `confirm=publish` input. OSS mirror tags no longer automatically publish to
  PyPI.

### Documentation

- Added explicit guidance recommending Eigenvector Research datasets for local
  chemometrics onboarding, regression testing, and realistic NIR/OES workflow
  examples, while directing users to download them from Eigenvector.

## [0.5.1] - 2026-06-06

### Security

- Added Host-header validation with `TrustedHostMiddleware`, deriving trusted
  hosts from `TRUSTED_HOSTS`, `DOMAIN`, `API_BASE_URL`, and configured CORS
  origins. This mitigates the Starlette Host-header advisory while FastAPI
  still constrains Starlette below the patched 1.x line.
- Raised the `idna` dependency floor to `>=3.15` and added a frontend
  `js-cookie` override to `>=3.0.7` to address public dependency alerts.
- Hardened user-supplied file path handling for folder prediction, CSV import,
  JCAMP-DX import, and synthetic NPZ metadata updates.
- Removed local auth-secret storage paths from startup logs and cleaned a
  frontend no-op diagnostic label transform flagged by CodeQL.
- Removed tracked frontend `.env.production` and `.env.e2e.example` files from
  the OSS tree and kept the publish guard strict: only the root `.env.example`
  is allowed in the public package.

## [0.5.0] - 2026-06-05

The 0.5.0 release reorganizes Spectra Sherpa around three durable nouns —
**Workflow** (the recipe), **Run** (one execution), **Artifact** (the
trained model). It also introduces the **three-data-role** model so the
same workflow templates work on spectra, feature-tables, and (soon)
hyperspectral images. Below: what's new from a chemometrician's seat.

### Added — reference previews & node visuals

- **Reference-dataset preview charts in Data → Inspect.** Exploring a bundled
  catalog dataset (Eigenvector, OES, sklearn, or SpectroChemPy sources) now
  renders a capped spectra overlay — or a feature box-plot for tabular sets —
  matching the uploaded-file Inspect view instead of showing metadata only.
- **Files subpanel in Data → Import / Inspect.** Imported and curated datasets
  now expose original file names and extensions in the right-side detail panel,
  with Files, Metadata, and Data Matrix collapsed by default so the spectrum
  remains the first visual object users see.
- **Feature-response plots in the Node Detail view** for statistics-summary
  outputs.
- **Peak tables now carry quantitative band metrics.** Peak-finding consensus
  rows preserve median/IQR FWHM-like width and integrated area estimates from
  per-spectrum detections, so the Peak, IR, and related templates no longer
  hide the band metrics they compute.

### Added — data loading and optional scientific dependencies

- **SpectroChemPy is now an optional `[scp]` extra.** Base installs disclose the
  boundary in the UI and fail early at upload time for SCP-only instrument
  formats, while JCAMP-DX and NumPy data load without SpectroChemPy.
- **Thermo FTIR/Raman file-family visibility.** The loader/UI contract now
  clearly surfaces SCP-backed support for OMNIC/OMNIC Paradigm/OMNICxi-family
  formats when `spectra-sherpa[scp]` is installed, including OPUS/OMNIC/SPC/WDF
  style file extensions exposed through the upload and file panels.

### Changed — comparison metrics

- **Run comparison metrics are normalized across classification and
  regression**, so side-by-side run and artifact comparisons use consistent
  metric contracts.
- **Compare vs Library overlay scaling is more robust.** Library traces now use
  a hardened median-ratio scale over meaningful non-zero peak regions instead
  of trusting a single maximum wavenumber that may be interfered or clipped.
- **KNN starter avoids double scaling.** The KNN template leaves distance-space
  scaling to the KNN node itself instead of mean-centering train/test data and
  then autoscaling inside the classifier.

### Fixed — Data Inspect

- **Data → Inspect:** corrected the metadata-panel overlap in the Inspector
  Data View.
- **Data → Inspect:** the magnifier on a reference-catalog row now switches to
  the Inspect tab immediately, rather than only after the dataset finishes
  loading.

### Workflows you can now run that you couldn't before

- **Feature-table sources on dual-mode templates.** The same PCA, PLS-DA,
  KNN, SIMCA, Hierarchical Clustering, and Spectral Decomposition templates
  now accept either ordered spectra (FTIR/NIR/Raman/…) or feature tables
  (sklearn iris/wine/digits, your own CSV). Templates declare an
  `accepted_data_roles: [X_spectra, X_features]` contract; the wizard
  surfaces the right datasets and the plot/statistics nodes adapt
  automatically (line plot for spectra, feature-bar for feature tables).
- **Two-stage chemometrics.** Latent outputs (PCA scores, PLS X-scores,
  PLS-DA scores, …) are first-class named output ports and are tagged
  `X_features`, so you can chain PCA → KNN, PCA → PLS-DA, MCR → clustering,
  etc., without manual unfolding.
- **PCA with Outlier Diagnostics.** The PCA template is renamed and ships
  with Hotelling T² and Q-residuals out of the box; the old "PCA
  Exploration" name and the unsupported high-component default are gone.
- **HSI reserved.** `X_hsi` is in the role vocabulary with the modality
  filter chip in the template gallery; hyperspectral pipelines land next.

### Artifacts as first-class objects

- **Every successful training run auto-persists a Model Artifact** with a
  stable UUID, the training dataset's fingerprint, headline metric, and
  preprocessing chain. The Saved Model Artifact section in Node Detail
  shows it inline with click-through to its source run and training dataset.
- **Apply nodes pick artifacts from a typed dropdown.** `model.load_apply`
  shows `display_name`, type, n_features, headline metric. Feature-contract
  validation hard-fails on `n_features` / feature-axis / preprocessing-chain
  mismatch before the run starts.
- **Artifacts tab** with search across name / tags / type, multi-select,
  bulk Batch Run / Compare / Mark Deploy-Ready.

### Train, batch-predict, compare

- **`POST /runs/batch`** is keyed by `artifact_uids: list[str]` (one or
  many), creating an `ExecutionRun` of kind `batch_inference`.
- **Compare tab** supports both modes: training comparison (run-vs-run)
  and side-by-side prediction comparison (artifact-vs-artifact on a chosen
  dataset).

### Reliability — your workflow runs no longer surprise you

- **Idempotent execution.** Double-clicking Run, network retries, or
  reloads during a long run no longer create duplicate `ExecutionRun`
  rows. A workflow-fingerprint check makes the replay safe across
  identical re-execution attempts.
- **Cancellable runs persist `cancelled` status** — they don't orphan or
  show as "running forever."
- **Trial sheets cascade-delete** with their source workflow.
- **Switching projects no longer leaks per-tab state across projects.**
- **Auto-create Postgres database on boot if missing** — the
  `InvalidCatalogNameError` trap when `POSTGRES_DB` lags `pyproject.toml`
  is gone.
- **Enterprise/demo startup now rejects unsafe signing secrets.** Hybrid and
  enterprise modes refuse blank, published-placeholder, short, or very
  low-entropy `SECRET_KEY` values; the public demo profile also refuses to
  start without `ENTERPRISE_PASSWORD` so signup remains access-code gated.
- **Idempotency migration is safe on populated databases.** The partial unique
  idempotency index now deduplicates legacy rows before creating the unique
  constraint, avoiding upgrade failures on databases that saw earlier
  non-unique retries.
- **Chemometrics template rendering hardening.** PCA scores, dendrograms,
  SIMCA acceptance plots, nested-CV metrics, MCR summaries, and other
  port-selected scientific outputs now route by plot semantics instead of
  falling through to generic spectra/array rendering.

### UI consistency pass (Zen)

- **Single tab-header pattern across every tab.** h1 only, no subtitles,
  uniform left margin, hairline rule at the same depth. Title color
  pinned across Dashboard / Project / Data / Workflows / Runs / Deploy /
  Report / Audit / Settings / Logs / Documentation / Memory Map.
- **Workflow node ports are top-down.** Inputs hug the top edge, outputs
  the bottom edge — easier to read top-to-bottom pipelines.
- **Inspector quick-view buttons** (Run Node, Delete, Open trial, X) use a
  single blue-outlined dark style instead of mixed filled colors.
- **Topbar icons are bare** (no circle / no rectangle on hover).
- **Per-tab sub-tabs (Data, Deploy, Models)** share a single transparent
  hairline-underline style.

### Nomenclature

- **Frontend canonical terms:** *Data* (tab + atomic), *Dataset*
  (combined), *Workflow* (sheet + DAG), *Runs* (+ run_kind), *Artifact*
  (frontend label for trained models), *Extract* (SCP-only), *Port*,
  *Project*. Retires *Experiment*, *Pipeline*, *Workspace*, *Model* (as
  a user-facing frontend term).
- **Data tab:** *Models / Model* column headers on Deploy → *Artifacts /
  Artifact*. Report's *Pipeline* toggle → *Workflow*. Memory Map's
  *Experiments* bucket label → *Runs*.

### Distribution

- **Automatic PyPI release.** Tagging a curated release builds the package
  from that exact tag and publishes via Trusted Publishing (OIDC, no
  stored token). `pip install spectra-sherpa` tracks the GitHub release
  instead of lagging.

### Migration notes

- Run `alembic upgrade head` after deploy. New columns on `model_artifact`
  (`source_run_id`, `training_dataset_id`, `display_name`,
  `is_deploy_ready`, `tags`) and `execution_run` (`run_kind`,
  `applied_artifact_uids`, `idempotency_key`, `source_metadata`).
- The old workflow-keyed batch endpoint is replaced by `POST /runs/batch`
  keyed by `artifact_uids: list[str]`. Frontend is migrated; external
  integrations need to update.
- `/llm-chat?tab=sherpa` is gone (Sherpa Center page removed). Bookmarks
  redirect to `/llm-chat` (BYO Chat only).
- Internal node `type` IDs are unchanged — saved workflows load without
  migration, only display labels changed (Train/Fit/Apply taxonomy).

### Removed
- **Sherpa Center page + sidebar entry**. The Sherpa Advisor tab inside the side-mounted ChatPanel is unchanged.
- **"Open in new tab" affordance on the Sherpa Advisor tab** — `/llm-chat` is BYO Chat only; the Sherpa tab's external-link button is hidden because there is no longer a standalone Sherpa route to open.
- **NMR processing starter template.** The previous NMR template overclaimed
  phase correction, polynomial baseline, CWT peak picking, and Lorentzian
  fitting. It is removed from the production template catalog until there is a
  verified NMR user story and workflow implementation.

### Migration
- Run `alembic upgrade head` after deploy. Adds 5 columns to `model_artifact` and 2 to `execution_run`.
- Old workflow-keyed batch endpoint replaced by `POST /runs/batch` keyed by `artifact_uids: list[str]`. The frontend is updated; external integrations need to migrate.
- `/llm-chat?tab=sherpa` route removed. Any bookmarks redirect cleanly to `/llm-chat` (BYO Chat).

## [0.4.4] - 2026-05-17

### Added
- **Public SDK import surface** — `from spectra_sherpa.sdk import …` now also re-exports the dataset/axis primitives (`SherpaDataset`, `SpectralAxis`, `FeatureAxis`, `SampleAxis`, `TimeAxis`, `MZAxis`, …) plus `coerce_to_sherpa` / `build_dataset_like`. Plugins and custom nodes can import everything they need from one stable module instead of internal paths.
- **AI / LLM extension guide** — the developer documentation describes the OSS-owned AI boundary (provider Protocol, registry seam, capability vocabulary, BYO chat proxy) and includes a complete, generic recipe for implementing and registering your own provider. Linked from the documentation navigation.

### Changed
- **OSS scope documentation consolidated** — `OSS_SCOPE.md` is now the single source of truth for what the OSS package owns and the extension seams it exposes; redundant boundary documents were removed.
- **Node scaffold generator corrected** — `scripts/scaffold_node.py` now uses the real toolbar categories and writes generated nodes, tests, and docs into the correct source-package locations; generated files are written as UTF-8 so generation works on all platforms.
- **README positioning** — clarified the open-source, local-first scope and removed subscription/tier marketing from the OSS README.

## [0.4.3] - 2026-05-17

### Added
- **Injectable LLM provider catalog** — new `spectra_sherpa.app.contracts.llm_catalog` (`LLMProviderMeta`, `get_llm_provider_catalog` / `set_llm_provider_catalog`) supersedes the previously duplicated, hard-coded provider tables. The OSS default is unchanged; a deployment can supply its own provider catalog without editing source, and `/api/v1/config` reflects it at request time.
- **`AppMode` enum** — a canonical, string-compatible identifier for `local` / `hybrid` / `enterprise`, giving deployment-mode checks a single source of truth.
- **`CONTRIBUTORS.md`** — append-only contributor credits.

### Changed
- **Documented `AIServiceProvider` exception contract** — the advisor protocol now specifies the exceptions an implementation must raise (`SherpaAdvisorUnavailable`, `SherpaAuthorizationError`, `SubscriptionRequiredError`) so error handling stays stable across implementations.
- **`/api/v1/config` provider metadata sourced from the catalog contract** — output is byte-identical for local installs.

### Removed
- **Removed an unused legacy CI workflow** — no longer part of the project.

## [0.4.2] - 2026-05-07

### Added
- **Workflow builder sheet tabs** — Projects can organize workflows as worksheet tabs with per-sheet ordering, colors, duplication, deletion guards, trial tabs, and worksheet-scoped state restoration.
- **Project data-source associations** — Project Details now tracks data sources and workflow/data-source links so sheets can inherit dataset color and provenance.
- **Worksheet advisor channels** — Workflow sheets can bind to dedicated Sherpa Advisor channels so Topics follow the active worksheet.
- **`POST /api/v1/chat/stream`** — BYO chat SSE endpoint for local mode, with active workflow context included when available.
- **Packaged Sherpa WebSocket contract** — `sherpa-ws-v1.json` is installed as package data and can be used for runtime validation with `SPECTRA_VALIDATE_WS=1`.
- **CI drift guard for `frontend/src/types/api-generated.ts`** — The frontend CI job validates generated API types against the committed OpenAPI contract.

### Changed
- **Exported-script artifact location** — `export_artifacts()` (used by generated Python scripts and notebooks) now writes timestamped output to `./exports/<workflow>_<ts>/` by default instead of directly into the current working directory. Set `SPECTRA_SHERPA_EXPORT_DIR=<path>` to override. This prevents repo-root pollution when users run exported scripts from inside a checkout.
- **BYO chat configuration moved to `CHAT_ENDPOINT_*`** — The OSS chat assistant is now configured via `CHAT_ENDPOINT_URL`, `CHAT_ENDPOINT_KEY`, and `CHAT_ENDPOINT_MODEL` environment variables (any OpenAI-compatible endpoint). Vendor-specific keys such as `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` no longer power the OSS chat path.
- **Workflow builder actions and layout** — Header actions, sheet tabs, trial detail views, Add Nodes, and Inspector interactions were refined for narrower windows and repeated sheet switching.

## [0.3.0] - 2026-03-30

### Security
- **Auto-generated local SECRET_KEY** — In local mode, if `SECRET_KEY` is not set, a cryptographically random key is generated on first startup and persisted to `~/.spectra_sherpa/.secret_key` (mode 0600). This prevents JWT tokens from being invalidated on every restart without requiring manual configuration.

### Added
- **Health endpoint degraded state** — `GET /api/v1/health` now returns `{"status": "degraded", "plugin_failure_count": N}` when one or more filesystem or entry-point plugins failed to load at startup, making operational issues visible without exposing internal exception details.
- **Shared LLM quota helper** — Added a dedicated `llm_rate_limits` service so REST and WebSocket Sherpa flows use the same per-user quota logic and superuser bypass rules.
- **Enterprise connection validation UI** — Configured enterprise and demo deployments now show a persistent **Validate Connection** action in Settings > Integrations instead of hiding connection checks after initial setup.
- **Data Story contextual prompt input** — The Data page now includes an Additional Context field so users can pass instrument or process context into Sherpa Data Story generation.
- **Config degradation signaling** — `GET /api/v1/config` now includes `configStatus` and `configError` fields so hybrid and enterprise deployments can distinguish a subscription-overlay outage from a deliberate “all premium features disabled” state.
- **OSS extension boundary hardening** — Added an explicit actor/bootstrap contract and per-app WebSocket action registry so managed auth and premium actions can be composed by the proprietary layer without implicit OSS ownership.

### Fixed
- **Hybrid mode implicit identity logging** — Rejections of credential-free requests from non-loopback hosts in hybrid mode are now logged at `WARNING` level. Grants of implicit loopback identity are logged at `DEBUG`.
- **Migration pre-drop warning** — The `a76d82a816bf` migration (remove custom_algo table) now logs a `WARNING` with the row count before dropping the table if any data is present.
- **`test_io_csv` SCP skip guard** — Skip condition now uses `HAS_SCP` from `scp_compat` instead of checking if `create_spectral_dataset is None`; the import always succeeds when the compat layer provides stubs.
- **Test files no longer import `spectrochempy` directly** — `test_modeling_nodes`, `test_core_modeling`, and `test_data_loading_golden` now import `NDDataset` from `scp_compat` per the established rule.
- **PostgreSQL FK cascade migration** — `p6q8r0s2t815` now uses direct `drop_constraint` / `create_foreign_key` on PostgreSQL instead of `batch_alter_table(recreate="always")`, which failed with `DependentObjectsStillExistError` when foreign keys referenced the primary key being rebuilt.
- **Sherpa/WebSocket completion handling** — Server-backed Sherpa chat and related SSE proxy flows now terminate on upstream `done` events instead of waiting for socket close, eliminating long-lived “Thinking” states in enterprise/demo deployments.
- **Sherpa auth and quota enforcement** — Sherpa proxy handlers now distinguish authorization failures from subscription failures, apply shared per-user LLM rate limits consistently, and consume demo Sherpa quota uniformly across chat, sync, Data Story, code, peak, and report actions.
- **Simplified paid AI quota model** — Normal hybrid and enterprise deployments now use `MAX_LLM_REQUESTS_PER_HOUR` as the main auditable paid-usage limit, with superusers bypassing the quota.
- **Workflow template edge validation on load** — The frontend workflow store now preserves explicit `"default"` ports from backend templates, preventing valid multi-input template edges from appearing red after load.
- **Data Story / Sherpa Advisor interaction lockout** — Data Story generation is now visibly disabled while Sherpa Advisor is using the shared AI channel, with explicit user-facing messaging instead of ambiguous first-run failures.
- **Plot node freeze on rendered workflow plots** — The Plotly wrapper now clones reactive payloads and avoids stacking event listeners, preventing workflow-page freezes when opening rendered plot nodes.
- **Sherpa capability defaults are now explicit** — Base app config always exposes the full Sherpa capability set as `false`, avoiding missing-key / `undefined` feature states in local mode and during server-overlay failures.
- **Subscription overlay outages are visible to the UI** — Hybrid and enterprise config responses now fail closed on premium features while also surfacing a machine-readable degraded status instead of silently appearing as an empty feature set.
- **Contract export shadowing removed** — `spectra_sherpa.app.contracts` no longer re-exports WebSocket action names that collided with Sherpa capability names such as `SHERPA_DATA_STORY` and `SHERPA_WRITE_REPORT`.
- **Mode-matrix contract tests now use shared capability constants** — Config-shape regressions are now checked against the canonical contract vocabulary instead of duplicated string literals.
- **OSS/server boundary cleanup** — Removed the OSS managed-auth fallback, made `/auth/me` ownership explicit in managed builds, and aligned server-backed chat with the public AI provider contract.

### Changed
- **Workflow node modules split by package** — The large monolithic preprocessing and output node files were broken into package-style modules, reducing file size and clarifying ownership without changing the public node catalog.
- **Frontend workflow store type extraction** — Workflow store types were moved into `frontend/src/stores/workflow-types.ts` and frontend unit coverage was expanded around stores, errors, and demo state.
- **Release documentation refresh** — Configuration, quickstart, frontend README, developer LLM contract docs, and the main README were updated to match the current Sherpa integration flow, quota model, Data Story UX, and future-domain positioning.
- **Hybrid/provider architecture cleanup** — The Sherpa advisor layer is now split into a registry/fallback plus deployment-backed transport, and the app factory exposes cleaner extension hooks for managed builds.

### Removed
- **Dead compatibility cleanup** — Removed unused auth and deployment-provider helper code left behind by the auth/provider split.

## [0.1.6] - 2026-03-11

### Changed
- **Toolbar reorganization** — Workflow Builder toolbar expanded from 8 to 11 sections following the standard chemometrics workflow (Unscrambler/PLS_Toolbox pattern). The former "Analysis" section was split into Exploratory, Regression, Clustering, and Validation. Deployment section is now visible.
- **Preprocessing node consolidation** — 14 individual preprocessing nodes merged into 4 consolidated nodes with method dropdowns: Smooth (Savitzky-Golay/Whittaker/Gaussian), Derivative (SG/Norris-Williams), Normalize (SNV/MSC/Scale), Scale/Center (Mean Center/Autoscale/Pareto/Max).
- **Classification predict consolidation** — Three separate Apply PLS-DA / Apply KNN / Apply SIMCA nodes replaced by a single "Apply Classifier" node (`classification.predict`) that auto-detects the model type.
- **Backend category renames** — `NodeMetadata.category` updated across 20 nodes: `modeling` split into `exploratory`, `regression`, `clustering`; `analysis` items moved to `validation`.
- **Executor: named-port-only dispatch** — Removed dual-path executor and positional `input_0`/`input_1` fallbacks. All 63 nodes now declare explicit `input_ports` and receive inputs as named kwargs.
- **Frontend: canonical node types only** — Removed `NODE_TYPE_MAP`, `normalizeNodeType()`, `getLegacyNodeType()`, `MULTI_INPUT_NODES`, `PARAM_NAME_MAP`, and all UPPERCASE-to-dot-notation mapping functions. Node types are always canonical (`model.pca`, `preprocess.smooth`).
- **Provenance key standardized** — All provenance writers now use `"op_id"` (was `"operation"` in some paths). Removed the reader-side migration shim in `Provenance.from_list()`.
- **Template seeding upsert** — `ensure_workflow_templates()` now upserts by name instead of skip-if-any-exist, so new templates propagate to existing databases on startup.

### Added
- **Conditional parameter visibility** — `NodeParameter.visible_when` field hides irrelevant parameters in the Inspector based on controlling parameter values (e.g., Whittaker-specific params hidden when Savitzky-Golay method is selected). Implemented across full stack: backend dataclass, API schema, TypeScript types, Vue template filtering.
- **SIMCA model artifacts** — SIMCA added to `EXTRACT_REGISTRY` and `LoadApplyModelNode` predict/classify support.
- **Variadic port support** — `PortMetadata.variadic` flag ensures nodes like Blend, Merge, and Golden Grid Align always receive a list input, even with a single upstream edge. Exposed in API schema and executor normalization.
- **`Any` type wildcard** — Output nodes (Plot, Export, Stats, Contour, DataTable) now accept `Any/1.0` inputs, allowing direct connections from model output ports (ScoreMatrix, LoadingMatrix, etc.). Wildcard logic added to both backend `is_compatible()` and frontend `validateTypeRefs()`.
- **Python export variadic support** — `build_input_map()` now accumulates multi-edge same-port inputs into list expressions instead of silently dropping duplicates.
- **`NodeRegistry.__contains__()`** — Supports `node_type in node_registry` syntax for validation checks.
- **`variadic` on frontend `NodePortMetadata`** — TypeScript interface now includes `variadic?: boolean`, enabling frontend cardinality enforcement in `addEdge()`.

### Fixed
- **`Node.uses_named_ports()` restored** — Method was removed during dual-path cleanup but still called by the executor at validation and dispatch time, causing all DAG execution to crash with `AttributeError`.
- **`Node.validate_parameters()` aligned with executor** — Now respects `param_def.default`, matching the executor's `_validate_parameters()`. Workflows with required params that have defaults no longer crash at execution time.
- **Variadic port list accumulation** — Executor now correctly accumulates multiple inputs into a list for variadic ports (Blend, Merge, Golden Grid Align) instead of silently overwriting with the last value.
- **"default" port inference** — Executor no longer misroutes 2nd+ edges to synthetic `input_1`/`input_2` keys when the target port is literally named `"default"`.
- **Non-variadic port cardinality enforced** — Backend validation rejects multiple edges targeting the same non-variadic port; executor raises at runtime as a safety guard; frontend replaces existing edge instead of duplicating.
- **SherpaDataset compatibility in BlendNode/MergeSpectraNode** — Replaced `dataset.meta = {...}` / `set_coordset()` (NDDataset-only APIs) with `meta["key"] = value` / `feature_axis` / `sample_axis` setters.
- **Duck-typed wavenumber extraction** — `build_golden_grid()` and `interpolate_to_grid()` now handle both SherpaDataset (`feature_axis.values`) and NDDataset (`.x.data`) inputs.
- **Backend workflow templates rewritten** — 10 seed templates corrected from 14+ invalid node types to registered types with valid parameter names.
- **Frontend templates rewritten** — 12 frontend `TEMPLATES` corrected: removed non-existent `format`/`path` params from `data.source` nodes, fixed `output.export` invalid `format: "pickle"` to `format: "csv"`.
- **Frontend `WorkflowBuilderContent` defaults corrected** — `preprocess.scale` (`range` → `method`), `preprocess.clip_range` (`min_wn`/`max_wn` → `min_wavenumber`/`max_wavenumber`), `classification.simca` (`alpha` → `confidence_level`), `output.plot` (`type`/`xAxis`/`yAxis` → `plot_type`), `stats.summary` (removed non-existent `metrics` param), `output.contour` (`reverse_x` default corrected to `false`).
- **`create_workflow()` validates node types** — Endpoint now checks all non-ualgo node types against the registry and returns HTTP 400 for unknown types.
- **`instantiate_template()` validates node types** — Template instantiation now checks all node types against the registry before persisting, preventing stale or corrupted DB templates from producing invalid workflows.

### Removed
- **`resolve_legacy_input()`** — Deleted function and all `input_0`/`input_1` kwarg fallbacks across 14+ node files.
- **`kwargs` parameter from `bind_X()`/`bind_y()`** — Removed from signatures and ~31 call sites; was only used by `resolve_legacy_input`.
- **Spectral axis v1 deserialization** — Deleted `_deserialize_spectral_axis()`, `_slice_spectral_axis()`, and the `from_dict()` v1 fallback branch.
- **Builder `blend()` deprecated method** — Deleted wrapper; API route now calls `synthesize_spectra()` directly.
- **`APP_MODE=demo` config alias** — Removed deprecated mode mapping and associated tests.
- **Disabled config API endpoints** — Removed `save_spectrasherpa_config()` and `delete_spectrasherpa_config()` stubs that returned 403.
- **Frontend legacy mapping system** — `mapParamsToBackend()`, `mapParamsFromBackend()`, `migrateLegacyParams()`, and related code fully deleted.

## [0.1.4.1] - 2026-02-25

### Changed
- **Public API ("front door")** — `from spectra_sherpa import SherpaDataset, SpectralAxis, from_numpy` now works; all core types, axis classes, and NumPy adapters are re-exported from the top-level package. `io` and `preprocessing` submodules load lazily on first access.
- **Lightweight cold import** — `import spectra_sherpa` no longer triggers SpectroChemPy, scipy, or pandas. The `app.lib` package init was converted from eager to lazy submodule loading.
- **`serialize_result` moved to service layer** — Relocated from `api/v1/routes/workflows.py` to `app/services/serialization.py`, fixing a dependency inversion where service-layer code imported from the API route layer.
- **Node abstraction migration** — 12 preprocessing nodes migrated to the declarative `TransformSpecNode` base class, reducing boilerplate and standardising provenance, input coercion, and Python export across all stateless transforms.

### Added
- **Import sanity tests** — `test_top_level_front_door_exports` validates all canonical symbols are re-exported from the top-level package; `test_top_level_lazy_submodules` verifies `io`/`preprocessing` load lazily and that `scp_compat` is not imported on a plain `import spectra_sherpa`.

### Fixed
- **`black` formatting** — Resolved line-length violations in `preprocessing.py` that caused CI failures.

## [0.1.4] - 2025-02-24

Initial open-source release.

### Added
- **Workflow Builder** — Visual DAG editor with over 60 nodes for preprocessing, modeling, classification, diagnostics, and experiment design
- **Model Artifacts** — Train, persist, and reload PCA, PLS, MCR, PLSDA, KNN, SIMCA models
- **Type System** — URI-based port typing with registry-driven connection validation
- **Python & Notebook Export** — Generate reproducible scripts or Jupyter notebooks from any workflow
- **Project Management** — Experiments, workflows, scripts, and models with versioned snapshots
- **Experiment Tracking** — project-level experiment metadata, samples, and mixtures
- **Deploy** — Batch prediction, folder watching, execution run tracking with provenance
- **LLM Chat** — Bring-your-own-key AI assistant for spectral analysis
- **Plugin System** — Extend via Python entry points or drop-in modules
- **Data Privacy Controls** — Fine-grained egress permissions (deny-all default)
- **Three Deployment Modes** — Local (zero-config), Hybrid (cloud offload), Enterprise (multi-user)
- **SpectroChemPy Integration** — Optional `[scp]` extra for advanced spectral algorithms
