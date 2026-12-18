"""Transfer only the verified raw water PCR settings to fresh project data."""

import hashlib
from asyncio import to_thread

import numpy as np
from fastapi import HTTPException

from spectra_sherpa.app.lib.local_example_pack import BUNDLED_PACK
from spectra_sherpa.app.schemas.workflows import WorkflowCreate
from spectra_sherpa.app.services.dag.fitted_input_identity import canonical_signal_units, fitted_input_identity
from spectra_sherpa.app.services.fruit_evidence import fruit_claim
from spectra_sherpa.app.services.pls_variant import verified_pcr_baseline
from spectra_sherpa.io import ingest, select_asset


def _check_personal_data(dataset, target, claim):
    # Revision 1 specifies raw absorbance in the protocol. The deposited CSV
    # has no signal units, so matching two missing declarations is unsafe.
    reference = BUNDLED_PACK / claim["source"]["bundled_file"]
    if hashlib.sha256(reference.read_bytes()).hexdigest() != claim["source"]["sha256"]:
        raise ValueError("Reference changed")
    original = select_asset(ingest(reference), asset_id=None).dataset
    identity = fitted_input_identity(dataset, features=dataset.X.shape[1])
    expected = fitted_input_identity(original, features=original.X.shape[1])
    if (
        dataset.data_role != "X_spectra"
        or dataset.domain.technique != "NIR"
        or identity["axis"] != expected["axis"]
        or identity["signal_units"] != "absorbance"
        or canonical_signal_units(identity["signal_quantity"]) not in (None, "absorbance")
        or dataset.domain.expected_units not in (None, "nm")
    ):
        raise HTTPException(422, "Select NIR absorbance on the original 381–1065 nm wavelength grid.")
    settings = claim["settings"]
    context = dataset.target_context
    if (
        target.column != settings["target"]
        or target.units != settings["units"]
        or target.target_type != "continuous"
        or context.target_type != target.target_type
        or context.target_units != target.units
        or context.response_columns() != {target.column}
        or dataset.target is None
        or dataset.target.size != len(dataset.X)
        or not np.isfinite(dataset.target).all()
        or not np.isfinite(dataset.X).all()
    ):
        raise HTTPException(422, "Select finite spectra with one continuous Water content response in percent.")
    if dataset.sample_axis is not None and dataset.sample_axis.include_mask is not None:
        if not np.all(dataset.sample_axis.include_mask):
            raise HTTPException(422, "Use the complete file without specimen exclusions.")
    table = dataset.sample_axis.sample_table or {} if dataset.sample_axis is not None else {}
    if dataset.meta.get("csv.assignment_column") or {"source_partition", "provider_phase"}.intersection(table):
        raise HTTPException(422, "Use new observations without source assignments.")
    ids = table.get("specimen_id", [])
    if (
        len(ids) != len(dataset.X)
        or any(v is None or not str(v).strip() for v in ids)
        or len({str(v).strip() for v in ids}) != len(ids)
    ):
        raise HTTPException(422, "This random holdout requires one row per identified specimen_id.")
    # Catch re-exported, reordered or partial study data even under new IDs.
    reference_rows = {row.tobytes() for row in np.asarray(original.X, dtype="<f8")}
    if any(row.tobytes() in reference_rows for row in np.asarray(dataset.X, dtype="<f8")):
        raise HTTPException(422, "The selected data include spectra from the study.")


async def prepare_personal_pcr(session, source, request, nodes, edges):
    from spectra_sherpa.app.api.v1.routes.workflow_templates import (
        DataBindingSpec,
        _apply_binding_to_template_source,
        _starter_validation_preview,
        _validate_binding,
    )

    baseline, _, receipt = await verified_pcr_baseline(session, source, request, nodes, edges)
    claim = fruit_claim()
    settings = {key: baseline["before"]["settings"][key] for key in ("n_components", "scale")}
    if (
        receipt is None
        or receipt.claim_id != claim["id"]
        or receipt.claim_revision != 1
        or claim["revision"] != 1
        or receipt.source_sha256 != claim["source"]["sha256"]
        or any(value != claim["settings"][key] for key, value in settings.items())
    ):
        raise HTTPException(409, "Select the verified raw water PCR study run.")
    original = next(node for node in nodes if node["node_type"] == "data.file_load")
    if (
        request.experiment_id == original["parameters"].get("experiment_id")
        or request.file_id == original["parameters"].get("file_id")
        or request.target_authority.source_digest == receipt.source_sha256
    ):
        raise HTTPException(422, "Select a different dataset for the new analysis.")
    datasets = []
    binding, _ = await _validate_binding(
        session,
        source.user_id,
        DataBindingSpec(
            experiment_id=request.experiment_id,
            file_id=request.file_id if request.dataset_view_id is None else None,
            file_ids=[request.file_id] if request.dataset_view_id is not None else None,
            dataset_view_id=request.dataset_view_id,
            dataset_view_sha256=request.dataset_view_sha256,
            target_authority=request.target_authority,
        ),
        source.project_id,
        validated_datasets=datasets,
    )
    (dataset,) = datasets
    try:
        await to_thread(_check_personal_data, dataset, request.target_authority, claim)
    except (AttributeError, ValueError, IndexError, TypeError, OSError) as exc:
        raise HTTPException(422, "Cannot verify the spectra and study input requirements.") from exc
    parameters = {
        "data.train_test_split": request.model_dump(include={"split_method", "test_size", "random_seed"}),
        "model.fitted_pcr": settings,
    }
    fresh = [
        {
            **{k: node[k] for k in ("node_id", "node_type", "position_x", "position_y")},
            "parameters": parameters.get(node["node_type"], {}),
        }
        for node in nodes
    ]
    key = original["node_id"]
    _apply_binding_to_template_source(next(node for node in fresh if node["node_id"] == key), binding)
    preview = await _starter_validation_preview(fresh, edges, {key: dataset}, {key: binding})
    if preview["status"] != "feasible" or len(preview["splits"]) != 1:
        raise HTTPException(422, preview.get("reason") or "Cannot verify the new holdout.")
    return WorkflowCreate(name=request.name, project_id=source.project_id, nodes=fresh, edges=edges)
