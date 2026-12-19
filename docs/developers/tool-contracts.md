# Tool contracts

`ToolDefinition` in `app/services/tools/schemas.py` owns tool interface metadata.
`ToolRegistry` owns registration under the existing `name`; Advisor names and
provider function-calling payloads keep their existing meaning.

The optional fields prepare explicit operation classification:

| Field | Meaning |
| --- | --- |
| `version` | Interface major.minor version, such as `1.0`; not the package version |
| `output_schema` | Declared JSON Schema for the handler result; declaration alone does not validate returned data |
| `mutation` | `read` inspects existing facts, `compute` performs computation, `write` changes durable application state |
| `disclosure` | Data classes a result may reveal: metadata, statistics, metrics, values, identifiers |
| `distribution` | Implementation distribution (`oss` or `pro`); not an entitlement grant |
| `mcp_name` | Proposed transport name; not a registered alias or automatic export |

Missing metadata means unclassified, not permitted. These declarations do not
authorize discovery, invocation, data disclosure or network access. Existing
scope, user and egress checks remain in force. Each transport must apply an
explicit operation allowlist and its own admission checks; it must not expose
the registry wholesale. Existing provider payloads omit these fields.

Registration rejects a duplicate `name` with `ValueError` before changing the
existing definition or handler. Callers must not rely on silent replacement.
Explicit unregistration remains available for lifecycle cleanup. This change
does not introduce registry freezing.

Contract declarations describe inputs, outputs and effects. They do not contain
agent procedures or supplied skill content. The local bridge and the MCP catalog enforce admission separately.

## Explicit catalog projection

`project_tool_catalog(registry, tool_names)` describes only the named selection.
An empty selection returns no operations. Missing registrations, incomplete
classification, duplicate identities and duplicate projected names raise
`ValueError`; no partial catalog is returned. Definitions are revalidated and
copied so a consumer cannot alter registration by editing the returned catalog.
Results are sorted by projected name, independent of selection order.

This helper does not invoke handlers, enforce actor/project permissions or
determine which operations a transport may expose. Calling code must supply a
reviewed selection and separately enforce admission. `tool_id` preserves the
existing registry identity; `name` is the declared transport name. Projection
does not install an alias in the registry or alter provider payloads.

The first classified operation is `list_node_types`, version `1.0`. Its result
describes installed catalog node types, not nodes saved in a workflow. An
unmatched category yields an empty list. Labels are presentation text and
descriptions are truncated to 120 characters; neither is a stable identifier.
Its output schema resides on the registration, beside its input schema.

Existing `list_nodes` and `describe_nodes` registrations remain distinct from
`list_node_types` and `describe_node`. The former have different inputs and
result fields. No automatic rename or bulk classification is applied. Other
operations require interface review before selection, including their units,
population roles, retention guarantees and refusal behavior where applicable.

## Registered inspection credentials

`inspection_grants.py` owns the credential lifecycle; `InspectionGrant` owns
its persisted record. Issuance requires a trusted, authenticated Workbench
actor with current project read access. A client label is display text only.
The returned random bearer secret is shown once; storage retains only its
SHA-256 digest. The generated client ID and project ID are bound to that secret.
The caller owns the transaction and must commit issuance or revocation.

Authentication refreshes the grant, active principal and existing project
access authority. Revoked, expired and mismatched credentials receive the same
refusal. The default lifetime is one day, capped at 30 days. The initial
disclosure classes are metadata, statistics and metrics; values and identifiers
cannot be granted through this interface.

Authenticate each request in a fresh transaction. The returned identity is a
per-request result, not a reusable authorization cache. A transport must also
enforce the reviewed operation allowlist, disclosure policy, resource limits
and call logging. Already admitted work is not cancelled by this lifecycle
service. No issuance, revocation or approval operation belongs in the agent's
tool catalog. Workbench connection UI and transport admission are separate
integration steps.

## Read-only navigation contract

The shared inspection registry currently exposes 17 operations. Each requires
a live project binding and metadata permission. The table gives the additional
authority used by each reader. A client label conveys no access.

