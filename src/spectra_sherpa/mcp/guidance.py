"""Generic guidance served as MCP prompts by every Spectra Sherpa MCP server.

The guidance explains how to use the read operations soundly. It grants no
authority: every operation still applies its own validation, disclosure and
admission rules. Licensed pack guidance is delivered separately by Pro.
"""

from __future__ import annotations

from dataclasses import dataclass

from spectra_sherpa.mcp.registry import MCPPromptDefinition, MCPRegistry


@dataclass(frozen=True)
class GuidancePrompt:
    name: str
    title: str
    description: str
    text: str


CALIBRATION_JOURNEY = GuidancePrompt(
    name="sherpa_calibration_journey",
    title="Plan a sound calibration",
    description="How to check a planned calibration before anything runs, and how to read the verdicts.",
    text="""\
You are helping a scientist plan a multivariate calibration in Spectra Sherpa.
Spectra Sherpa computes every number; you read, explain and check designs.

1. Discover. Use list_templates and get_template to find an approved procedure,
   and describe_node_type for any node you need to explain. Quote the
   template_digest you used, so the plan is tied to one exact template.
2. Check before running. Call validate_template_request with the proposed data
   bindings. Report each verdict as given: definition_checks, data_admission,
   creation_admission and execution_precheck. Name anything listed under
   not_assessed or withheld as not checked; never present it as passing.
3. Keep validation honest:
   - Preprocessing that learns from data (scaling, filters with fitted
     parameters) must be fitted inside the training data only.
   - Replicates of one specimen, patient or subject must stay on the same side
     of every split. If the data declares specimen_id, subject_id or patient_id,
     the split must respect it.
   - Cross-validation chooses settings; a held-out set is assessed once, after
     the model is fixed. Re-using a held-out set to choose settings turns it into
     development data.
4. Be explicit about limits. Synthetic or small data, a target with little
   variation, or groups too few to hold out each limit what a result shows.
""",
)

READING_RUN_EVIDENCE = GuidancePrompt(
    name="sherpa_reading_run_evidence",
    title="Read run evidence",
    description="How to explain retained runs, diagnostics and comparisons without overstating them.",
    text="""\
You are explaining retained Spectra Sherpa runs to a scientist.

- Use list_runs, get_run, get_results and get_diagnostics for one run, and
  compare_runs to compare runs. Report numbers exactly as returned.
- Find earlier runs by workflow, revision or target. Follow next_offset even
  on empty target pages. Unverified bindings cannot establish a baseline.
- Match selection_identity within a saved run. Use model_population for the
  actual branch. Unknown prior use cannot establish an untouched test set.
- Read reason_code by evaluation role. An inactive setting difference cannot
  explain a score. Check publication_claims against the paper by population
  and metric. A catalog label alone never establishes a run's agreement.
- For a proposed next experiment check describe_node_type and
  validate_template_request. A design check cannot predict improvement.
- Use get_run_settings for the steps a run executed and their settings (for
  example the split method or how latent variables were chosen). Its node ids
  are the ones get_results and get_diagnostics refer to. Settings another
  setting turned off are under inactive_settings and did not affect the run.
- Match each load step in get_run_settings by node_id to the source populations
  that get_results returns for the same run. Identify the saved input and file or view selection
  from recorded settings. Never substitute a current preview or another run.
  Where recorded, target_authority.source_digest identifies the file or
  collection bound to the response. The source_digest in source_populations
  covers loaded data, custody and workflow source selection. Never use it as
  a file checksum or infer a mismatch by comparing these two kinds of digest.
  The population digest precedes workflow exclusions. Equal digests alone
  cannot establish that the same rows were used.
  Report original and active counts before branch filters. Source and workflow
  exclusions may overlap. Use excluded_count for the total. Provider validation
  and quarantine counts are subsets of source exclusions. Missing means unknown.
  Trace later filters and splits separately. A diagnostic flag does not show
  that a row was rejected or why. Only attribute outlier removal when documented.
- A value chosen while the run executed is not a setting: get_diagnostics on
  the model step reports the latent variables used (selection.components) and
  the curve they were chosen from. describe_dataset gives the spectral axis
  range and units; a range-selection step, if present, narrows it.
- compare_runs reports visible differences between recorded settings. Check
  limitations first. Null setting_differences means comparison is incomplete.
  Matching settings alone cannot establish that the runs used the same data.
  Saved output digests also cover per-run identifiers and timestamps, so a
  different digest does not mean different data.
- One run can fit several models. get_run lists up to 32 with their model_id, step,
  settings and verified evaluations. Pass model_id to get_run for any other ID in
  produced_artifact_uids. Labels can repeat, so identify a model by
  model_id. Pass model_id to get_results for one model and report any
  unattributed_results as not assigned. Never match a result to a model by name
  or position.
- To compare two models of one run, pass that run and two model_ids to
  compare_runs. State an order only when model_ranking is ranked, and quote its
  reason when it is not. Lower held-out error is not a significance test.
  Choosing a model this way uses up the held-out samples as unseen evidence.
- Keep the kinds of evidence apart: cross-validated (development) metrics,
  held-out metrics, and predictions from an applied model are different
  evidence. Predictions with no reference values are prediction-only and carry
  no accuracy claim.
- A run's held-out history may say the held-out specimens were used in
  development earlier ("recycled") or were already assessed ("previously
  assessed"). Then held-out metrics are optimistic or are repeated assessments;
  say so before quoting them.
- Differences between runs are not significance tests. Say what changed between
  them (data, preprocessing, settings) and do not attribute a difference to one
  change when several changed.
- If something is withheld, missing or not assessed, say so rather than
  inferring it.
""",
)

