# v0.7.10 · Runs and read-only inspection acceptance plan

Draft regression specification for the local Workbench. These are expected outcomes to implement and test. Follow the [scientific authorities](../docs/AUTHORITIES.md) and [result surface contract](../docs/developers/scientific-result-surface-contract.md). Use synthetic fixtures in automated tests and the bundled CGL NIR Casein workflow for the end-to-end check. Record the actual build and generated run IDs.

## Comparison fixture

Hold the source, response (Casein, wt %), 174 calibration and 57 held-out rows, order and split assignments fixed. Use identical preprocessing settings wherever a step repeats. Save and reopen these seven PLS runs. The nested path is a side branch with multiple repeats.

| ID | Before split | Nested branch |
|---|---|---|
| A | SNV | No |
| B | SNV and first derivative | No |
| C | SNV and second derivative | No |
| D | Raw | No |
| E | Raw | Yes |
| F | SNV | Yes |
| G | SNV and second derivative | Yes |

1. Compare all 21 unordered pairs for calibration and held-out separately. Check values against each retained result and recalculate deltas in the displayed order. Prove raw registered identity, then verify the recorded row-preserving chain, effective parameters, axes, target, membership and split input digest. Refuse changed rows, split, source, target, axes, parameters, unsupported learned transforms and tampering. Matching row counts alone prove nothing.
2. When pairing fails, keep individually verified values and units visible. Suppress only unsupported claims and deltas. Each section explains its own missing evidence. Missing training CV cannot invalidate a verified held-out comparison.
3. Exercise component-selection CV from the retained PLS curve and repeated nested CV separately. Require matching protocol, roles, repeat and fold identities before pairing. Preserve recorded summaries when that proof is unavailable. Never subtract across protocols or mistake step-level CV for validation of learned upstream preprocessing.

These are software comparisons. Reusing an existing test population cannot establish independent generalization.

## Local read-only MCP

4. Verify diagnostics on a raw run, a sample-local transformation chain and a model with an independent nested branch. Trace actual dependencies. Reject an unverified input or an altered branch feeding the model.
5. Exercise every advertised local inspection tool through the project-paired entry point with valid in-scope arguments, including `examine_dataset` and `query_dataset`. Require successful reads on populated fixtures. Reject malformed arguments, another project, stale grants and unknown operations. Assert discovery exposes no write, run or approval tools.
6. Compare `get_results` component RMSECV with Inspect. Check that `get_run` includes the ordered steps before the split and their position. Reopen and repeat without relying on the active editor.

## Inspect, History, Compare and Batch

7. Preserve response names and units across nested CV, repeated CV and reopening.
8. Check titles, legends, unit duplication and residual reference lines at 1440 and 390 pixels. Keep reference lines clear of data labels.
9. Record the agreed residual and bias sign convention before changing presentation. Use a known positive error and its inverse. Verify chart, tooltip and reported mean agree without rewriting saved numbers.
10. Copy a workflow repeatedly. Confirm short unique names and stable run and workflow numbers in Compare and Batch.
11. Verify unsaved-state layout, new node visibility, action-menu rename and editing-time notifications.
12. Repeat refresh after a completed run. Check automatic component selection, retained effective settings and curve availability. Record intermittent symptoms separately from reproduced failures.

For each check record input, expected outcome, observed outcome, test reference and remaining limitation. Resolve 1–10 before acceptance. For 11–12, fix or link a scoped follow-up with reproduction evidence and a reason. Preserve privacy, existing drift refusals and the read-only tool surface.