| Reader | Evidence and additional checks |
| --- | --- |
| `list_node_types`, `describe_node_type`, `list_templates`, `get_template` | Installed methods and template definitions only |
| `validate_template_request` | Bound project. Data bindings also require project summaries, statistics and current data policy |
| `list_workflows` | Project summaries and workflow policy. Saved analysis sheets only, without run counts |
| `describe_dataset`, `inspect_workflow` | Project summaries, ownership and applicable data policy. Only the bounded project projection is available |
| `compare_models` | Project summaries and retained results plus scientific read access and metadata, metrics and statistics disclosure |
| `list_models`, `inspect_model` | Both project summaries and retained results, with current metadata, workflow and model policy |
| `list_runs`, `get_run`, `get_run_settings` | Retained results and current metadata, workflow and model policy |
| `get_results`, `get_diagnostics`, `compare_runs` | Retained results, metrics and statistics with current spectra policy. Both runs must be admitted for comparison |

`list_workflows` returns saved analysis sheets in tab order, including unexecuted
sheets. Temporary trial tabs and internal candidate authorities are excluded.
Names can repeat. Select a sheet by project and workflow ID, asking for clarification
when necessary. A null revision means the mutable graph has no verified pointer to
an exact snapshot. Never infer it from the latest run. Each `sherpa-navigation/1`
page contains up to 25 items and a next offset or null. The bridge also
enforces its 64 KiB response limit. Resolve each reference again under the
live grant. A page describes the workbook when read and may change after edits.

| Record | Identity within one Workbench |
| --- | --- |
| Project | Project ID |
| Sheet | Project and workflow IDs. Workbook order controls presentation only |
| Saved revision | Sheet plus workflow version record ID |
| Execution | Project and retained run IDs |
| Training step | Execution plus node ID. Include the response or output when comparing results |
| Saved model | Project and artifact UID. Resolve the recorded training step, sheet and revision independently |

Use `list_models` with an optional `workflow_id` or producing `run_id`.
Only active saved models with canonical artifact UIDs appear. A training
reference requires the same UID in the run's products and the retained
node output. A saved revision also requires that node in the recorded graph.
Use `compare_models` with two distinct `artifact_uids` in one project. Left and
right follow input order. Sherpa checks each retained graph, fit and response.
Single-response PCR and PLS with recorded units support calibration and uniquely linked held-out
evaluation. Missing or incompatible evidence yields no paired metrics. Check
fold evidence separately with `compare_runs`. Neither tool runs a workflow,
ranks models or qualifies a fit.

Use `inspect_model` with the exact `artifact_uid` for model type and verified
response names and units. Missing storage or unknown responses yield null
response metadata. An assessment or decision event records history only.
Check current qualification in Workbench before applying a model.
Neither reader returns model binaries, sample values or file locations.

A name, tab index or current graph cannot fill a missing historical link.
Return null for a missing link. Refuse a conflicting link. Read qualification
from the existing saved-model authority. Never load model arrays to list
artifacts, infer qualification from a name or treat a reference as a grant.
Project consent covers future saved sheets. A different project needs its own
grant. Legacy connections remain fixed to their original project.

## Local inspection connection control

The local bridge admits `list_node_types`, called directly through
its existing implementation. It returns an object with `items` and `next_offset`;
`offset` starts at zero and `limit` is 1–200 (default 200). This is installed public
node metadata, not project data. It does not invoke the tool registry dispatcher.
The two project readers below use their existing privacy policies and canonical
summaries. No skill content or execution is added.

In the local browser Workbench, Settings → Integrations manages connections for
the selected project. Creation requires acknowledgement that an external client
may send results to its AI provider. Each connection receives the chosen disclosure level, a client ID and a
one-time credential, expiring after the selected period. The UI keeps the secret in memory and discards it on project/account
changes or unmount; it is never stored in browser storage. Lost credentials must
be revoked and replaced. Connection and call-history lists show the latest 100
records. The packaged desktop interface does not expose this control: its
existing desktop-session protection remains required.

Control requests use ordinary Workbench identity plus
`X-Spectra-Workbench: inspection`, with a configured or same-origin loopback browser Origin when present.
An inspection bearer cannot invoke connection control. This is browser CSRF
protection, not isolation against another local operating-system process: local
Workbench mode already grants implicit identity to loopback callers.