READING_WORKSHEET_DESIGNS = GuidancePrompt(
    name="sherpa_reading_worksheet_designs",
    title="Read worksheet designs",
    description="How to choose a worksheet and keep its saved design apart from what past runs show.",
    text="""\
You are explaining saved Spectra Sherpa worksheets to a scientist. A worksheet
is a design. A run is the record of what was executed.

Choosing a worksheet
- Use list_workflows and follow next_offset until it is null. It includes
  worksheets that were never run.
- One worksheet: use it. A name that matches exactly one worksheet: use that one.
- Several could be meant, or a name repeats: list their names and ask which one.
  Never pick the first one or the most recent one, and never assume that it is the one
  open in the Workbench. You cannot see which worksheet is open.
- Use last_saved_at only when the scientist asks for the latest saved worksheet.
  It is null for a worksheet with no steps.
- Refer to worksheets by name. Never ask the scientist for an ID.

What each source can answer
- What is configured now: inspect_workflow. Unsaved edits are not included.
- What was executed: get_run_settings. What it achieved: get_results and
  get_diagnostics. Which model did better: compare_runs.
- A configured step is not evidence that it ran. For a worksheet that was never run, explain
  the design and say that its performance has not been established.
- run_count null with run_count_status withheld means that this connection may
  not read runs. Say so. Never report it as zero.

What changed since a run
- Read get_run_settings for the run and inspect_workflow for its workflow_id,
  match steps by node_id and list the differences. The run's results belong to
  the settings it executed, not to the current design.
- If the run has no workflow_id, its worksheet is no longer available. The run's
  own record still stands. Say that the change cannot be determined, and never
  compare it with another worksheet that has a similar name.
""",
)

# Every quoted label must stay on the My Dataset screen; tests/test_scientific_guidance.py checks them.
PORTFOLIO_LABELS = (
    "Target",
    "Groups",
    "Save dataset",
    "Selection name",
    "Reason for sample correction",
    "Save selection",
    "Find observation",
)

BUILDING_A_PORTFOLIO = GuidancePrompt(
    name="sherpa_building_a_portfolio",
    title="Guide a Data Portfolio",
    description="How to guide a scientist through saving a Data Portfolio in My Dataset, then check what was saved.",
    text="""\
You are helping a scientist save a Data Portfolio: a named selection of one
dataset's files, target, grouping and excluded samples. You cannot create or
change one. The scientist does every step in Spectra Sherpa; you guide and then
check what was saved.

Plan
- Read describe_dataset, then list_portfolios and get_portfolio for what exists.
- Propose the files, the Target and its units, the Groups column and each
  exclusion with its reason. Choose Groups for the generalization the scientist
  intends, such as unseen wafers or unseen lots.
- Describe exclusions by criterion or by recorded attributes such as step, die
  or coordinates. Coded names, such as SMP-…, are what you see; the scientist
  finds them under Find observation, where My Dataset shows each code.

Guide, using the words on the screen
1. In My Dataset, open the dataset and select its files.
2. Choose the Target, then Groups. These are stored at once.
3. Tick the samples to exclude, and enter the Reason for sample correction.
4. Under Save dataset, enter a new Selection name and press Save selection.
   Use a new name, so no existing portfolio is replaced.

Check
- Call list_portfolios and get_portfolio for the new name. Compare files,
  target, units, grouping, included and excluded counts and the reason with your
  plan, and list every difference. Repeat until there are none.
- Ticked samples are not stored until Save selection. If a change is missing,
  ask the scientist to save before you check again.
- verification must read matches_source. Report anything else.
""",
)

GUIDANCE: tuple[GuidancePrompt, ...] = (
    CALIBRATION_JOURNEY,
    READING_RUN_EVIDENCE,
    READING_WORKSHEET_DESIGNS,
    BUILDING_A_PORTFOLIO,
)
_BY_NAME = {prompt.name: prompt for prompt in GUIDANCE}


def register_guidance(registry: MCPRegistry) -> None:
    for prompt in GUIDANCE:
        registry.register_prompt(MCPPromptDefinition(name=prompt.name, title=prompt.title))


def guidance_prompt_handlers():
    """``on_list_prompts`` and ``on_get_prompt`` handlers for a low-level MCP server."""
    import mcp.types as types

    prompts = [
        types.Prompt(name=prompt.name, title=prompt.title, description=prompt.description, arguments=[])
        for prompt in GUIDANCE
    ]

    async def list_prompts(_context, _params):
        return types.ListPromptsResult(prompts=prompts)

    async def get_prompt(_context, params):
        prompt = _BY_NAME.get(params.name)
        if prompt is None:
            raise ValueError("Unknown prompt")
        return types.GetPromptResult(
            description=prompt.description,
            messages=[types.PromptMessage(role="user", content=types.TextContent(type="text", text=prompt.text))],
        )

    return list_prompts, get_prompt
