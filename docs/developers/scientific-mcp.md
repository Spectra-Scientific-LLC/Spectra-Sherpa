# Scientific MCP contract

This page defines what an assistant can read about a project through Spectra
Sherpa's read-only MCP connection, and what it never receives. It implements the
v0.7.9 release scope. Sherpa
holds the scientific record and computes every verdict. The assistant explains
them.

## Objects

| Object | What it describes | Authority for |
|---|---|---|
| **Project** | The permission boundary. A connection is granted one project at a time | Nothing scientific |
| **Dataset** | Imported measurements: files, parsing, axes, responses, sample table | What was measured, where and how |
| **Data Portfolio** | A named, saved selection within one dataset: files, target, grouping, curated exclusions | How the data was selected |
| **Default selection** | The dataset's current target and group choice in My Dataset | The selection in use when no portfolio is named |
| **Worksheet** | The current saved design of an analysis | What is set up now. Never what ran |
| **Run** | The retained record of one execution | What ran, which models it produced and how they performed |
| **Model** | A fitted artifact, identified by its Model ID within its Run | Fitted state and its own evaluations |

Source membership, a worksheet's configured split and a Run's executed
assignments are three different things. A reader never fills one from another.

## Measurement identity

Wafer metrology uses the hierarchy **lot → wafer → die → target → measurement**.

- A **target** is a named physical structure with nominal design geometry and a
  location relative to its die. Distinct targets can share a geometry. A target
  is identified by lot, wafer, die and target name, so repeated names on other
  dies stay distinct.
- A **site** is an optional sampling position within one target.
- A **measurement** is one acquisition: process step, time, instrument,
  channel and repeat number, where recorded.
- The **modeling response**, such as a film thickness or a measured CD, is
  separate from the nominal geometry and from identity.

Readers report each level that was recorded and say **not recorded** for the
rest. Identity is never inferred from row order.

**Coordinates.** A target location is relative to its die. A measurement
position is on the wafer. They have different origins and can describe different
physical points. Both are reported as recorded, each with its frame and units,
together with the wafer orientation or notch where recorded. Sherpa does not
compare them, so their alignment is reported as **unevaluated**. The assistant
must not infer a discrepancy or attribute one to wafer orientation.

## Reads

All reads are confined to the granted project, read-only and bounded. Lists come
in pages of at most 25 with `next_offset`.

| Read | Returns | Consent |
|---|---|---|
| `list_datasets` | Datasets in the project, including ones never used | Project and designs |
| `examine_dataset` | Local only. Repeated measurements, recorded split overlap, exact duplicate rows, scale, selected response and batch screens | Project and designs |
| `query_dataset` | Local only. Group summaries or cross-tabs of recorded fields. No spectra or individual records | Project and designs |
| `describe_dataset` | One dataset's parsing context, dimensions, axes and units, responses, sample-table attributes, measurement identity, coordinate summaries, missing values and source exclusions | Project and designs |
| `list_portfolios` | Named portfolios, with their dataset, fingerprint and counts | Project and designs |
| `get_portfolio` | One portfolio's selected files, target, group, included and excluded counts, curation decisions and whether it still matches its source | Project and designs |
| `list_workflows` | Analysis worksheets in workbook order | Project and designs |
| `inspect_workflow` | One worksheet's current saved design | Project and designs |
| `list_runs`, `get_run`, `get_run_settings` | Retained Runs, their models and executed settings | Project, designs and results |
| `get_results`, `get_diagnostics`, `compare_runs` | Retained metrics, diagnostics, comparisons and group-overlap evidence | Project, designs and results |

## Group overlap

Sherpa computes overlap. For each evaluated split it reports:

- the grouping level and where the assignment came from (executed or configured)
- distinct training and test group counts, and the number of groups in both
- observations without group membership
- a verdict and its limitations

**Verdicts**

- With complete membership and no overlap, the groups are disjoint at that level.
- With incomplete membership, disjointness is not established. Any overlap that
  is found is still reported.
- A configured split that has not run has no executed assignment.

Counts never certify statistical independence or generalization.

## Disclosure

**Never sent, whatever the settings:** raw spectral values, file contents, file
locations and credentials.

**Attributes are open or coded.** Each categorical attribute in a sample table
is one of two types. The scientist can change each one with a tick when
connecting.

| Type | Leaves as | Default |
|---|---|---|
| **A · Open** | The recorded value | Process step, channel, instrument type and other recorded context |
| **B · Coded** | A code such as `WAF-3K7Q` | Sample, specimen, lot, wafer, target and measurement IDs and names, and every value of a grouping column |

- **Codes are fresh for each connection.** A new connection gets a new key.
  Open attributes are sent as recorded, so they can still link records; Sherpa
  promises only fresh codes per connection, not that answers cannot be matched.
- **A coded value stays coded in the whole answer.** If two attributes hold the same
  values, such as `wafer_id` and `specimen_id` in wafer data, opening only one of them
  leaves the values coded, so a code is never shown next to its value.
- **Codes apply everywhere:** every reader, label, link, count, error message and
  the Activity log.
- **Last-mile check.** Before a response is released, Sherpa checks it for every
  coded value the read touched and replaces any that remain. A short or
  all-digit value, such as sample `7` or lot `123`, cannot be told apart from a
  count or a channel inside text, so any text that contains one as a separate
  word is withheld whole. Numbers sent as numbers, such as counts and metrics,
  are never changed.
- **The scientist can look codes up.** My Dataset shows each coded value's code
  for the connected assistant.
- **Older connections are unchanged.** Connections made before 0.7.9 send no
  attribute values at all, neither real nor coded, until the scientist connects
  again.
- **Results stay withheld** without results consent, including Run counts.

Verification uses unique test values in every attribute, at every consent level
and with every tick setting.

## Not in this release

Interactive maps, spatial analysis, portfolio creation by the assistant, live
canvas and active-tab synchronization, reading unsaved selections, worksheet-level
permissions and access for Spectra Scientific troubleshooting.

## Local file checks

Both reads require an owned dataset and file, a current attribute policy
and project context consent. They accept at most 50,000 rows, 5 million
spectral cells and 64 fields. Attribute coding follows the connection policy.
The registry used by hosted clients excludes these operations.

Examination respects the imported inclusion mask. It counts identical finite
spectra and screens row RMS against one quarter and four times the median.
The continuous target screen uses outer fences three interquartile ranges
beyond the quartiles. Batch association reports the fraction of remaining
variance between batches after excluding missing and extreme values.
The 80% threshold is descriptive. None of these screens changes an exclusion
or proves a causal relationship.

Queries use complete pairs before workflow selection, at most 32 groups
of at least three observations and at most 128 cross-tab cells. Numeric
summaries require an open measure. Neither tool serves raw or averaged spectra.