`POST /api/v1/inspection/{project_id}/{client_id}/call` requires the inspection
bearer independently of implicit Workbench identity. The service authenticates
against fresh database state before reading and again before returning results,
so revocation or loss of project access during a read prevents disclosure.
The connection fixes the project. A template validation request must match that project. Nonlocal hosts
and nonlocal product modes are refused.

Requests are capped at 8 KiB with a five-second body deadline. Inspection
has four per-process worker slots, a five-second admission/read
budget, a 4,096-node catalog ceiling and a 64 KiB response ceiling. A timed-out
worker retains its slot until it exits. The HTTP operation has an additional
20-second deadline. These limits do not authorize costly statistics or workflow
execution. Failed authenticated admissions and successful reads retain local
project call outcomes without credentials, arguments or response contents;
unauthenticated requests cannot claim a project log identity. This history is
ordinary local storage, not tamper-evident commercial evidence. Cancellation,
the outer HTTP deadline and database failures may leave no outcome record; it
is not an exhaustive request audit. Deleting its
project also deletes its connection and call history.

## Project dataset and workflow summaries

`describe_dataset` accepts only an existing `dataset_id` registered in this
Workbench process for the credential's owner and project. It calls the existing
canonical tier-1 descriptor: shape, domain, spectral axis type, range and units,
signal units, processing state, recorded acquisition fields, the response (name,
type and units) and descriptive text.
It does not return raw values or sample labels, compute statistics, or interpret
scientific suitability. Unbound and other-project handles are refused. Registry
owner/project checks and the 16 MiB retained-object ceiling run before snapshot
copying. Process-local handles do not survive a Workbench restart; the ordinary
Workbench must register the dataset again.

`inspect_workflow` accepts only a `workflow_id` belonging to the same owner and
project. It returns the canonical saved-workflow summary (ID/name, node and edge
counts, distinct node types) and `steps`: every saved step in execution order
with its `node_id`, node type, label, input step ids and all of its settings,
with defaults resolved. File and storage locations are omitted. If one response
would exceed the size cap, its largest values report only their length, and
`limitations` names each one. The summary is a live read, not an immutable revision
snapshot, and steps are the current saved settings, not those of a past run.
Counts describe the saved graph, not an executed population or model quality.
Ceilings are 500 nodes and 1,000 edges. Results, exports and execution are
outside this operation.

Both readers require explicit project-summary consent when creating a new
connection. The checkbox is off by default. Existing credentials remain
catalog-only after upgrade; revoke and replace them to grant broader access.
Consent is persisted and checked before and after each read.

Both readers also require the connection's metadata disclosure and the user's
metadata-to-LLM-context permission. Workflow inspection also requires
workflows-to-LLM-context permission. In local mode, network egress is off by
default; the acknowledgement given when creating the connection is the consent
for that connection's reads, so egress need not be enabled globally. An explicit
`EGRESS_ENABLED` setting, an unavailable network runtime, and hosted deployments
keep the global switch, and explicit per-data-type denials always apply. Missing
fine-grained overrides use existing user defaults; policy lookup failures refuse
disclosure. Current identity, project membership,
object binding and privacy policy are checked again before returning results.
A privacy change during a read therefore prevents disclosure. Tool discovery
lists the supported interfaces, not a guarantee that the current privacy policy
allows each call. Clients cannot request a higher tier or full graph, supply a
project override, or dispatch arbitrary tool names.

## Retained-run navigation

Retained-run access has its own unchecked consent option when issuing a new
connection. Project-summary consent does not grant it. Existing credentials
remain unchanged on upgrade. The option covers reviewed run facts, retained
diagnostics and factual comparisons, excluding raw values and sample identities;
only operations in the tested closed catalog are callable. Navigation reads are:

- `list_runs`: newest-first navigation, with an ID tie-breaker, `limit` 1–25
  (default 10), and `offset` 0–4,096. The response has `runs` and `next_offset`.
  Optional `workflow_id` filters before pagination within the granted workbook.
  Missing, inaccessible and unexecuted sheets yield the same empty page.
- `get_run`: one `run_id` returns the same canonical navigation object as the
  Workbench Runs list. It does not return result values or diagnostics.
