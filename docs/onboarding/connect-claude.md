# Connect Claude or ChatGPT to a Local Project

!!! abstract "Summary"
    Let Claude Desktop, Claude Code or ChatGPT read granted local projects through a
    read-only MCP connection: install the `mcp` extra, create a connection in
    **Settings → Integrations**, paste the generated configuration, restart and
    ask. The AI can list and compare runs but cannot run, change or delete anything.

Claude Desktop and Claude Code can read a local Spectra Sherpa project through a
read-only connection. Claude can list your runs, compare validation errors and
explain diagnostics. It cannot run, change or delete anything.

Open **Settings → Integrations → Set up Connection** and select **Claude** or
**ChatGPT**. Keep Sherpa open while the desktop client reads the selected project.
Give each assistant its own pairing or fixed connection so you can revoke it
independently. If a legacy Windows plugin and Claude read the same credential,
they share access, expiry and audit history. Confirm a separate connection for
each app before retiring a shared grant.

For an installed ChatGPT project plugin on Windows, restart ChatGPT, open a new
local chat, click **+**, and select
**Sherpa Project** followed by your project number. In OSS Sherpa Desktop on
Windows, first-time users select an access level and expiry, then click
**Agree and install ChatGPT plugin for Project …**. Sherpa uses the installed
ChatGPT desktop CLI and its own bundled adapter. The credential is protected
for your Windows user. If setup fails, use **Retry plugin installation** after
addressing the message. The local browser Workbench retains manual setup.

## 1. Install the Claude adapter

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

## 2. Create a connection

For a managed connection, choose **Pair a new Claude with protected storage**,
select the project, access and expiry, then confirm. Under **MCP Connections**,
open **Protected adapter setup** for that assistant. Copy its configuration
once into your stdio client. For each additional project, select the existing
pairing in Sherpa and grant access. Match the ID beside the assistant name in
**MCP Connections** to the project grant and **Communications Log**. Two
Claude pairings can have different access to the same project.

Ask the assistant to list the projects it can read, then choose a project
and ask for its saved workflow sheets. If names repeat, use the project ID.
Each grant covers the project's current and future sheets at the chosen
access level. Revoking a project leaves the other grants in place.
Methods-only access reveals no project names or IDs.

If you use **Single-project setup**, select the project first. The remaining
steps describe this fixed connection. Choose what Claude can read:

| Choice | Claude can read |
|---|---|
| Analysis methods only | The catalog of processing and modelling nodes; nothing from the project |
| Methods and project summaries | Also the project's dataset and workflow summaries |
| Methods, summaries and run results | Also run settings, validation metrics, diagnostics and comparisons |

Raw spectra and sample identities are never shared, and the Data & Privacy
settings still apply. Choose an expiry, then select **Agree and create
connection**. You are agreeing that Claude sends what it reads to its AI
provider, Anthropic, to answer you.

## 3. Add the connection to Claude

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

## 4. Restart Claude and ask

Spectra Sherpa must be running. Restart Claude:

- **Claude Desktop:** quit it and open it again.
- **Claude Code:** start a new session.

Try this request after opening the project in Sherpa.

> Using Spectra Sherpa, list the runs in my project and compare their validation
> errors.

Expand **Communications Log** on the same page and click **Apply filters** after
asking your question. Use the project and connection filters to match the time,
operation and outcome. For duplicate single-project names, match the ID
suffix to the start of the client ID in **MCP Connections**.

## Review a published comparison

Ask Claude to get the **Öland Grassland PCA** template and show its expected
10 variance shares. Ask it to validate the planned template, then resolve any
settings, source, or population mismatch it reports. Start the workflow in
Spectra Sherpa. After it finishes, ask Claude to show the saved run's
expected and observed variance shares and the recorded result for each
component. Claude reads the saved report through the same connection.

## Renew or stop access

In **Settings → Integrations → MCP Connections**, find the project and check
the ID beside the assistant name before changing a grant.

- To extend an active or expired grant, select a duration under **Renew access
  for**, then click **Renew access** on that grant.
- To stop access to one project, click **Revoke** on its grant. The pairing
  keeps its other projects. Removing a configuration entry alone leaves the
  grant in Sherpa.
- To stop a managed pairing everywhere, click **Disconnect** beside the pairing
  and confirm **Disconnect from all projects**. Remove its entry from the
  assistant. Other pairings keep their grants.

## Troubleshooting

- **Claude does not show Spectra Sherpa tools.** Check that Spectra Sherpa is
  running on the port in the configuration, then restart Claude.
- **Claude reports that the adapter is not installed.** Install the adapter
  (step 1) into the Python shown in the configuration's `command`.
- **Every request is refused.** Check the grant status in **MCP Connections**
  and the project's sharing settings. Renew an expired grant. If access was
  revoked, grant it again only if you intend to restore it. A revoked fixed
  connection requires a new configuration.
