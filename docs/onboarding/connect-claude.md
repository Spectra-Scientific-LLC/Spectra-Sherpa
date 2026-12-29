# Connect Claude Desktop to a Local Project

!!! abstract "Summary"
    Let Claude Desktop read one local project. Open **Settings → Integrations**,
    choose what Claude can read, select **Agree and connect Claude Desktop** and
    restart Claude. Claude can explain worksheets and compare runs. It cannot run, change or
    delete anything.

## Connect in one step

1. Select the project in Spectra Sherpa and open **Settings → Integrations**.
2. Under **Spectra Sherpa Local**, choose what Claude can read and when access ends.
3. Select **Agree and connect Claude Desktop**.
4. Quit Claude Desktop completely and open it again. Keep Spectra Sherpa open.
5. In a new chat ask “Use Spectra Sherpa Local to list my projects.” For methods-only access, ask for available analysis methods instead.

**Project access** shows **Granted** as soon as you authorize a project. **Last successful request** shows when Sherpa last answered a request under that grant, including project discovery. **None yet** means no successful request has been recorded. Restarting Sherpa does not reset access or erase the timestamp.

| Choice | Claude can read |
|---|---|
| Analysis methods only | The catalog of processing and modelling nodes; nothing from the project |
| Project and designs | Also the project's datasets, Data Portfolios, measurement identity and coordinates, and every worksheet with its steps and settings |
| Project, designs and results | Also saved runs, models, validation metrics, diagnostics and comparisons |

Claude sends what it reads to Anthropic to answer you. Raw spectra, file
contents and file locations never leave this computer, and the Data & Privacy
settings still apply.

**Names Claude sees only as codes.** Before you connect, Sherpa lists the
attributes in your datasets. Ticked ones reach Claude only as codes, such as
`WAF-3K7Q`. Sample, lot, wafer, target and measurement names, and the values of
every grouping column, are ticked by default. Untick an attribute when it is not
sensitive and plain names would make Claude easier to work with. You always see
the real names in Sherpa. When curating samples in My Dataset, the **Claude sees**
column shows each code, and **Find observation** accepts a code.

A dataset or portfolio name that repeats one of its file names, such as
`LOT123_W05`, is also sent as a code. A name that you made up is sent as written.

Codes are fresh for each connection. Attributes you leave unticked are sent as
recorded, so they can still link answers from different connections. If two
attributes hold the same values, a value coded in one stays coded in the other.

Sherpa adds one entry named `Spectra-Sherpa-Local-MCP` to Claude's settings and changes
nothing else in that file. If an entry with that name already exists, Sherpa
updates it automatically only when it matches the current or recorded connection.
An empty `env` object makes no difference. The entry contains no password. The password stays in
the macOS Keychain, Windows Credential Manager or Linux Secret Service.

To share another project, select it and repeat the steps. Claude uses the same
entry. Repeating the steps for a connected project replaces its access level.

## Ask about a worksheet or a run

Claude can read every worksheet in the connected project, including one you have
never run. Use its name, for example: “Explain my MSC comparison worksheet.” If
several could fit, Claude should ask which one you mean. It cannot see which
worksheet is open, or edits you have not saved.

A worksheet shows what is set up now. A run shows what was executed and how well
it did. If you change a worksheet after a run, the results still belong to the
earlier settings. Ask: “How has this worksheet changed since that run?” If you
deleted the worksheet, the run stays readable but Claude cannot answer that
question. Sherpa does not let you delete a worksheet that fitted a saved model.

With **Project and designs**, Claude can read worksheets but not runs. It sees
that the number of runs is withheld.

## Check the data before fitting

Choose the response in **My Dataset**. If you measured each oil sample three
times, select the specimen identifier under **Groups**. Ask Claude to examine
the file for repeated specimens, scale differences and batches associated with
the response. Ask which specimens cross the recorded folds. Use **Find
observation** with a returned code to inspect a flagged row in Sherpa.

For example, 60 spectra from 20 specimens give you 20 distinct specimens.
If a specimen appears in both training and validation, a good validation
score may reflect recognition of that specimen. Automatic PLS component
selection uses group folds when groups are bound. To replay a paper's exact
assignments, choose **Published folds** on the Regression Evaluator. Report any overlap
separately. The current file alone cannot establish which folds an earlier
run used.

Local MCP can summarize a numeric response by batch or count observations
by batch and fold. These summaries cover complete pairs in the file before
workflow selection. Ask for the saved run and fitted model step separately
when reviewing diagnostics. Claude cannot edit the file or run a model.

## Build a Data Portfolio with Claude

