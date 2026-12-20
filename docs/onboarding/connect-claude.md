# Connect Claude Desktop to a Local Project

!!! abstract "Summary"
    Let Claude Desktop read one local project. Open **Settings → Integrations**,
    choose what Claude can read, select **Agree and connect Claude Desktop** and
    restart Claude. Claude can list and compare runs. It cannot run, change or
    delete anything.

## Connect in one step

1. Select the project in Spectra Sherpa and open **Settings → Integrations**.
2. Under **Claude Desktop**, choose what Claude can read and when access ends.
3. Select **Agree and connect Claude Desktop**.
4. Quit Claude Desktop completely and open it again. Keep Spectra Sherpa open.
5. Ask: “List the runs in my project.” The page shows **Connected** after Claude
   reads the project.

| Choice | Claude can read |
|---|---|
| Analysis methods only | The catalog of processing and modelling nodes; nothing from the project |
| Methods and project summaries | Also the project's dataset and workflow summaries |
| Methods, summaries and run results | Also run settings, validation metrics, diagnostics and comparisons |

Claude sends what it reads to Anthropic to answer you. Raw spectra and sample
identities are never shared, and the Data & Privacy settings still apply.

Sherpa adds one entry named `spectra-sherpa` to Claude's settings and changes
nothing else in that file. If an entry with that name already exists, Sherpa
changes it only when it holds exactly what Sherpa writes and names a connection
this Sherpa created for you. The entry contains no password. The password stays in
the macOS Keychain, Windows Credential Manager or Linux Secret Service.

If you connected Claude by hand with 0.7.8, that entry is named
`spectra-sherpa-project-` and the project number. Sherpa leaves it in place, so
Claude lists both. Remove the older entry once the new connection works, and
revoke its access under **MCP Connections**.

To share another project, select it and repeat the steps. Claude uses the same
entry. Repeating the steps for a connected project replaces its access level.

## Stop access

Under **MCP Connections**, select **Revoke** to stop one project, or
**Disconnect** to stop all projects and remove the entry from Claude's settings.
Access stops at once, including while Claude is open. It also stops when it
expires.

## If setup cannot finish

No access is created when setup stops with one of these messages.

| Message | What to do |
|---|---|
| Claude Desktop was not found | Install Claude Desktop and open it once |
| The settings file has an error | Correct the JSON. Sherpa never rewrites a file it cannot read |
| An entry named `spectra-sherpa` already exists that this Sherpa did not create, or that was edited | In Claude Desktop, open **Settings → Developer → Edit Config**. Rename or remove that entry and check again. This includes an entry you named yourself, one from another Sherpa profile, and one to which you added settings |
| The settings file could not be changed, or changed during setup | Quit Claude Desktop and check again |
| Sherpa runs from a temporary location | Move Sherpa to Applications, or install it, and open it from there |
| Protected password storage is unavailable | Unlock the keychain or credential store and try again |

If the page asks you to connect again after a Claude update, repeat the steps.
Claude can rewrite its own settings.

The rest of this page covers Claude Code, ChatGPT and manual setup under
**Other ways to connect**.

## Manual setup 1. Install the adapter

The Windows installer includes the adapter. Its generated Claude configuration
starts the bundled backend with `mcp`; no separate Python installation is needed.
Keep Spectra Sherpa running while Claude uses the connection.

The page says whether the optional adapter is installed. If it is not, copy the
install command it shows. The command uses the exact Python that runs Spectra
Sherpa, and adds only the adapter to it. Then restart Spectra Sherpa. To install
Spectra Sherpa itself, see [Local Onboarding](local-30-minutes.md).

```bash
python -m pip install "spectra-sherpa[mcp]"
```

## Manual setup 2. Create a connection

Open **Other ways to connect**. Select the project, then choose what the assistant
can read. Raw spectra and sample identities are never shared, and the Data & Privacy
settings still apply. Choose an expiry, then select **Agree and create
connection**. You are agreeing that Claude sends what it reads to its AI
provider, Anthropic, to answer you.

## Manual setup 3. Add the connection

The page then shows two values:

- **Client ID** names the connection. It is not secret.
- **Credential** is the connection's password. It is shown only once. If you
  lose it, revoke the connection and create a new one.

You do not need to copy either one separately. Both are already filled into the
configuration for your Claude app:

- **Claude Desktop:**
  1. Open Settings → Desktop app → Extensions → Manage → Local MCP servers →
     Edit config. Open the JSON file in the folder that appears.
  2. Add the copied `mcpServers` entry to `claude_desktop_config.json`. If the
     file already has `"mcpServers"`, use **Copy Sherpa entry only** and insert it
     alongside the existing servers. **Where to paste in an existing file**
     illustrates the placement and explains how to preserve other settings.
- **Claude Code:** run the copied `claude mcp add …` command once in a terminal.
  It contains the credential, so your shell history keeps a copy.

Claude keeps the credential in its own settings and gives it to the adapter as
the `SPECTRA_INSPECTION_CREDENTIAL` environment variable.

## Manual setup 4. Restart and ask

Spectra Sherpa must be running. Restart Claude:

- **Claude Desktop:** quit it and open it again.
- **Claude Code:** start a new session.

Then ask, for example:

> Using Spectra Sherpa, list the runs in my project and compare their validation
> errors.

Expand **Communications Log** on the same page and click **Refresh log** after
asking your question. Match the time, connection label, operation and outcome.
Clients using the same credential appear under the same connection label.

## Review a published comparison

Ask Claude to get the **Öland Grassland PCA** template and show its expected
10 variance shares. Ask it to validate the planned template, then resolve any
settings, source, or population mismatch it reports. Start the workflow in
Spectra Sherpa. After it finishes, ask Claude to show the saved run's
expected and observed variance shares and the recorded result for each
component. Claude reads the saved report through the same connection.

## Troubleshooting

- **Claude does not show Spectra Sherpa tools.** Check that Spectra Sherpa is
  running on the port in the configuration, then restart Claude.
- **Claude reports that the adapter is not installed.** Install the adapter
  (manual step 1) into the Python shown in the configuration's `command`.
- **Every request is refused.** The connection was revoked or has expired.
  Create a new one and replace the entry in Claude.