- `get_run_settings`: one `run_id` returns every step the run executed, in
  execution order, with its `node_id`, node type, label, input step ids and all
  the settings it ran with (defaults resolved), taken from the run's retained
  record rather than the current workflow. Node ids match those in
  `get_results` and `get_diagnostics`. File locations are omitted, and a response
  over the size cap trims only its largest values and names them in
  `limitations`. Use `describe_node_type` for what each setting means.
  A setting whose declared use condition (`visible_when`) is not met by the
  step's other settings is moved to `inactive_settings` with the reason, for
  example a manual latent-variable count under automatic selection. Values
  chosen while the run executed are not settings; `get_diagnostics` reports them.

Run IDs, artifact lifecycle UIDs, saved names, status, kind, timestamps and labels
retain their existing Workbench meaning. A completed status is not scientific
validity or proof of complete evidence. Workflow names are resolved only within
the run's existing owner/project boundary. Unbound historical runs are refused;
current workflow membership cannot invent their original project identity.

Both reads require metadata disclosure and current metadata, workflow and model
permissions to LLM context, in addition to the global egress switch and explicit
retained-result consent. A page's returned object identities are rechecked before
disclosure, so moving a run out of scope during the read refuses the response.
Queries select navigation columns only; scientific JSON, parameter snapshots,
diagnostics and retained files are not loaded. Each text/JSON field is bounded
to 2,048 characters in the database query before decoding, with oversize refusal
rather than silently truncated facts. The existing 64 KiB response and concurrency
limits also apply. Pages are live navigation, not immutable revision snapshots.

## Retained scientific facts

`get_results(run_id)` projects supported saved regression statistics through the
existing Workbench summary authority. Calibration, cross-validation, held-out
and unqualified evaluation roles stay distinct. Target units preserve recorded,
missing or ambiguous state. Validation metrics are retained canonical outputs;
reference means are descriptive arithmetic on complete retained values. The
reader does not refit or reconstruct validation metrics. This interface currently
also includes exact retained canonical classification contracts. Their train,
CV and test split labels remain distinct; a split label does not establish
independent validation. Unqualified legacy accuracy fields are not promoted
to performance claims. Class labels and confusion-matrix observation identities
are withheld. This is not every result family or validation claim.

`get_diagnostics(run_id, node_id, response_index=0)` projects whole-population
saved PCA/PLS/PLS-DA diagnostic facts through the existing public diagnostic authority.
Quartiles use linear interpolation within each finite execution population.
For a PLS step with a retained component curve, `calibration.selection.*` facts
report the latent variables the model used and how they were chosen (manual or
the automatic rule with its fold count), and `calibration.curve.lv_<k>.*` facts
give RMSEC, RMSECV and Q² per latent-variable count for the requested response.
The curve is development tuning on calibration samples; fold membership is not sent.
PCA screening and PLS residuals retain their different meanings; screening does
not identify a cause. Missing/unverified or unsupported receipts are explicitly
unavailable. No observation IDs, sample aliases, per-observation values,
variable profiles, current review decisions or private interpretation are sent.
PLS-DA uses the same retained receipt/fitted-state validation as the public
saved-model view. This run reader does not claim custody of a published model
artifact. Its predictor screening describes calibration observations, not
held-out classification performance or prediction correctness.

Match a load step to its population by run and node ID. Where present,
`settings.target_authority.source_digest` binds the response to a source file,
scientific collection or collection manifest. The `source_digest` in
`retained_context.source_populations` covers the loaded scientific data,
custody and source binding before workflow exclusions. A different file ID
can change that digest even when the file bytes match. Never substitute one
digest for the other.

Result context includes the recorded graph digest, workflow locator, typed
retention inventory and source-population exclusion counts from the existing
public authority. The source scope is before branch filtering; no current
editor state is substituted. Inventory state is recorded metadata, not a
guarantee that every file remains available. Current classification read gaps
are explicit; paths and free-form failure messages are withheld. Missing source
coverage is reported and unavailable counts remain null, never zero.

