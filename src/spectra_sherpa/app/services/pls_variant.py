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
from spectra_sherpa.app.services.pcr_holdout import direct_pcr_path
from spectra_sherpa.app.services.retained_regression_comparison import (
    _BoundedOutputReader,
    retained_regression_evidence,
)
from spectra_sherpa.app.services.run_params import build_effective_params_snapshot
from spectra_sherpa.app.services.scientific_comparison import run_evidence_reference


async def prepare_pls_variant(session, source, request, nodes, edges):
    baseline, model, _ = await verified_pcr_baseline(session, source, request, nodes, edges)
    before = baseline["before"]["settings"]
    model_id = model["node_id"]
    model.update(
        node_type="model.fitted_pls",
        label="Fit exploratory PLS",
        parameters={"n_components": before["n_components"], "scale": before["scale"], "component_fit_mode": "manual"},
        annotation=None,
    )
    after = build_effective_params_snapshot([SimpleNamespace(**model)])[model_id]
    return {
        **baseline,
        "schema_version": "spectrasherpa-pls-variant/1",
        "purpose": "exploratory",
        "after": {"node_type": "model.fitted_pls", "settings": after},
    }


async def verified_pcr_baseline(session, source, request, nodes, edges):
    """Verify the unchanged saved graph and held-out evidence before any edits."""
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
    model, source_id = direct_pcr_path(nodes, edges, request.model_node_id)
    model_id = model["node_id"]
    records, _, complete = retained_regression_evidence(run)
    held = [record for record in records if record.role == "held_out"]
    if not complete or len(held) != 1 or not held[0].population.partition_digest:
        raise ValueError("Missing held-out evidence")
    current = build_effective_params_snapshot(SimpleNamespace(**node) for node in nodes)
    if current != run.params_snapshot:
        raise ValueError("Effective parameters changed")
    before = current[model_id]
    receipt = None
    parent_claim = None
    if "fruit_comparison" in evidence.outputs["__workflow__"]:
        from spectra_sherpa.app.services.fruit_evidence import FruitComparison
        from spectra_sherpa.app.services.run_validation_summary import validation_summary

        # Only carry the claim that the saved report can still substantiate.
        checked = validation_summary(run, saved)["fruit_comparison"]
        if checked is None:
            raise ValueError("Unverified parent comparison")
        receipt = FruitComparison.model_validate(checked)
        if receipt.partition_digest != held[0].population.partition_digest:
            raise ValueError("Parent claim partition changed")
        parent_claim = {"id": receipt.claim_id, "revision": receipt.claim_revision}
    return (
        {
            "project_id": run.project_id,
            "parent_workflow_id": run.workflow_id,
            "parent_run_id": run.id,
            "parent_evidence_revision": run_evidence_reference(run).revision,
            "parent_definition_sha256": item.sha256,
            "parent_template": saved.get("template_origin"),
            "parent_claim": parent_claim,
            "source_digest": read(source_id, "exclusions")["source_digest"],
            "partition_digest": held[0].population.partition_digest,
            "model_node_id": model_id,
            "before": {"node_type": "model.fitted_pcr", "settings": before},
        },
        model,
        receipt,
    )
