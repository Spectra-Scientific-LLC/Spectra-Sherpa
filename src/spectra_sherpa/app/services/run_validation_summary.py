"""Readable saved-run facts. Never substitute current editor state or infer scope from metric names."""

from __future__ import annotations

import hashlib
import json
import math
from functools import partial
from typing import TYPE_CHECKING, Any

from spectra_sherpa.app.schemas.run_evidence import RunEvidence
from spectra_sherpa.app.services.dag.node_base import node_registry
from spectra_sherpa.app.services.dag.nodes.classification.plsda_permutation import validated_permutation_scores
from spectra_sherpa.app.services.dag.out_of_fold_evidence import validate_out_of_fold_evidence
from spectra_sherpa.app.services.run_output_retention import read_output
from spectra_sherpa.core.target_units import TargetUnits, resolve_response_units, resolve_target_units
from spectra_sherpa.sdk.validation_reporting import regression_reporting_notes

if TYPE_CHECKING:
    from spectra_sherpa.app.services.run_population_summary import RetainedDefinitionRead


class ValidationReadBudgetExceeded(ValueError):
    """Stop the read at its global cap; never continue to later records."""


class SplitPlanIntegrityError(ValueError):
    """Retained split contents do not establish their claimed identity/population."""


def _split_summaries(run: Any, definition: dict, *, on_read_error=None) -> list[dict]:
    evidence = RunEvidence.model_validate(run.evidence_completeness)
    if evidence.qualification != "qualified":
        return []
    summaries = []
    budget = 16 * 1024 * 1024
    for node in definition.get("nodes", []):
        if node.get("node_type") != "data.train_test_split":
            continue
        identifier = node["node_id"]
        try:
            for item in evidence.outputs.get(identifier, {}).values():
                if item.state != "exact" or item.storage != "file" or not item.byte_count:
                    continue
                budget -= item.byte_count
                if budget < 0:
                    raise ValidationReadBudgetExceeded("Split summary read budget exceeded")
                value = read_output(run.user_id, item)
                if not isinstance(value, dict) or value.get("type") != "SherpaDataset":
                    continue
                entries = [
                    entry
                    for entry in value.get("provenance", [])
                    if entry.get("op_id") == "data.train_test_split" and entry.get("node_id") == identifier
                ]
                if not entries:
                    continue
                plan = entries[-1].get("parameters", {})
                if plan.get("schema") != "spectrasherpa-split-plan/2":
                    continue
                unsigned = {key: value for key, value in plan.items() if key not in {"split", "digest"}}
                digest = hashlib.sha256(
                    json.dumps(unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
                ).hexdigest()
                if digest != plan.get("digest"):
                    raise SplitPlanIntegrityError("Split plan does not match its retained identity")
                train, test = plan.get("train_indices"), plan.get("test_indices")
                count = plan.get("n_samples")
                if (
                    not isinstance(train, list)
                    or not isinstance(test, list)
                    or type(count) is not int
                    or not train
                    or not test
                    or any(type(i) is not int for i in train + test)
                    or len(set(train + test)) != len(train + test)
                    or len(train + test) != count
                    or any(i < 0 or i >= count for i in train + test)
                ):
                    raise SplitPlanIntegrityError("Split population is incomplete or overlaps")
                if not isinstance(plan.get("method"), str) or type(plan.get("random_seed")) is not int:
                    raise SplitPlanIntegrityError("Split method or seed is unavailable")
                held = plan.get("held_out_groups")
                if held is not None and (
                    not isinstance(held, list)
                    or not held
                    or type(plan.get("n_groups")) is not int
                    or plan["n_groups"] <= len(held)
                ):
                    raise SplitPlanIntegrityError("Group counts are incomplete")
                summaries.append({"node": identifier, "plan": plan})
                break
        except (ValueError, TypeError, KeyError, OSError) as exc:
            if on_read_error is None:
                raise
            on_read_error(identifier, "split_plan", exc)
            if isinstance(exc, ValidationReadBudgetExceeded):
                return summaries
    return summaries


def _preparation_only(definition: dict | None) -> bool:
    """Only suppress model-validation boilerplate for a known preparation graph."""
    nodes = (definition or {}).get("nodes", [])
    if not nodes:
        return False
    try:
        return all(
            node.get("node_type") != "data.train_test_split"
            and node_registry.get_metadata(node["node_type"]).category in {"data", "preprocessing", "output"}
            for node in nodes
        )
    except (KeyError, TypeError):
        # Unknown historical operations cannot establish that validation is irrelevant.
        return False


def _add_validation_scope(add, definition, preparation_only, splits, include_row_level_plots):
    add(
        "Evaluation population",
        "Per retained output; cross-validation is not external validation.",
        summary=not preparation_only,
    )
    if not splits:
        add(
            "Groups across partitions",
            "A group field alone does not prove separation. "
            "Inspect the executed split record for group membership and counts.",
        )
    declared_cv = any(
        step.get("node_type") == "diagnostics.regression_evaluator"
        and (step.get("parameters") or {}).get("cv_method", "reference") != "reference"
        for step in (definition or {}).get("nodes", [])
    )
    if not declared_cv:
        add(
            "Preprocessing within folds",
            "Not established by this summary; inspect retained fold execution.",
            summary=not preparation_only,
        )
    add(
        "Missing and excluded observations",
        "See retained sample selections and validation rows. Missing evidence is not a count of zero.",
    )
    if not include_row_level_plots:
        add("Row-level figures", "Excluded by default; opt in to include reference, prediction and residual values.")


def validation_summary(
    run: Any,
    definition: dict | None,
    *,
    include_row_level_plots: bool = False,
    population_definition_read: RetainedDefinitionRead | None = None,
    collapse_repeated_calibration: bool = False,
) -> dict:
    """Build an exportable summary, preserving explicit gaps in retained evidence."""
    rows: list[dict[str, Any]] = []
    figures: list[dict] = []
    regression_results: list[dict] = []
    summary_rows: list[dict[str, str]] = []
    preparation_only = _preparation_only(definition)

    def add(label: str, value: object, *, summary: bool = False, short: object = None, row_level: bool = False) -> None:
        rows.append({"label": label, "value": str(value), "row_level": row_level})
        if summary:
            summary_rows.append({"label": label, "value": str(value if short is None else short)})

    add("Saved run", run.id)
    from spectra_sherpa.app.services.run_population_summary import retained_population_summary

    for row in retained_population_summary(run, definition_read=population_definition_read)["rows"]:
        add(row["label"], row["value"], summary=True)
    for label, detail in regression_reporting_notes().items():
        add(f"Metric interpretation: {label}", detail)
    add("Run outcome", getattr(run, "status", "Not recorded"))
    add("Interpretation", "Saved execution evidence; not a certification of suitability for your intended use.")
    source = getattr(run, "source_metadata", None)
    source = source if isinstance(source, dict) else {}
    revisions = source.get("data_selection_revisions", [])
    revisions = revisions if isinstance(revisions, list) else []
    latest: dict[str, dict] = {}
    for revision in revisions:
        if (
            not isinstance(revision, dict)
            or not isinstance(revision.get("selection"), dict)
            or type(revision.get("revision_number")) is not int
        ):
            continue
        node = str(revision.get("source_node_id", "Unknown source"))
        if revision.get("revision_number", 0) >= latest.get(node, {}).get("revision_number", -1):
            latest[node] = revision
    for node, revision in latest.items():
        selected = revision["selection"]
        target = selected.get("target_authority")
        name = selected.get("dataset_name", node)
        add(f"Dataset ({node})", name, summary=True)
        add(
            f"Target ({node})",
            (
                f"{target.get('column', 'Not recorded')} ({target.get('target_type', 'Not recorded')}; "
                f"units: {target.get('units') or 'Not recorded'})"
                if isinstance(target, dict)
                else "No target recorded for this selection."
            ),
            summary=True,
        )
        add(f"Group field ({node})", selected.get("group_column") or "None recorded", summary=True)
    if not latest:
        add(
            "Dataset, target and group selection",
            "Not retained for this run; current selections were not substituted.",
            summary=True,
        )

    if definition is None:
        add(
            "Execution settings", "Saved workflow definition unavailable; current editor settings were not substituted."
        )
    else:
        snapshots = getattr(run, "params_snapshot", None)
        snapshots = snapshots if isinstance(snapshots, dict) else {}
        statuses = getattr(run, "node_statuses", None)
        statuses = statuses if isinstance(statuses, dict) else {}
        for node in definition.get("nodes", []):
            identifier = node["node_id"]
            add(f"Operation ({identifier})", node["node_type"])
            add(f"Operation outcome ({identifier})", statuses.get(identifier, "Not recorded"))
            parameters = snapshots.get(identifier)
            if not isinstance(parameters, dict):
                add(f"Saved settings ({identifier})", "Not retained; defaults were not reconstructed.")
                continue
            add(f"Saved settings ({identifier})", json.dumps(parameters, sort_keys=True, ensure_ascii=False))
            for key in ("random_seed", "random_state", "seed"):
                if key in parameters:
                    add(f"Seed ({identifier}; {key})", parameters[key])

    try:
        splits = _split_summaries(run, definition) if definition else []
    except (ValueError, TypeError, KeyError, AttributeError, OSError):
        splits = []
        add(
            "Partition details",
            "Retained split evidence could not be verified; no partition claim is made.",
            summary=True,
        )
    for split in splits:
        node, plan = split["node"], split["plan"]
        split_node = next((item for item in definition.get("nodes", []) if item.get("node_id") == node), {})
        settings = split_node.get("parameters") if isinstance(split_node.get("parameters"), dict) else {}
        if settings.get("validation_goal") == "known_specimen_cross_block":
            add(
                f"Validation question ({node})",
                "Cross-block repeatability of known specimens; this is not performance on unseen specimens.",
                summary=True,
            )
        else:
            add(
                f"Validation question ({node})",
                "Unseen-specimen intent; confirm the bound identity and executed partition.",
                summary=True,
            )
        add(f"Split method ({node})", plan["method"], summary=True)
        add(f"Split seed ({node})", plan["random_seed"])
        for role, key in (("Development", "train_indices"), ("Test", "test_indices")):
            indices = plan[key]
            preview = ", ".join(str(index + 1) for index in indices[:20])
            add(
                f"{role} population ({node})",
                f"{len(indices)} rows; active split-population positions (1-based): {preview}"
                + (
                    f"; showing first 20 of {len(indices)}. Original input indices remain in the retained split output."
                    if len(indices) > 20
                    else ""
                ),
                summary=True,
                short=f"{len(indices)} rows",
            )
        held = plan.get("held_out_groups")
        if isinstance(held, list) and held and type(plan.get("n_groups")) is int:
            add(
                f"Groups ({node})",
                f"Recorded whole-group split: {plan['n_groups'] - len(held)} development groups; "
                f"{len(held)} test groups. Test groups: " + ", ".join(map(str, held)),
                summary=True,
            )
        else:
            add(
                f"Groups ({node})",
                "No whole-group holdout recorded.",
                summary=True,
            )

    _add_validation_scope(add, definition, preparation_only, splits, include_row_level_plots)
    try:
        comparisons = {} if collapse_repeated_calibration else None
        details, figures, regression_results = _retained_validation_details(
            run,
            definition,
            include_row_level_plots=include_row_level_plots,
            summary_rows=summary_rows,
            comparisons=comparisons,
        )
        if comparisons:
            repeated = _repeated_calibration_evaluators(run, definition, comparisons)
            regression_results = [
                row
                for row in regression_results
                if not (row["source_port"] == "comparison" and row["node_id"] in repeated)
            ]
        for label, detail in details:
            add(label, detail)
        for result in regression_results:
            label = f"{result['role']} ({result['node_id']}/{result['source_port']}; {result['target']})"
            add(f"Regression population {label}", f"{result['metrics']['n_samples']} samples; units: {result['units']}")
            add(f"Reference range {label}", f"{result['reference_min']} to {result['reference_max']}")
            _add_reference_rows(result, label, add)
            for observation in result.get("observations", []):
                add(
                    f"Observation {observation['sample']} — {label}",
                    f"Reference: {observation['reference']}; predicted: {observation['predicted']}",
                    row_level=True,
                )
            for key, value in result["metrics"].items():
                if key != "registry_version" and value is not None:
                    add(f"{key} {label}", value)
        if regression_results:
            add(
                "Regression definitions",
                "RMSE uses n; it is not SEC adjusted for model degrees of freedom. "
                "Bias is predicted minus reference; SEP is bias-corrected residual SD with n-1 denominator. "
                "Reference replicate weighting, bias significance and ASTM compliance are not established.",
            )
    except (ValueError, TypeError, KeyError, AttributeError, OSError):
        add(
            "Detailed validation evidence",
            "Unavailable or unverified; no missing count, plot or independence claim is inferred.",
            summary=True,
        )
    study_metrics, study_read_gaps = _add_study_evidence(run, definition, add)
    return {
        "schema_version": "spectrasherpa-readable-validation/1",
        "run_id": run.id,
        "rows": rows,
        "summary_rows": summary_rows,
        "figures": figures,
        "regression_results": regression_results,
        "study_metrics": study_metrics,
        "study_read_gaps": study_read_gaps,
    }


def _stored_statistics(statistics, *, role, node_id, source_port, units):
    """Pure projection of canonical node output. No metric calculation or fallback."""
    if not statistics:
        return []
    if statistics.get("schema_version") != "spectrasherpa-regression-statistics/1":
        raise ValueError("Unsupported retained regression statistics")
    if role not in {"calibration", "cross_validation", "held_out_test", "unqualified_evaluation"}:
        raise ValueError("Retained regression statistics lack population scope")
    for record in statistics["targets"]:
        if not isinstance(record.get("target"), str) or not record["target"]:
            raise ValueError("Retained regression statistics lack target identity")
        if record.get("bias_definition") != "predicted_minus_reference":
            raise ValueError("Unknown retained bias definition")
        metrics = record["metrics"]
        if type(metrics.get("n_samples")) is not int or metrics["n_samples"] < 1:
            raise ValueError("Invalid retained regression population")
        rpd = record.get("prediction_rpd")
        if rpd is not None and (
            role != "held_out_test" or type(rpd) not in (int, float) or not math.isfinite(rpd) or rpd < 0
        ):
            raise ValueError("Invalid retained prediction RPD")
        for value in [record["reference_min"], record["reference_max"], record["reference_sd"], *metrics.values()]:
            if isinstance(value, (int, float)) and not math.isfinite(value):
                raise ValueError("Nonfinite retained regression statistics")
    results = []
    for record in statistics["targets"]:
        context = units(record["target"])
        results.append(
            {
                **record,
                "node_id": node_id,
                "source_port": source_port,
                "role": role,
                "units": context.value if context.state == "recorded" else "Target units unavailable or ambiguous",
                "unit_context": context.as_dict(),
            }
        )
    return results


def _source_unit_signature(value):
    metadata = value.get("metadata") or {}
    if value.get("type") != "SherpaDataset" or metadata.get("is_spectra") is not True:
        return None
    axis = value.get("x_axis") or {}
    return (
        axis.get("title") or "Axis type not recorded",
        axis.get("units") or "Not recorded",
        metadata.get("value_units_label") or metadata.get("value_units") or value.get("units") or "Not recorded",
    )


def _source_unit_rows(spectral_units):
    if not spectral_units:
        return [
            ("Spectral axis (X)", "Not recorded in retained source outputs"),
            ("Spectral intensity", "Not recorded in retained source outputs"),
        ]
    rows = []
    for (title, axis_units, intensity_units), sources in spectral_units.items():
        scope = ", ".join(sources)
        rows.append((f"Spectral axis (X; {scope})", f"{title}; units: {axis_units}"))
        rows.append((f"Spectral intensity ({scope})", str(intensity_units)))
    return rows


def _fold_count_rows(node, plan):
    return [
        (f"Fold {index} ({node})", f"{len(fold['train'])} training rows; {len(fold['test'])} validation rows")
        for index, fold in enumerate(plan["folds"], 1)
    ]


def _add_reference_rows(result, label, add):
    if result.get("reference_mean") is not None:
        add(f"Reference mean {label}", result["reference_mean"])
    add(f"Reference SD {label}", result["reference_sd"])
    if result.get("prediction_rpd") is not None:
        add(f"RPD (sample SD / RMSEP) {label}", result["prediction_rpd"])


def _add_study_evidence(run, definition, add):
    """Report only scores that agree with the retained predictions behind them."""
    from spectra_sherpa.app.services.retained_study_metrics import retained_study_metrics

    publisher_folds: dict[str, int] = {}
    read_gaps: list[dict] = []
    metrics = retained_study_metrics(run, definition, publisher_folds=publisher_folds, read_gaps=read_gaps)
    for node, count in publisher_folds.items():
        add(
            f"Cross-validation design ({node})",
            f"{count} publisher folds, grouped by acquisition well. No independent holdout.",
            summary=True,
        )
    _add_study_rows(metrics, add)
    for gap in read_gaps:
        add(f"Study evidence ({gap['node_id'] or 'unidentified step'})", gap["reason"], summary=True)
    return metrics, read_gaps


def _add_study_rows(metrics, add):
    for metric in metrics:
        target = f" · {metric['target']}" if metric["target"] else ""
        add(
            f"{metric['metric']}{target} ({metric['node_id']})",
            f"{metric['value']}{_unit_suffix(metric['metric'], metric['units'])} · "
            f"{metric['count']} {metric['population']}",
            summary=True,
        )


def _unit_suffix(metric, units):
    # The normalized RMSEP label already carries its percent sign.
    return f" {units}" if units and not metric.endswith(f"({units})") else ""


def _intermediate_spectral_defaults(definition):
    """Use the retained graph and canonical port contracts, never the live editor."""
    for node in (definition or {}).get("nodes", []):
        try:
            metadata = node_registry.get_metadata(node["node_type"])
        except (KeyError, TypeError):
            # Keep the normal bounded read for unknown historical operations.
            continue
        if metadata.category == "preprocessing" and any(
            port.name == "default" and port.type_ref == "spectrasherpa://types/SpectralDataset/1.0"
            for port in metadata.output_ports
        ):
            yield node["node_id"]


def _validation_output_values(run, evidence, *, definition=None, on_read_error=None):
    """Skip unrelated large artifacts while bounding reads of validation evidence."""
    budget = 16 * 1024 * 1024
    intermediates = set(_intermediate_spectral_defaults(definition))
    for node, ports in evidence.outputs.items():
        for port, item in ports.items():
            if port == "default" and node in intermediates:
                continue
            # Only these ports can contain a validation record or source-unit
            # signature handled below. Train/test matrices can each be many MB;
            # charging them to the report budget hides small exact CV records.
            if port not in {
                "default",
                "component_curve",
                "calibration_comparison",
                "comparison",
                "cv_metrics",
                "oof_evidence",
                "repeated_evidence",
            }:
                continue
            if item.state != "exact" or item.storage != "file" or not item.byte_count:
                continue
            budget -= item.byte_count
            if budget < 0:
                exc = ValidationReadBudgetExceeded("Validation report read budget exceeded")
                if on_read_error is None:
                    raise exc
                on_read_error(node, port, exc)
                return
            try:
                value = read_output(run.user_id, item)
            except (ValueError, TypeError, KeyError, OSError) as exc:
                if on_read_error is None:
                    raise
                on_read_error(node, port, exc)
                continue
            if not isinstance(value, dict):
                continue
            yield node, port, value


def _component_curve_report_rows(node, value, context=lambda label, value, **kwargs: (label, value), *, labels=None):
    rows = [
        (f"Selected components ({node})", value.get("selected_components", "Not recorded")),
        (f"Requested components ({node})", value.get("requested_components", "Not recorded")),
        (f"Component calibration population ({node})", value.get("n_calibration", "Not recorded")),
    ]
    cv = value.get("cross_validation")
    if not isinstance(cv, dict) or cv.get("status") != "available":
        reason = cv.get("reason", "Not recorded") if isinstance(cv, dict) else "Not recorded"
        rows.append(context(f"Component CV unavailable ({node})", reason))
        return rows
    population = "row folds"
    if cv.get("n_groups") is not None:
        population = f"{cv['n_groups']} groups"
    elif cv.get("method") in {"group", "published"}:
        population = "whole groups" if cv["method"] == "group" else "published assignments"
    rows.append(
        context(
            f"Component CV design ({node})",
            json.dumps(
                {
                    "role": "development_tuning",
                    "method": cv.get("method"),
                    "folds": cv.get("n_folds"),
                    "groups": cv.get("n_groups"),
                    "split_digest": cv.get("split_digest"),
                    "notice": "Component selection CV is not an independent test.",
                },
                sort_keys=True,
            ),
            short=(
                f"{cv.get('n_folds')} folds; {cv.get('method')}; "
                f"{population}; development tuning, not an independent test."
            ),
        )
    )
    study = cv.get("study")
    if isinstance(study, dict) and isinstance(cv.get("refitted_node_ids"), list):
        steps = " → ".join((labels or {}).get(str(key)) or str(key) for key in cv["refitted_node_ids"])
        rule = str(study.get("selection_rule", "")).replace("_", " ")
        repeats = study.get("repeats")
        design = [rule]
        if isinstance(repeats, int) and repeats > 1:
            design.append(f"{repeats} repeats")
            rows.append(
                context(
                    f"Repeated validation ({node})",
                    "RMSECV and Q² average the repeat scores. The comparison uses each sample’s mean prediction.",
                )
            )
        design.append(str(study.get("fold_column") or study.get("group_column") or ""))
        rows.append(context(f"LV selection ({node})", " · ".join(x for x in design if x)))
        rows.append(context(f"Within each fold ({node})", steps))
    suggestions = cv.get("suggestions") or []
    for index, name in enumerate((value.get("response_names") or [])[:5]):
        if index < len(suggestions):
            rows.append(
                (
                    f"Component selection suggestion ({node}; {name})",
                    json.dumps(
                        suggestions[index],
                        sort_keys=True,
                    ),
                )
            )
    if isinstance(cv.get("suggestion"), dict):
        rows.append((f"Component selection suggestion ({node})", json.dumps(cv["suggestion"], sort_keys=True)))
    return rows


def _permutation_report_rows(node, value):
    try:
        validated_permutation_scores(value)
    except ValueError:
        return [(f"PLS-DA response permutation ({node})", "Incomplete or inconsistent retained evidence")]
    design_keys = (
        "seed",
        "folds",
        "n_calibration",
        "n_units",
        "n_blocks",
        "exchangeability_block_column",
        "grouping_sha256",
        "blocks_sha256",
        "permutations_successful",
        "exceedances",
        "model_state_sha256",
        "saved_model_components",
        "observed_reselected_components",
        "component_search_maximum",
        "selection_rule",
        "upstream_preprocessing",
    )
    return [
        (f"PLS-DA permutation observed balanced accuracy ({node})", value.get("observed")),
        (f"PLS-DA permutation p-value ({node})", value["p_value"]),
        (
            f"PLS-DA permutation design ({node})",
            json.dumps({key: value.get(key) for key in design_keys}, sort_keys=True),
        ),
        (
            f"PLS-DA permutation scope ({node})",
            "Calibration random-label evidence; independent test validity is not established. "
            "CV-ANOVA is unavailable for this PLS-DA statistic.",
        ),
    ]


def _summary_context(summary_rows, label, value, *, short=None):
    if summary_rows is not None:
        summary_rows.append({"label": label, "value": str(value if short is None else short)})
    return label, value


def _index_calibration(comparisons, records, value):
    """Retain a consistency check for one complete response, without retaining rows."""
    if comparisons is None or len(records) != 1 or records[0]["role"] != "calibration":
        return
    record = records[0]
    metadata, rows = value["metadata"], value.get("data", [])
    if (
        metadata.get("n_targets") != 1
        or metadata.get("target_names") != [record["target"]]
        or not len(rows) == metadata.get("n_samples") == record["metrics"]["n_samples"]
        or "reference_mean" not in record
        or not all(type(row.get("predicted")) in (int, float) and math.isfinite(row["predicted"]) for row in rows)
    ):
        return
    pairs = [(row["reference"], row["predicted"]) for row in rows]
    digest = hashlib.sha256(json.dumps(pairs).encode()).digest()
    comparisons[record["node_id"], record["source_port"]] = record, metadata, digest


def _repeated_calibration_evaluators(run, definition, comparisons):
    """Prove a second view of one fit from retained wiring, never by matching scores."""
    from spectra_sherpa.app.services.dag.nodes.regression_evaluator_node import _target_names
    from spectra_sherpa.app.services.saved_model_overview import verified_run_definition

    graph = verified_run_definition(definition, getattr(run, "integrity_hash", None))
    if not graph:
        return set()
    nodes = {item["node_id"]: item for item in graph["nodes"] if isinstance(item["node_id"], str)}
    if len(nodes) != len(graph["nodes"]) or "" in nodes:
        return set()
    inputs = {node: {} for node in nodes}
    for edge in graph["edges"]:
        source, target = edge["from_node_id"], edge["to_node_id"]
        port = edge.get("to_input", "default")
        if (
            not isinstance(source, str)
            or not isinstance(target, str)
            or source not in nodes
            or target not in nodes
            or not isinstance(port, str)
        ):
            return set()
        # Multiple feeds to one input cannot establish an exact operand.
        operand = (source, edge.get("from_output", "default"))
        inputs[target][port] = operand if port not in inputs[target] else None

    repeated = set()
    for node, item in nodes.items():
        params = item.get("parameters", {})
        if (
            item["node_type"] != "diagnostics.regression_evaluator"
            or not isinstance(params, dict)
            or params.get("target_names") not in (None, [])
        ):
            continue
        prediction, truth = inputs[node].get("default"), inputs[node].get("y_true")
        if not prediction or prediction[1] != "default" or not truth or not isinstance(truth[1], str) or not truth[1]:
            continue
        fit = prediction[0]
        if (
            nodes[fit]["node_type"] != "model.fitted_pls"
            or not inputs[fit].get("default")
            or inputs[fit].get("y") != truth
        ):
            continue
        original = comparisons.get((fit, "calibration_comparison"))
        duplicate = comparisons.get((node, "comparison"))
        if not original or not duplicate:
            continue
        fitted, fit_meta, fit_values = original
        scored, metadata, values = duplicate
        receipt = metadata.get("population_authority")
        if (
            isinstance(receipt, dict)
            and receipt.get("schema_version") == "spectrasherpa-population-authority/1"
            and receipt.get("qualification") == "graph_verified"
            and receipt.get("role") == "calibration"
            and isinstance(receipt.get("population"), list)
            and len(receipt["population"]) == 2
            and receipt["population"][0] == truth[0]
            and receipt["population"][1] in ("source", "train")
            and receipt.get("fitted_populations") == [receipt["population"]]
            and scored["target"] == _target_names(1, None)[0]
            and fitted["target"] != scored["target"]
            and scored["unit_context"]["state"] == "missing"
            and fitted["unit_context"]["state"] == "recorded"
            and fitted["metrics"] == scored["metrics"]
            and fit_values == values
            and (
                not fit_meta.get("sample_ids")
                or not metadata.get("sample_ids")
                or fit_meta["sample_ids"] == metadata["sample_ids"]
            )
        ):
            repeated.add(node)
    return repeated


def _nested_statistics(run, exact, definition, node, port, statistics):
    """Resolve the anonymous single-response label through the exact saved y edge only."""

    def units(name):
        return _retained_target_unit_context(run, definition, node, name)

    records = _stored_statistics(statistics, role="cross_validation", node_id=node, source_port=port, units=units)
    if len(records) != 1 or records[0]["target"] != "Target 1" or not definition:
        return records
    try:
        edges = [e for e in definition["edges"] if e["to_node_id"] == node and e.get("to_input") == "y"]
        (edge,) = edges
        value = exact(edge["from_node_id"], edge.get("from_output") or "default")
        if edge.get("from_output") in {"y_train", "y_test"}:
            import numpy as np

            branch = exact(edge["from_node_id"], "X_" + edge["from_output"][2:])
            context = branch.get("target_context") or {}
            name = context.get("selected_target") or context.get("target_name")
            if not name:
                (name,) = context["target_names"]
            target = np.asarray(branch["target"])
            raw = np.asarray(value["data"] if isinstance(value, dict) else value)
            n = records[0]["metrics"]["n_samples"]
            if (
                target.shape not in {(n,), (n, 1)}
                or raw.shape not in {(n,), (n, 1)}
                or not np.array_equal(raw.reshape(-1), target.reshape(-1))
            ):
                return records
            value = {}
        else:
            if not isinstance(value, dict) or value.get("type") != "SherpaDataset" or value.get("target") is not None:
                return records
            context = value.get("target_context") or {}
            labels = (value.get("x_axis") or {}).get("labels")
            (name,) = labels or context["target_names"]
            if value["n_samples"] != records[0]["metrics"]["n_samples"]:
                return records
        if not isinstance(name, str) or not name.strip() or context.get("target_names") not in (None, [], [name]):
            return records
        known = units(name)
        resolved = resolve_target_units(
            [v for v in (known.value, value.get("units"), context.get("target_units")) if v]
        )
        if known.state == "ambiguous" or resolved.state == "ambiguous":
            return records
        records[0].update(target=name, unit_context=resolved.as_dict(), units=resolved.value or records[0]["units"])
    except (ValueError, TypeError, KeyError, AttributeError, OSError):
        pass
    return records


def _retained_validation_details(
    run, definition, *, include_row_level_plots=False, summary_rows=None, comparisons=None
):
    """Read exact retained outputs under one bounded budget; never current UI state."""
    evidence = RunEvidence.model_validate(run.evidence_completeness)
    if evidence.qualification != "qualified":
        raise ValueError("retained evidence is incomplete")
    rows, figures, regression_results = [], [], []

    context = partial(_summary_context, summary_rows)

    from .retained_regression_comparison import _BoundedOutputReader

    exact = _BoundedOutputReader(run, evidence)
    cv_populations = []
    source_types = {"data.file_load", "data.collection_load", "data.load_group", "data.synthetic_curve"}
    source_nodes = {
        item["node_id"] for item in (definition or {}).get("nodes", []) if item.get("node_type") in source_types
    }
    spectral_units = {}
    source_spectral_flags = []
    for node, port, value in _validation_output_values(run, evidence, definition=definition):
        if node in source_nodes and port == "default":
            source_spectral_flags.append((value.get("metadata") or {}).get("is_spectra"))
        signature = _source_unit_signature(value) if node in source_nodes and port == "default" else None
        if signature:
            spectral_units.setdefault(signature, []).append(node)
        if port == "component_curve" and value.get("schema_version") in {
            "spectrasherpa-pls-component-curve/1",
            "spectrasherpa-pca-component-curve/1",
            "spectrasherpa-plsda-component-curve/1",
        }:
            labels = {n["node_id"]: n.get("label") for n in (definition or {}).get("nodes", [])}
            rows.extend(_component_curve_report_rows(node, value, context, labels=labels))
            continue
        if port == "default" and value.get("schema_version") == "spectrasherpa-plsda-response-permutation/1":
            rows.extend(_permutation_report_rows(node, value))
            continue
        if value.get("schema_version") == "spectrasherpa-regression-comparison/1":
            if not value.get("statistics"):
                rows.append(
                    context(
                        f"Regression statistics ({node}; {port})",
                        "Canonical statistics not retained. Rerun the workflow; "
                        "the report does not recompute metrics.",
                    )
                )
            try:
                records = _stored_statistics(
                    value.get("statistics"),
                    role=value.get("metadata", {}).get("role"),
                    node_id=node,
                    source_port=port,
                    units=lambda response: _retained_target_unit_context(
                        run, definition, node, response, comparison=value.get("metadata")
                    ),
                )
                for record in records:
                    observations = [row for row in value.get("data", []) if row.get("target") == record["target"]]
                    # Descriptive arithmetic on complete retained values is allowed;
                    # fitting and validation metrics remain workflow-owned.
                    if len(observations) == record["metrics"]["n_samples"] and all(
                        isinstance(row.get("reference"), (int, float)) and math.isfinite(row["reference"])
                        for row in observations
                    ):
                        record["reference_mean"] = math.fsum(
                            row["reference"] / len(observations) for row in observations
                        )
                        if include_row_level_plots and len(observations) <= 5000:
                            record["observations"] = [
                                {key: row[key] for key in ("sample", "reference", "predicted")} for row in observations
                            ]
                        elif include_row_level_plots:
                            rows.append(
                                context(
                                    f"Target list ({node}; {record['target']})",
                                    "Exceeds 5000-row report limit; no partial list is presented.",
                                )
                            )
                _index_calibration(comparisons, records, value)
                regression_results.extend(records)
            except (ValueError, TypeError, KeyError):
                rows.append(
                    context(
                        f"Regression statistics ({node}; {port})",
                        "Canonical statistics not retained. Rerun the workflow; "
                        "the report does not recompute metrics.",
                    )
                )
            continue
        if value.get("schema_version") == "spectrasherpa.repeated-nested-validation/1" and "repeats" in value:
            rows.append(context(f"Repeated validation ({node})", value["interpretation"]))
            rows.append(
                context(
                    f"Repeated population ({node})",
                    f"{value['n_rows']} original rows; "
                    f"{value['n_groups']} groups; {value['n_repeats']} repeats; not pooled",
                )
            )
            for metric, spread in value["distributions"].items():
                rows.append((f"Repeat distribution ({node}; {metric})", json.dumps(spread, sort_keys=True)))
            for repeat in value["repeats"]:
                bound, observed, predicted, _ = validate_out_of_fold_evidence(repeat["outputs"]["oof_evidence"])
                cv_populations.append((node, f"{port} / repeat {repeat['repeat_id']}", observed, predicted))
                if not repeat["outputs"]["cv_metrics"].get("statistics"):
                    rows.append(
                        context(
                            f"Regression statistics ({node}; repeat {repeat['repeat_id']})",
                            "Canonical statistics not retained; rerun workflow.",
                        )
                    )
                regression_results.extend(
                    _nested_statistics(
                        run,
                        exact,
                        definition,
                        node,
                        f"{port} / repeat {repeat['repeat_id']}",
                        repeat["outputs"]["cv_metrics"].get("statistics"),
                    )
                )
                rows.append(
                    (
                        f"Repeat {repeat['repeat_id']} ({node})",
                        f"seed {repeat['seed']}; split {bound['split_plan_digest']}; " f"{len(observed)} observations",
                    )
                )
                metrics = repeat["outputs"]["cv_metrics"]
                rows.append(
                    (
                        f"Inner tuning ({node}; repeat {repeat['repeat_id']})",
                        f"{metrics.get('inner_selection_scope', 'Not recorded')}; "
                        f"components by fold {metrics['per_fold_n_components']}",
                    )
                )
                # Plots remain per repeat, never pooled into an inflated population.
                if include_row_level_plots:
                    figures.extend(
                        _validation_figures(
                            observed,
                            predicted,
                            node,
                            port,
                            repeat["repeat_id"],
                            _retained_target_units(run, definition, node),
                        )
                    )
        elif value.get("metadata", {}).get("type") == "RegressionCV" and "split_plan_digest" in value:
            if not value.get("statistics"):
                rows.append(
                    context(
                        f"Regression statistics ({node}; {port})",
                        "Canonical statistics not retained; rerun workflow.",
                    )
                )
            regression_results.extend(_nested_statistics(run, exact, definition, node, port, value.get("statistics")))
            for key in (
                "selector_profile",
                "inner_selection_scope",
                "per_fold_n_components",
                "per_fold_n_selected",
                "random_seed",
                "population_scope",
            ):
                rows.append((f"Retained tuning ({node}; {key})", json.dumps(value.get(key, "Not recorded"))))
            plan = value.get("split_plan", {})
            rows.append(
                context(
                    f"Cross-validation method ({node})",
                    f"{value.get('n_folds', 'Not recorded')} folds; method {plan.get('method', 'Not recorded')}; "
                    f"population {value.get('population_scope', 'Not recorded')}; "
                    f"root seed {value.get('random_seed', 'Not recorded')}; "
                    f"component selection {value.get('component_selection', 'Not recorded')} "
                    f"within {value.get('inner_selection_scope', 'Not recorded')}.",
                )
            )
        elif value.get("schema_version") == "spectrasherpa-out-of-fold-evidence/1":
            bound, observed, predicted, _ = validate_out_of_fold_evidence(value)
            cv_populations.append((node, "cv_metrics", observed, predicted))
            rows.append((f"Validation identity ({node})", bound["evidence_sha256"]))
            rows.append(context(f"Verified metric denominator ({node})", len(observed)))
            plan = bound["split_plan"]
            rows.append((f"Evaluation scope ({node})", "Cross-validation; not an external held-out test"))
            rows.append(
                context(
                    f"Cross-validation design ({node})",
                    f"{len(plan['folds'])} executed folds; "
                    + ("grouped validation" if plan.get("grouped") else "row-wise validation"),
                )
            )
            rows.extend(_fold_count_rows(node, plan))
            rows.append(
                context(
                    f"Validation groups ({node})",
                    len(set(plan["groups"])) if plan.get("grouped") else "No groups recorded; row-wise evaluation",
                )
            )
            if include_row_level_plots:
                figures.extend(
                    _validation_figures(
                        observed, predicted, node, port, None, _retained_target_units(run, definition, node)
                    )
                )
    if not source_spectral_flags or not all(flag is False for flag in source_spectral_flags):
        rows.extend(context(label, value) for label, value in _source_unit_rows(spectral_units))
    for node, port, observed, predicted in cv_populations:
        for record in regression_results:
            if record["node_id"] != node or record["source_port"] != port or record["role"] != "cross_validation":
                continue
            record["reference_mean"] = math.fsum(float(value) / len(observed) for value in observed)
            if include_row_level_plots and len(observed) <= 5000:
                record["observations"] = [
                    {"sample": str(index + 1), "reference": float(reference), "predicted": float(prediction)}
                    for index, (reference, prediction) in enumerate(zip(observed, predicted, strict=True))
                ]
            elif include_row_level_plots:
                rows.append(
                    context(
                        f"Target list ({node}; {port})", "Exceeds 5000-row report limit; no partial list is presented."
                    )
                )
    return rows, figures, regression_results


def _validation_figures(observed, predicted, node, port, repeat, units="Target units not recorded"):
    # No subsampling: refuse an oversized chart while retaining numeric evidence.
    if len(observed) > 5000:
        return [
            {
                "state": "unavailable",
                "reason": "Plot exceeds 5000-row display limit; no subsampling applied",
                "node_id": node,
                "source_port": port,
                "repeat_id": repeat,
                "total_rows": len(observed),
            }
        ]
    return [
        {
            "state": "available",
            "kind": "prediction_and_residual",
            "node_id": node,
            "source_port": port,
            "repeat_id": repeat,
            "total_rows": len(observed),
            "visible_rows": len(observed),
            "units": units,
            "observed": observed.tolist(),
            "predicted": predicted.tolist(),
            "residual": (predicted - observed).tolist(),
            "scope": "cross_validation; each repeat shown separately",
        }
    ]


def _retained_target_units(run, definition, node, response=None):
    """Compatibility display string, derived from the typed unit resolution."""
    context = _retained_target_unit_context(run, definition, node, response)
    return (
        context.value
        if context.state == "recorded"
        else "Target units unavailable or ambiguous in retained upstream selections"
    )


def _retained_target_unit_context(run, definition, node, response=None, *, comparison=None):
    """Resolve only retained ancestors and the exact requested response."""
    if not isinstance(definition, dict):
        return TargetUnits("missing")
    ancestors, pending = set(), [node]
    edges = definition.get("edges", [])
    while pending:
        current = pending.pop()
        if current in ancestors:
            continue
        ancestors.add(current)
        pending.extend(
            edge.get("from_node_id", edge.get("from_node"))
            for edge in edges
            if edge.get("to_node_id", edge.get("to_node")) == current
        )
    latest = {}
    source = getattr(run, "source_metadata", None) or {}
    for revision in source.get("data_selection_revisions", []):
        identity = revision.get("source_node_id")
        if identity in ancestors and revision.get("revision_number", -1) >= latest.get(identity, {}).get(
            "revision_number", -1
        ):
            latest[identity] = revision
    units = []
    for revision in latest.values():
        authority = revision.get("selection", {}).get("target_authority")
        if isinstance(authority, dict) and (response is None or authority.get("column") == response):
            units.append(authority.get("units"))
    if isinstance(comparison, dict) and response is not None:
        # A frozen evaluation may have no training curve or selection revisions.
        identity = comparison.get("response_identity")
        identity = identity if isinstance(identity, dict) else {}
        for record, names_key, units_key in (
            (comparison, "target_names", "target_units"),
            (identity, "names", "units"),
        ):
            if units_key in record:
                resolved = resolve_response_units(record.get(names_key), record[units_key], response)
                if resolved.state == "ambiguous":
                    return resolved
                if resolved.state == "recorded":
                    units.append(resolved.value)
    if units:
        # A missing/conflicting selected authority must not be overwritten.
        return resolve_target_units(units)
    try:
        evidence = RunEvidence.model_validate(run.evidence_completeness)
        curve_units = []
        for source_node in definition.get("nodes", []):
            source_id = source_node.get("node_id")
            if source_id not in ancestors:
                continue
            item = evidence.outputs.get(source_id, {}).get("component_curve")
            if item is None or item.state != "exact" or item.storage != "file" or not item.byte_count:
                continue
            if item.byte_count > 1024 * 1024:
                continue
            curve = read_output(run.user_id, item)
            if curve.get("schema_version") != "spectrasherpa-pls-component-curve/1":
                continue
            names = curve.get("response_names")
            if response is not None and (not isinstance(names, list) or response not in names):
                continue
            resolved = resolve_response_units(names, curve.get("response_units"), response)
            if resolved.state == "ambiguous":
                return resolved
            curve_units.append(resolved.value)
        return resolve_target_units(curve_units)
    except (ValueError, TypeError, KeyError, AttributeError, OSError):
        return TargetUnits("missing")