Ask Claude to help you choose a selection, for example: “Help me save a portfolio
for unseen wafers.” Claude reads the dataset and proposes the files, the target,
the grouping and any exclusions. You make each change in My Dataset and press
**Save selection**. Claude then reads the saved portfolio and lists anything that
differs from its plan. Claude cannot create or change a portfolio itself.

## Which server answered?

| Source | Where it runs | What it reads |
|---|---|---|
| **Spectra Sherpa Local** | This computer | Projects you authorize in Sherpa |
| **Spectra Sherpa Cloud** | Online | Published studies or authorized Demo or Pro resources |

Claude Desktop may show the local settings key `Spectra-Sherpa-Local-MCP`.
Remote connectors can have a custom name. If both are enabled, specify Local or Cloud
in your request and check the tool source. Revoking Local access does not disconnect Cloud.

## Stop access

Under **Project access**, select **Revoke** to stop one project, or
**Disconnect Local** to stop all projects and remove the entry from Claude's settings.
Access stops at once, including while Claude is open. It also stops when it
expires.

## Reset a conflicting local connection

When **Spectra Sherpa Local** reports a different setup, select **Reset connection**
in **Settings → Integrations**. Sherpa removes the `Spectra-Sherpa-Local-MCP`
entry, including custom options, from Claude Desktop settings on this computer.
It also removes old project entries that have expired, were revoked or no longer
match their project and saved credential. If Sherpa has no record of an entry,
it removes it only when it uses this installation’s launcher and arguments.
If the launch command identifies a managed connection this Sherpa issued to
you, Reset revokes it across all projects. If the command is ambiguous or the
connection belongs to another profile, Reset leaves permissions unchanged.

Claude Desktop can still list an older project connection such as
`spectra-sherpa-project-2` even when **Project access** is empty. Claude lists
saved settings. Sherpa shows permissions in the current profile. **Reset connection** cleans up
these old entries in the same step. If only old project entries remain, select
**Remove old connections**. Quit and reopen Claude Desktop to reload its settings.
Cleanup preserves older project entries with active grants, other apps and preferences.

If you have two Claude Desktop installations and only one has a conflict, Reset
removes the conflicting Local entry from that installation. It checks both
for stale project entries. A connection that the other installation uses keeps
its access.

Reset grants no access. If you need to reconnect, choose what to share, select **Agree and
connect Claude Desktop** and reopen Claude Desktop.

## If setup cannot finish

No access is created when setup stops with one of these messages.

| Message | What to do |
|---|---|
| Claude Desktop was not found | Install Claude Desktop and open it once |
| The settings file has an error | Correct the JSON. Sherpa never rewrites a file it cannot read |
| Claude Desktop has a different setup | [Reset the local connection](#reset-a-conflicting-local-connection) or keep the entry and choose **Check again** after correcting it |
| The settings file could not be changed, or changed during setup | Quit Claude Desktop and check again |
| Sherpa runs from a temporary location | Move Sherpa to Applications, or install it, and open it from there |
| Protected password storage is unavailable | Unlock the keychain or credential store and try again |

If the page asks you to connect again after a Claude update, repeat the steps.
Claude can rewrite its own settings.

## See what Claude read

Open **Communications log** on the same page. It lists every request with its time, project,
operation and outcome, including requests from before the last restart. **This
session** and **Earlier sessions** separate them. A request that Sherpa refused
stays in the list with the reason: `revoked`, `expired` or
`project_not_connected`.

If Claude answers and no new request appears here, the answer did not come from
Sherpa on this computer. See [Which server answered?](#which-server-answered).

## If Sherpa was installed with pip

The desktop application includes the adapter. A pip installation needs it once.
The **Claude Desktop** panel shows the exact command. Run it, then restart
Spectra Sherpa. To install Spectra Sherpa itself, see
[Local Onboarding](local-30-minutes.md).

```bash
python -m pip install "spectra-sherpa[mcp]"
```

## Review a published comparison

Ask Claude to get the **Öland Grassland PCA** template and show its expected
10 variance shares. Ask it to validate the planned template, then resolve any
settings, source, or population mismatch it reports. Start the workflow in
Spectra Sherpa. After it finishes, ask Claude to show the saved run's
expected and observed variance shares and the recorded result for each
component. Claude reads the saved report through the same connection.

## Troubleshooting

- **Claude does not show Spectra-Sherpa-Local-MCP.** Quit Claude Desktop
  completely and open it again. Keep Spectra Sherpa open.
- **Every request is refused.** Access was revoked or has expired. Connect again.