Both operations require metadata, metrics and statistics disclosure classes,
retained-result consent, and current metadata/workflow/model/spectra privacy to
LLM context. New Workbench connections receive these classes only when retained
results are selected. Earlier metadata-only credentials are unchanged and must
be replaced with a newly consented connection for numerical inspection. Every
read repeats scope and privacy checks before disclosure and refuses changed
retained metadata. Existing OSS held-out inspection remains available; commercial
holdout-release policy is a separate admission requirement.

Metadata fields are capped at 256 Ki characters in the database before JSON
parsing, retention inventories at 128 outputs, cumulative file reads at 64 MiB,
and responses at 64 KiB. File reads retain owner/checksum/format verification.
A budget failure cannot be swallowed into a successful partial summary. Saved
report rows/settings, raw scientific arrays and free-form annotations are not
forwarded. An unavailable result never means zero error or a population of zero.

## Optional MCP stdio adapter

Install `spectra-sherpa[mcp]` in the same environment as Workbench. For a
managed identity, choose **Settings → Integrations → Set up Connection**,
select the assistant, pair a new installation and explicitly grant a project.
Adding a project uses that pairing ID. Grants cover current and future sheets
within the chosen disclosure level and lifetime. Use separate pairings for
different assistants. Existing shared JSON credentials must be revoked and
replaced explicitly to obtain independent control.

Under **MCP Connections**, open the assistant’s protected adapter setup.
The generated command uses `mcp --pairing-id PAIRING_ID`. This managed local
catalog adds one read operation, `list_projects`. It returns a live page of
project IDs and names (default 10, maximum 25) ordered by ID. Methods-only
grants do not appear. Adding or revoking a project requires no client edit.
A disconnected pairing or one without a live grant cannot read the catalog.

Supply the selected integer `project_id` on every project operation, including
`list_workflows`, `list_models`, `inspect_model`, `list_runs` and template validation. Only node and template
catalog reads are independent of project selection. A name, current tab or
previous read cannot select a project. The local pairing endpoint checks
the grant again before releasing evidence. The communications log records
discovery against the returned grants without storing their names or results.

Older `--pairing-id PAIRING_ID --project-id PROJECT_ID` launches stay fixed.
To opt into discovery, replace the old adapter entry with the protected
configuration once. Fixed JSON credentials cannot discover other projects.
The managed configuration contains no bearer secret. The
adapter reads the credential and original destination from the operating
system store. The local browser binding needs its original port. Desktop
profiles rediscover the pinned loopback TLS endpoint on each request.

Only native macOS Keychain, Windows Credential Manager and Linux Secret
Service backends are requested. Native support requires separate platform
qualification. Unavailable protection refuses setup and adapter startup.
Disconnect invalidates every linked grant before attempting credential
removal. Revoke an individual grant to leave other projects available.
Pairing and grant changes are local Workbench actions outside MCP.

### Existing single-project setup

The base
installation does not include the MCP SDK. Start the local browser Workbench,
select a project, and create a connection in Settings → Integrations → Set up
Connection. That page reports whether the adapter is installed, offers three nested
access levels (methods; plus project summaries; plus retained run results), and
after issuance shows a Claude Desktop `mcpServers` entry and a Claude Code
`claude mcp add` command with this installation's Python, Workbench loopback URL,
project ID, client ID and credential filled in. The user procedure is
[Connect Claude to a Local Project](../onboarding/connect-claude.md).
`GET /inspection-setup` (local loopback Workbench control only) supplies the
launch command (`sys.executable -m spectra_sherpa mcp`), the loopback URL and
whether the MCP SDK is importable; it carries no credential.
Any other stdio client can be configured to run:

```text
spectra-sherpa mcp --workbench-url http://127.0.0.1:8000 --project-id PROJECT_ID --client-id CLIENT_ID
```

Provide the one-time credential in the child process environment as
`SPECTRA_INSPECTION_CREDENTIAL`. Keep it out of command arguments and version
control. A different environment variable name can be selected with
`--credential-env`; the adapter does not load `.env` files. The URL must use an
HTTP loopback IP (`127.0.0.1` or `::1`), with the actual Workbench port. Proxies,
redirects, remote hosts, URL credentials and arbitrary API paths are refused.

