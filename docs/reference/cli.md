# Command line and environment

!!! abstract "Summary"
    Every `spectra-sherpa` command and option in 0.7.9, and the environment
    variables the local package reads. Run `spectra-sherpa --help` or
    `spectra-sherpa COMMAND --help` for the same list from your installation.

## Start the Workbench

```bash
spectra-sherpa [--host HOST] [--port PORT] [--data-dir PATH] [--no-browser]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--host` | `127.0.0.1` | Address the local server binds to. Keep the default unless you know why you need another. |
| `--port` | `8000` | Port for the Workbench. If it is in use, startup stops and leaves the other service running; choose another port. |
| `--data-dir` | `~/.spectra_sherpa` (`data/` in a source checkout) | Where projects, datasets, runs and logs are stored. |
| `--no-browser` | off | Do not open a browser tab on start. |
| `--reload` | off | Restart on Python file changes; for development only. |
| `--version` | — | Print the installed version and exit. |

## Commands

| Command | What it does | Guide |
| --- | --- | --- |
| `spectra-sherpa mcp` | Serves the read-only MCP connection over stdio for an AI client. Requires the `mcp` extra. | [Connect Claude](../onboarding/connect-claude.md) |
| `spectra-sherpa nodes check SOURCE` | Loads a custom-node source and runs each node once on a bundled example dataset. | [Custom nodes](../developers/custom-nodes.md) |
| `spectra-sherpa prepare-measurements` | Prepares one measurement step with separate reference values as a portable dataset. | [Import a measurement step](../workflows/import-measurements.md) |
| `spectra-sherpa object inspect PATH` | Inspects a `.sherpa` object offline. | [Reports and exports](../workflows/reports-exports.md) |
| `spectra-sherpa object validate PATH` | Validates a `.sherpa` object offline. | [Reports and exports](../workflows/reports-exports.md) |
| `spectra-sherpa object export PROJECT_ID OUTPUT` | Exports a project from a running Workbench. | [Reports and exports](../workflows/reports-exports.md) |
| `spectra-sherpa object import PATH` | Imports a `.sherpa` object into a running Workbench. | [Reports and exports](../workflows/reports-exports.md) |
| `spectra-sherpa serve-model WORKFLOW_ID` | Runs a headless prediction server for a deployed workflow, on port 8001 by default. It binds to all network interfaces unless you pass `--host 127.0.0.1`. | [Model artifacts](../architecture/model-artifacts.md) |
| `spectra-sherpa campaign-review download` | Downloads a signed, data-free Campaign Review Package from a hosted server. | [Campaign Review Package](../onboarding/python-canonical-workflows.md#campaign-review-package-inspect-reproduce-compare) |
| `spectra-sherpa campaign-review inspect PACKAGE` | Verifies and renders a Campaign Review Package's decision chain, with no account. | [Campaign Review Package](../onboarding/python-canonical-workflows.md#campaign-review-package-inspect-reproduce-compare) |
| `spectra-sherpa campaign-review reproduce PACKAGE FIXTURE` | Recomputes validation and application with an independently supplied public fixture. | [Campaign Review Package](../onboarding/python-canonical-workflows.md#campaign-review-package-inspect-reproduce-compare) |
| `spectra-sherpa prewarm-hitran-synthesis` | Fills the local HITRAN synthesis spectrum cache. Requires the `hitran` extra and a HITRAN API key. | [Reference libraries and synthesis](../workflows/references-synthesis.md) |

### `mcp` options

| Option | Default | Meaning |
| --- | --- | --- |
| `--project-id` | required | The project the connection was created for |
| `--client-id` | required | The connection's client ID, shown when you create it |
| `--workbench-url` | `http://127.0.0.1:8000` | The running Workbench to read from |
| `--credential-env` | `SPECTRA_INSPECTION_CREDENTIAL` | Environment variable that holds the connection credential |

You rarely type these: the Workbench fills them into the configuration it gives
your AI client.

### `prepare-measurements` options

All options except `--annotation` are required.

| Option | Meaning |
| --- | --- |
| `--spectra` | Target-free spectral dataset |
| `--measurements` | Measurement metadata CSV |
| `--references` | Separate reference-response CSV |
| `--measurement-column` | Column that identifies each measurement in both tables |
| `--specimen-column` | Column that identifies the experimental unit; mapped to `specimen_id` |
| `--step-column`, `--step` | Column naming the measurement step, and the exact step to keep |
| `--target`, `--target-units` | Response column and its units |
| `--annotation` | Metadata column to keep; repeat for several |
| `--output` | New portable dataset JSON path |

### `object` and `campaign-review` options

`object export` and `object import` take `--api-url` (default
`http://127.0.0.1:8000`) and `--token` for authenticated servers.
`campaign-review download` requires `--api-url`; it reads its bearer token from
`SPECTRA_SHERPA_TOKEN` unless told otherwise. `inspect` and `reproduce` accept
`--report PATH` for a machine-readable report.

## Environment variables

| Variable | Read by | Meaning |
| --- | --- | --- |
| `DATA_DIR` | Workbench, desktop app | Data directory; overrides the default. The command-line `--data-dir` does the same. |
| `CHAT_ENDPOINT_PROVIDER` | Local AI chat | `openai_compatible` (default), `anthropic` or `ollama` |
| `CHAT_ENDPOINT_URL` | Local AI chat | Provider base URL |
| `CHAT_ENDPOINT_KEY` | Local AI chat | API key; not needed for Ollama or a local OpenAI-compatible server that you allow |
| `CHAT_ENDPOINT_MODEL` | Local AI chat | Provider model identifier. At a known provider the default is this release's model |
| `SPECTRA_BYOK_CONTEXT_TOKENS` | Local AI chat | Context length of your model. Without it, Sherpa assumes 4,096 tokens for Ollama and lets hosted providers enforce their own |
| `CHAT_ENDPOINT_ALLOW_PRIVATE` | Local AI chat | `true` allows a private or loopback endpoint, such as a local Ollama server |
| `SPECTRA_SHERPA_ALLOW_PRIVATE_LLM_ENDPOINTS` | Local AI chat | Broader, process-wide compatibility override for private endpoints; prefer `CHAT_ENDPOINT_ALLOW_PRIVATE` |
| `HITRAN_API_KEY` | `prewarm-hitran-synthesis` | HITRAN key when `--api-key` is not given |
| `SPECTRA_INSPECTION_CREDENTIAL` | `mcp` | Connection credential, supplied by your AI client's configuration |
| `SPECTRA_SHERPA_TOKEN` | `campaign-review download` | Bearer token for the hosted server |

Local AI chat settings can also be entered under **Settings → API Keys**. See
[Scientific assistance](../onboarding/scientific-assistance.md) for what chat
does with them, and [Local OSS and hosted boundaries](../introduction/cloud-vs-local.md#ai-use-and-byok)
before enabling a private endpoint.

## Optional extras

Name extras when you install, for example `"spectra-sherpa[scp,mcp]"`.

| Extra | Adds |
| --- | --- |
| `scp` | SpectroChemPy for EFA, MCR-ALS and SIMPLISMA |
| `hitran` | HITRAN/HAPI clients for line-by-line gas-phase synthesis |
| `nist` | Live NIST WebBook search and acquisition |
| `mcp` | The adapter for `spectra-sherpa mcp` |
| `postgres` | PostgreSQL and a production server host, for operators |

See [Install and first run](../onboarding/local-30-minutes.md) for installation
routes.
