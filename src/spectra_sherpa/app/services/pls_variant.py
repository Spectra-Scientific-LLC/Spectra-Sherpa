"""Create an exploratory manual PLS sheet only from a verified saved PCR baseline."""

from __future__ import annotations

from asyncio import to_thread
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import select

from spectra_sherpa.app.models.execution_run import ExecutionRun
from spectra_sherpa.app.schemas.run_evidence import RunEvidence
from spectra_sherpa.app.services.dag.integrity import compute_workflow_hash
from spectra_sherpa.app.services.heldout_history import _governed_elsewhere
from spectra_sherpa.app.services.retained_regression_comparison import (
    _BoundedOutputReader,
    retained_regression_evidence,
)
from spectra_sherpa.app.services.run_params import build_effective_params_snapshot
from spectra_sherpa.app.services.scientific_comparison import run_evidence_reference


async def prepare_pls_variant(session, source, request, nodes, edges):
    if source.project_id != request.project_id:
        raise HTTPException(404, "Source sheet unavailable in this project.")
    run = await session.scalar(
        select(ExecutionRun)
        .where(
            ExecutionRun.id == request.run_id,
            ExecutionRun.workflow_id == source.id,
            ExecutionRun.user_id == source.user_id,
            ExecutionRun.project_id == source.project_id,
        )
        .with_for_update()
    )
    if run is None:
        raise HTTPException(404, "Baseline run unavailable for this sheet.")
    if run.status != "completed" or run.source_type != "auto" or await _governed_elsewhere(session, run):
        raise HTTPException(409, "This run cannot be reused for exploratory analysis.")
    if source.fold_validation_plan is not None or source.integrity_hash != run.integrity_hash:
        raise HTTPException(409, "The sheet changed or has a governed validation plan. Inspect the original run.")
    try:
        return await to_thread(_prepare, run, request, nodes, edges)
    except (ValueError, TypeError, KeyError, AttributeError, OSError, IndexError) as exc:
        raise HTTPException(409, "Cannot verify the PCR baseline, source and split. Inspect the saved run.") from exc


def _prepare(run, request, nodes, edges):
    evidence = RunEvidence.model_validate(run.evidence_completeness)
    item = evidence.outputs["__workflow__"]["definition"]
    if item.sha256 != request.definition_sha256 or evidence.qualification != "qualified":
        raise ValueError("Stale evidence")
    read = _BoundedOutputReader(run, evidence)
    saved = read("__workflow__", "definition")
    if not run.integrity_hash or not (
        run.integrity_hash
        == saved["integrity_hash"]
        == compute_workflow_hash(saved["nodes"], saved["edges"])
        == compute_workflow_hash(nodes, edges)
    ):
        raise ValueError("Graph changed")
    model, source_id = _baseline_path(nodes, edges, request.model_node_id)
    model_id = model["node_id"]
    records, _, complete = retained_regression_evidence(run)
    held = [record for record in records if record.role == "held_out"]
    if not complete or len(held) != 1 or not held[0].population.partition_digest:
        raise ValueError("Missing held-out evidence")
    current = build_effective_params_snapshot(SimpleNamespace(**node) for node in nodes)
    if current != run.params_snapshot:
        raise ValueError("Effective parameters changed")
    before = current[model_id]
    model.update(
        node_type="model.fitted_pls",
        label="Fit exploratory PLS",
        parameters={"n_components": before["n_components"], "scale": before["scale"], "component_fit_mode": "manual"},
        annotation=None,
    )
    after = build_effective_params_snapshot([SimpleNamespace(**model)])[model_id]
    return {
        "schema_version": "spectrasherpa-pls-variant/1",
        "purpose": "exploratory",
        "project_id": run.project_id,
        "parent_workflow_id": run.workflow_id,
        "parent_run_id": run.id,
        "parent_evidence_revision": run_evidence_reference(run).revision,
        "parent_definition_sha256": item.sha256,
        "parent_template": saved.get("template_origin"),
        "source_digest": read(source_id, "exclusions")["source_digest"],
        "partition_digest": held[0].population.partition_digest,
        "model_node_id": model_id,
        "before": {"node_type": "model.fitted_pcr", "settings": before},
        "after": {"node_type": "model.fitted_pls", "settings": after},
    }


def _baseline_path(nodes, edges, model_id):
    # Scope this first method change to a single direct holdout. Refuse
    # extra consumers, alternative targets or disconnected evaluation paths.
    steps = {node["node_type"]: node for node in nodes}
    if len(steps) != len(nodes) or set(steps) != {
        "data.file_load",
        "data.train_test_split",
        "model.fitted_pcr",
        "model.predict_regression",
        "diagnostics.labeled_regression_evaluator",
    }:
        raise ValueError("Expected a single direct PCR evaluation")
    model = steps["model.fitted_pcr"]
    source = steps["data.file_load"]["node_id"]
    split = steps["data.train_test_split"]["node_id"]
    predict = steps["model.predict_regression"]["node_id"]
    evaluate = steps["diagnostics.labeled_regression_evaluator"]["node_id"]
    expected = {
        (source, "default", split, "X"),
        (split, "X_train", model_id, "default"),
        (model_id, "fitted_state", predict, "fitted_state"),
        (split, "X_test", predict, "default"),
        (predict, "default", evaluate, "default"),
        (split, "y_test", evaluate, "y_true"),
        (split, "X_test", evaluate, "sample_context"),
    }
    actual = {(e["from_node_id"], e["from_output"], e["to_node_id"], e["to_input"]) for e in edges}
    if model["node_id"] != model_id or actual != expected or len(actual) != len(edges):
        raise ValueError("Different model or evaluation bindings")
    return model, source