The adapter advertises the [reviewed operations](#read-only-navigation-contract).
Input and output meanings come from reviewed tool contracts
and bounded bridge argument models. The node catalog response wraps the
existing array as `items` plus `next_offset`; project readers return their
existing summary objects. Input lines are
limited to 16 KiB before JSON-RPC parsing; bridge requests and responses retain
the limits above. Normal startup messages do not enter protocol stdout.

A handshake's client name grants no authority. Tool listing checks the live
Workbench credential; each call repeats admission in Workbench. Existing
connections survive Workbench restart, while revocation remains effective after
restart. During initialization, the local adapter explains how to resolve
ambiguous names and trace a saved model to the run and node that trained it.
Managed connections describe project discovery. Fixed connections stay within
their configured project. These instructions contain no project records or
credentials and confer no access.

The adapter advertises two generic guidance prompts,
`sherpa_calibration_journey` and `sherpa_reading_run_evidence`, which explain
how to use the read operations soundly and grant no authority. It advertises no
resources, licensed skills or write tools, and supplies no workflow creation or
execution instructions.

A fixed-project stdio adapter sends `X-Sherpa-Inspection-Schema: 2` to
Workbench. An existing v0.7.8 adapter sends no schema header and validates
closed response objects. For that route, Workbench returns the earlier
`get_run_settings` and `get_results` fields. Update the adapter to see variant
parent IDs, study links, extended population details and study comparisons.
Managed project discovery uses the current schema. The header selects a
response format only. Workbench checks the full retained evidence and the
current grant for both formats.

Compatibility must be reported by executed client/version and artifact. The
qualification harness `scripts/qualify_mcp_install.py` exercises the MCP Python
SDK against an installed wheel and records startup, stdio reads, write refusal,
and restart/revocation results. It does not establish compatibility with other
AI applications or evaluate an AI model's scientific reasoning. Public CI runs
this probe on Ubuntu for PRs and on Linux, Windows and macOS for manual, weekly
and main-branch qualification. Desktop packaging remains outside this probe.


### Consented two-run comparison

`compare_runs` accepts exactly two distinct runs in the connected project and
requires retained-result consent plus metadata, metrics and statistics disclosure.
It uses the existing OSS scientific-comparison authority for each calibration,
training-CV, held-out and outlier-challenge role. The response preserves
comparability states, supported scalar metrics and nullable population counts.
Different populations or folds cannot become comparable because their scores match.
`setting_differences` lists visible differences in recorded settings between the two
runs, matched by step id (`left` is the first run; a step in only one run has a
null `setting`), including inactive settings. The limitations flag missing
definitions, saved fallback settings and omitted values. A partial comparison
retains known differences and returns null when none can be verified. Only a
complete comparison can return an empty list. Matching settings alone cannot
establish equal inputs or populations. Saved output digests also cover per-run identifiers and
timestamps, so equal data can have different digests.

Both runs are authorized and their bounded evidence snapshots are checked before
and after reading. A combined64MiB retained-file budget and the bridge's response,
time and concurrency limits apply. Source diagnostics used by the existing
authority are bounded and included in snapshot identity. Sample identities, raw
values, dataset-use payloads and free-form reasons are withheld. Detailed evidence
remains available in Workbench; no private Advisor interpretation is reused.

This operation does not choose ambiguous outputs, recommend a winner, qualify
classification ranking or change runs. Existing OSS holdout inspection remains
available; commercial decision-freeze/exposure controls are a separate feature.

### Pilot study identity in saved results

Local read-only `get_results` may return `retained_context.study_binding` for Fruit PCR,
Öland PCA and the fixed Anton 532 replay. Match the template ID, revision and scientific SHA-256, dataset ID,
version and source SHA-256, source node and claim ID and revision to the saved
definition in the JSON report. Use the run ID and graph digest for the execution.
Anton uses the evaluation node itself as its source. Its dataset revision is
the observation deposit commit. The source digest covers the original bundled
member before fold annotation. The saved output separately identifies the
publisher fold file. The binding records provenance only. Read the comparison for the actual outcome
and its limits. A missing or null binding means no verified link. Never infer it
from a sheet name, an earlier run or a parent model. This adds no grant or action.
