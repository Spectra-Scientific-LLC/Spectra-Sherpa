"""Immutable pre-change model proofs, not fixtures relabeled with old hashes."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest

import spectra_sherpa.app.services.dag.nodes  # noqa: F401
from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset, SpectralAxis
from spectra_sherpa.app.services.dag.historical_contracts import HistoricalReconstructionContext
from spectra_sherpa.app.services.dag.node_base import node_registry
from spectra_sherpa.app.services.dag.nodes.modeling.saved_native_model import STATE_ARRAY, apply_saved_native_model
from spectra_sherpa.app.services.dag.validation_graph import (
    ValidationGraphError,
    assert_admitted_validation_graph,
    validation_graph_from_dict,
)
from spectra_sherpa.app.types import type_registry
from spectra_sherpa.core.canonical_artifact import CanonicalArtifactStoreError, ReadOnlyCanonicalArtifactReader
from spectra_sherpa.core.contract_compatibility import (
    inspection_predecessor_catalog,
    predecessor_catalog,
    saved_state_compatibilities,
    saved_state_predecessor_is_compatible,
)
from spectra_sherpa.core.execution_runtime import ExecutionRuntime
from spectra_sherpa.core.node_identity import node_contract_digest_is_compatible
from spectra_sherpa.execution_contract_vocabulary import NodeExecutionContract
from spectra_sherpa.sdk.canonical_capsule import CanonicalWorkflowCapsule
from spectra_sherpa.sdk.canonical_fitted_artifact import CanonicalFittedArtifact
from spectra_sherpa.sdk.fitted_state_custody import fitted_state_custody_capability

_FIXTURE = Path(__file__).parent / "fixtures/batch_predecessor_models.json"
_FIXTURE_SHA256 = "ad629f833b50177335b35d5681196f515e85558dc7e26057155955cee6ba2f58"
_OPERATIONS = ("model.fitted_pls", "model.fitted_pcr", "model.fitted_svr", "model.fitted_linear_regression")


@pytest.fixture
def historical():
    if not type_registry.is_loaded:
        type_registry.load(Path(__file__).resolve().parents[1] / "src/spectra_sherpa/app/types")
    raw = _FIXTURE.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == _FIXTURE_SHA256
    return json.loads(raw)


def _dataset(fixture):
    return SherpaDataset(
        X=np.asarray(fixture["X"]),
        target=np.asarray(fixture["y"]),
        feature_axis=SpectralAxis(values=np.asarray(fixture["axis"]), units="cm-1"),
    )


@pytest.mark.parametrize("entry", saved_state_compatibilities(), ids=lambda e: e.operation_id)
def test_exact_directional_application_compatibility(entry):
    assert node_contract_digest_is_compatible(entry.operation_id, entry.predecessor_digest, entry.consumer_digest)
    assert saved_state_predecessor_is_compatible(
        entry.predecessor_digest, entry.consumer_digest, serializer=entry.serializer
    )
    assert not saved_state_predecessor_is_compatible(
        entry.consumer_digest, entry.predecessor_digest, operation_id=entry.operation_id
    )
    for predecessor, consumer, operation, serializer in (
        ("f" * 64, entry.consumer_digest, entry.operation_id, entry.serializer),
        (entry.predecessor_digest, "f" * 64, entry.operation_id, entry.serializer),
        (entry.predecessor_digest, entry.consumer_digest, "model.other", entry.serializer),
        (entry.predecessor_digest, entry.consumer_digest, entry.operation_id, "wrong/1"),
    ):
        assert not saved_state_predecessor_is_compatible(
            predecessor, consumer, operation_id=operation, serializer=serializer
        )


def test_scientific_authority_compatibility_is_exact_and_classifies_current_custody():
    from spectra_sherpa.core.contract_compatibility import (
        _AUTOMATIC_PLS_APPLICATION_PREDECESSORS,
        _BASELINE_CV_APPLICATION_PREDECESSORS,
        _BOARD_RESPONSE_UNIT_PREDECESSORS,
        _CV_LEDGER_APPLICATION_PREDECESSORS,
        _DIAGNOSTIC_REFUSAL_PREDECESSORS,
        _FEATURE_PRESENTATION_PREDECESSORS,
        _HANDOFF_PRESENTATION_PREDECESSORS,
        _PACK_RETENTION_APPLICATION_PREDECESSORS,
        _PCA_DISPLAY_INPUT_REUSE_PREDECESSORS,
        _PLSDA_DIAGNOSTIC_IDENTITY_PREDECESSORS,
        _PLSDA_INDEPENDENCE_READERS,
        _PREPROCESSING_APPLICATION_PREDECESSORS,
        _SCIENTIFIC_AUDIT_PREDECESSORS,
        _SCIENTIFIC_AUTHORITY_PREDECESSORS,
        _WORKFLOW_POPULATION_PREDECESSORS,
        _preflight_saved_state_compatibilities,
        _rpd_saved_state_compatibilities,
        _v071_merge_saved_state_compatibilities,
        _v075_saved_state_compatibilities,
    )

    audited = {entry.operation_id for entry in _SCIENTIFIC_AUDIT_PREDECESSORS}
    current_entries = tuple(_SCIENTIFIC_AUDIT_PREDECESSORS) + tuple(
        entry
        for entry in (
            tuple(e for e in _SCIENTIFIC_AUTHORITY_PREDECESSORS if e.operation_id == "model.parafac")
            + tuple(e for e in _FEATURE_PRESENTATION_PREDECESSORS if e.operation_id == "model.fitted_pls")
            + tuple(e for e in _DIAGNOSTIC_REFUSAL_PREDECESSORS if e.operation_id not in {"model.ica", "model.mcr_als"})
        )
        if entry.operation_id not in audited
    )
    updated = {entry.operation_id for entry in _WORKFLOW_POPULATION_PREDECESSORS}
    current_entries = tuple(_WORKFLOW_POPULATION_PREDECESSORS) + tuple(
        entry for entry in current_entries if entry.operation_id not in updated
    )
    current_entries = tuple(_PCA_DISPLAY_INPUT_REUSE_PREDECESSORS) + tuple(
        entry for entry in current_entries if entry.operation_id != "model.pca"
    )
    handoff_operations = {entry.operation_id for entry in _HANDOFF_PRESENTATION_PREDECESSORS}
    current_entries = tuple(_HANDOFF_PRESENTATION_PREDECESSORS) + tuple(
        entry for entry in current_entries if entry.operation_id not in handoff_operations
    )
    automatic_operations = {entry.operation_id for entry in _AUTOMATIC_PLS_APPLICATION_PREDECESSORS}
    current_entries = tuple(_AUTOMATIC_PLS_APPLICATION_PREDECESSORS) + tuple(
        entry for entry in current_entries if entry.operation_id not in automatic_operations
    )
    current_entries = tuple(_PLSDA_INDEPENDENCE_READERS) + tuple(
        entry for entry in current_entries if entry.operation_id != "classification.plsda"
    )
    promoted = {entry.operation_id for entry in _PREPROCESSING_APPLICATION_PREDECESSORS}
    current_entries = tuple(_PREPROCESSING_APPLICATION_PREDECESSORS) + tuple(
        entry for entry in current_entries if entry.operation_id not in promoted
    )
    current_entries = tuple(_PLSDA_DIAGNOSTIC_IDENTITY_PREDECESSORS) + tuple(
        entry for entry in current_entries if entry.operation_id != "classification.plsda"
    )
    baseline_cv_operations = {entry.operation_id for entry in _BASELINE_CV_APPLICATION_PREDECESSORS}
    current_entries = tuple(_BASELINE_CV_APPLICATION_PREDECESSORS) + tuple(
        entry for entry in current_entries if entry.operation_id not in baseline_cv_operations
    )
    custody_operations = {entry.operation_id for entry in current_entries}
    promoted = {entry.operation_id for entry in _PACK_RETENTION_APPLICATION_PREDECESSORS}
    current_entries = tuple(
        e for e in _PACK_RETENTION_APPLICATION_PREDECESSORS if e.operation_id in custody_operations
    ) + tuple(entry for entry in current_entries if entry.operation_id not in promoted)
    current_operations = {entry.operation_id for entry in _BOARD_RESPONSE_UNIT_PREDECESSORS}
    current_entries = tuple(
        e for e in _BOARD_RESPONSE_UNIT_PREDECESSORS if e.operation_id in custody_operations
    ) + tuple(entry for entry in current_entries if entry.operation_id not in current_operations)
    cv_operations = {entry.operation_id for entry in _CV_LEDGER_APPLICATION_PREDECESSORS}
    current_entries = tuple(
        entry for entry in _CV_LEDGER_APPLICATION_PREDECESSORS if entry.operation_id in custody_operations
    ) + tuple(entry for entry in current_entries if entry.operation_id not in cv_operations)
    import_entries = _v075_saved_state_compatibilities()
    import_operations = {entry.operation_id for entry in import_entries}
    current_entries = tuple(entry for entry in import_entries if entry.operation_id in custody_operations) + tuple(
        entry for entry in current_entries if entry.operation_id not in import_operations
    )
    merge_entries = _v071_merge_saved_state_compatibilities()
    merge_operations = {entry.operation_id for entry in merge_entries}
    current_entries = tuple(entry for entry in merge_entries if entry.operation_id in custody_operations) + tuple(
        entry for entry in current_entries if entry.operation_id not in merge_operations
    )
    current_entries = _rpd_saved_state_compatibilities() + tuple(
        entry for entry in current_entries if entry.operation_id != "model.fitted_pls"
    )
    preflight = _preflight_saved_state_compatibilities()
    operations = {entry.operation_id for entry in preflight}
    assert operations == {"model.fitted_pcr", "model.fitted_svr", "model.fitted_linear_regression"}
    # Every previously admitted producer stays readable, plus the released consumer itself.
    for operation in operations:
        previous = [e for e in current_entries if e.operation_id == operation]
        assert previous
        assert {e.predecessor_digest for e in preflight if e.operation_id == operation} == {
            digest for e in previous for digest in (e.predecessor_digest, e.consumer_digest)
        }
    current_entries = preflight + tuple(entry for entry in current_entries if entry.operation_id not in operations)
    for entry in current_entries:
        current = node_registry.get_metadata(entry.operation_id).resolved_execution_contract()
        assert current.digest == entry.consumer_digest
        assert current.payload["fitted_state_serializer"] == entry.serializer
        assert saved_state_predecessor_is_compatible(
            entry.predecessor_digest,
            entry.consumer_digest,
            operation_id=entry.operation_id,
            serializer=entry.serializer,
        )
        assert not saved_state_predecessor_is_compatible(
            entry.consumer_digest,
            entry.predecessor_digest,
            operation_id=entry.operation_id,
            serializer=entry.serializer,
        )
        assert not saved_state_predecessor_is_compatible(
            entry.predecessor_digest,
            "0" * 64,
            operation_id=entry.operation_id,
            serializer=entry.serializer,
        )
        new = fitted_state_custody_capability(entry.serializer, entry.consumer_digest)
        # Application compatibility does not grant historical packages a new
        # export capability. Classify the reviewed current producer only.
        expected = (
            "retains_training_rows"
            if entry.operation_id in {"classification.knn", "model.fitted_svr"}
            else "data_free_application_state"
        )
        assert new.custody_class == expected


def test_historical_reviewed_source_components_preserve_their_frozen_endpoint():
    catalog = predecessor_catalog()
    context = HistoricalReconstructionContext()
    component_phase_digests = {
        "model.dbscan": "5fae2be3e60e35b85b13cb9b80eb09b171743f319bed7dd48b13a8265f31690a",
        "model.hca": "0adc84cec3ce752df725518210701d744af62e2cbfd6cd3396eab0d3bce8495b",
        "model.kmeans": "c65f7f11e6d2089abdec190e2c7aee80088eed4f2545ce55c0b92db1b2ebef30",
        "model.parafac": "caa04a3f25923cfc7d83fe38defd47db25fcb10be1375d51d516ebc82b544ac0",
        "classification.plsda": "50f7565a6e8ef6e6ce7b92e730588b9f1d1ef334015a8cf50555a793ed7815a2",
        "model.load_apply": "2f8785e9894436099e4e8de2755aa4107fa8930aba90ba597efacd8023b1bfbc",
        "model.apply_fitted_linear_regression": "520728c0451ffd8f5904ea5c3227c40698d601647365a6e38bebf69144d78e2c",
        "model.apply_fitted_pcr": "f09403b8c0f41c32ea591a1761e9e8dfa57149746634c5748be9b27d876f228c",
        "model.apply_fitted_pls": "cd9c84a4d7b44d1768db8f627418c8e04899a2a1fb8b8aeb44016cbaa42df648",
        "model.apply_fitted_svr": "265de5fa6c87e0629cffcaa742da2c84a1fc3ed848ac1c8750fbd7f83d640a58",
        "model.fitted_linear_regression": "2126706c399de312076750bc4d54f33fb1736e88b3eb70df26b36ab38d25dba6",
        "model.fitted_pcr": "a5c5f2391a6d4fe5edb50253b6ddbc28759d4484ab95969e06174c4ed8b25f71",
        "model.fitted_pls": "404bb89c9299a89b972ca02379148ef4ed3f92b437510cc4ca1fa4d6cad43b7f",
        "model.fitted_svr": "6fd3f58b2f4a69418498edb4979f9dc45c0685b4f84510f779b281dca5afd8b6",
    }
    reviewed_changes = {
        "model.apply_fitted_linear_regression": [
            "spectra_sherpa.app.lib.fitted_state",
            "spectra_sherpa.app.services.dag.fitted_input_identity",
            "spectra_sherpa.app.services.dag.nodes.modeling._artifact_builder",
            "spectra_sherpa.app.services.dag.nodes.modeling.fitted_pls_node",
            "spectra_sherpa.app.services.dag.nodes.modeling.regression_nodes",
            "spectra_sherpa.app.services.dag.nodes.modeling.saved_native_model",
        ],
        "model.apply_fitted_pcr": [
            "spectra_sherpa.app.lib.fitted_state",
            "spectra_sherpa.app.services.dag.fitted_input_identity",
            "spectra_sherpa.app.services.dag.nodes.modeling._artifact_builder",
            "spectra_sherpa.app.services.dag.nodes.modeling.fitted_pls_node",
            "spectra_sherpa.app.services.dag.nodes.modeling.regression_nodes",
            "spectra_sherpa.app.services.dag.nodes.modeling.saved_native_model",
        ],
        "model.apply_fitted_svr": [
            "spectra_sherpa.app.lib.fitted_state",
            "spectra_sherpa.app.services.dag.fitted_input_identity",
            "spectra_sherpa.app.services.dag.nodes.modeling._artifact_builder",
            "spectra_sherpa.app.services.dag.nodes.modeling.fitted_pls_node",
            "spectra_sherpa.app.services.dag.nodes.modeling.regression_nodes",
            "spectra_sherpa.app.services.dag.nodes.modeling.saved_native_model",
        ],
        "model.dbscan": [
            "spectra_sherpa.app.services.dag.nodes.modeling.clustering_nodes",
            "spectra_sherpa.app.services.dag.nodes.modeling.saved_native_model",
        ],
        "model.fitted_linear_regression": [
            "spectra_sherpa.app.lib.fitted_state",
            "spectra_sherpa.app.services.dag.fitted_input_identity",
            "spectra_sherpa.app.services.dag.nodes.modeling._artifact_builder",
            "spectra_sherpa.app.services.dag.nodes.modeling.fitted_pls_node",
            "spectra_sherpa.app.services.dag.nodes.modeling.regression_nodes",
            "spectra_sherpa.app.services.dag.nodes.modeling.saved_native_model",
        ],
        "model.fitted_pcr": [
            "spectra_sherpa.app.lib.fitted_state",
            "spectra_sherpa.app.services.dag.fitted_input_identity",
            "spectra_sherpa.app.services.dag.nodes.modeling._artifact_builder",
            "spectra_sherpa.app.services.dag.nodes.modeling.fitted_pls_node",
            "spectra_sherpa.app.services.dag.nodes.modeling.regression_nodes",
            "spectra_sherpa.app.services.dag.nodes.modeling.saved_native_model",
        ],
        "model.fitted_pls": [
            "distribution.scipy",
            "spectra_sherpa.app.lib.numerical_scaling",
            "spectra_sherpa.app.lib.pca_numerics",
            "spectra_sherpa.app.services.dag.nodes.modeling.component_validation",
            "spectra_sherpa.app.services.dag.nodes.modeling.fitted_pls_node",
            "spectra_sherpa.app.services.dag.nodes.modeling.pls_applicability",
            "spectra_sherpa.app.services.dag.nodes.modeling.pls_component_curve",
            "spectra_sherpa.app.services.dag.nodes.modeling.pls_core",
            "spectra_sherpa.app.services.dag.nodes.modeling.saved_native_model",
            "spectra_sherpa.app.services.dag.nodes.selection._vip",
            "spectra_sherpa.core.specimen_independence",
        ],
        "model.fitted_svr": [
            "spectra_sherpa.app.lib.fitted_state",
            "spectra_sherpa.app.services.dag.fitted_input_identity",
            "spectra_sherpa.app.services.dag.nodes.modeling._artifact_builder",
            "spectra_sherpa.app.services.dag.nodes.modeling.fitted_pls_node",
            "spectra_sherpa.app.services.dag.nodes.modeling.regression_nodes",
            "spectra_sherpa.app.services.dag.nodes.modeling.saved_native_model",
        ],
        "model.hca": [
            "spectra_sherpa.app.services.dag.nodes.modeling.clustering_nodes",
            "spectra_sherpa.app.services.dag.nodes.modeling.saved_native_model",
        ],
        "model.kmeans": [
            "spectra_sherpa.app.services.dag.nodes.modeling.clustering_nodes",
            "spectra_sherpa.app.services.dag.nodes.modeling.saved_native_model",
        ],
        "model.load_apply": [
            "spectra_sherpa.app.lib.fitted_state",
            "spectra_sherpa.app.lib.pca",
            "spectra_sherpa.app.services.dag.legacy_model_application",
            "spectra_sherpa.app.services.dag.nodes.classification.plsda_state",
            "spectra_sherpa.app.services.dag.nodes.modeling.load_apply_node",
            "spectra_sherpa.app.services.dag.nodes.modeling.pca_nodes",
            "spectra_sherpa.app.services.dag.nodes.modeling.saved_native_model",
            "spectra_sherpa.app.services.dag.nodes.preprocessing.derivative_node",
            "spectra_sherpa.app.services.dag.nodes.preprocessing.emsc_node",
            "spectra_sherpa.app.services.dag.nodes.preprocessing.normalize_node",
            "spectra_sherpa.app.services.dag.nodes.preprocessing.penalized_baseline_node",
            "spectra_sherpa.app.services.dag.nodes.preprocessing.scale_node",
            "spectra_sherpa.app.services.dag.nodes.preprocessing.smooth_node",
            "spectra_sherpa.app.services.dag.nodes.selection.variable_select_node",
            "spectra_sherpa.core.execution_runtime",
            "spectra_sherpa.core.model_artifact",
        ],
        "model.parafac": [
            "spectra_sherpa.app.lib.sample_identity",
            "spectra_sherpa.app.services.dag.io_contracts",
            "spectra_sherpa.app.services.dag.meta_helpers",
            "spectra_sherpa.app.services.dag.nodes.modeling.parafac_node",
            "spectra_sherpa.app.services.dag.nodes.modeling.saved_native_model",
        ],
    }
    reviewed_changes["model.fitted_pls"] = sorted(
        [
            *reviewed_changes["model.fitted_pls"],
            "spectra_sherpa.app.lib.comparison_identity",
            "spectra_sherpa.app.lib.sample_identity",
            "spectra_sherpa.app.services.dag.regression_comparison",
        ]
    )
    for operation, archived in catalog["contracts"].items():
        current = NodeExecutionContract.from_dict(
            inspection_predecessor_catalog("a66a3b73b19b1e864df07a5e1622b8f8c9fa75b65a36b83ee2b7c3b84da680cf")[
                "contracts"
            ][operation]["payload"]
        )
        assert current.digest == component_phase_digests.get(operation, catalog["current_contracts"][operation])
        if operation in component_phase_digests:
            # Exact reviewed consumers admit read-only historical inspection,
            # never graph execution or a live predecessor implementation.
            historical = context.contract(operation, archived["digest"])
        else:
            historical = context.contract(operation, archived["digest"])
        old = {c["component_id"]: c["digest"] for c in historical.payload["implementation_components"]}
        new = {c["component_id"]: c["digest"] for c in current.payload["implementation_components"]}
        assert old.keys() <= new.keys()
        assert sorted(k for k in new if old.get(k) != new[k]) == reviewed_changes[operation]
    assert context.profile().digest == catalog["profile"]["profile_digest"]
    assert not {e.operation_id for e in saved_state_compatibilities()} & {
        "model.hca",
        "model.dbscan",
        "model.load_apply",
    }


@pytest.mark.parametrize("operation", _OPERATIONS)
def test_previous_custody_is_unchanged_and_current_custody_is_explicit(operation):
    entry = next(e for e in saved_state_compatibilities() if e.operation_id == operation)
    old = fitted_state_custody_capability(entry.serializer, entry.predecessor_digest)
    new = fitted_state_custody_capability(entry.serializer, entry.consumer_digest)
    assert new.custody_class == old.custody_class
    assert (new.custody_class == "retains_training_rows") == (operation == "model.fitted_svr")


@pytest.mark.parametrize("operation", _OPERATIONS)
def test_real_predecessor_native_model_predicts_without_refitting(historical, operation, monkeypatch):
    case = historical["cases"][operation]
    original = deepcopy(case)
    producer = type(node_registry.create_node(operation, "refit-forbidden", {}))
    monkeypatch.setattr(producer, "fit_fitted_state", lambda *a, **k: pytest.fail("application attempted refit"))
    dataset = _dataset(historical)
    arrays = {STATE_ARRAY: np.frombuffer(case["native_state_utf8"].encode(), dtype=np.uint8)}
    result = apply_saved_native_model(case["manifest"], arrays, dataset, dataset.X)
    np.testing.assert_allclose(result["predictions"].ravel(), np.asarray(case["predictions"]).ravel(), rtol=1e-12)
    assert case == original


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", _OPERATIONS)
async def test_real_predecessor_canonical_artifact_executes_through_reader(
    historical, operation, tmp_path, monkeypatch
):
    case = historical["cases"][operation]
    manifest = json.dumps(case["canonical_artifact"], sort_keys=True, separators=(",", ":")).encode()
    artifact = CanonicalFittedArtifact.from_serialized(manifest, {k: v.encode() for k, v in case["state_utf8"].items()})
    root = tmp_path / "artifacts"
    root.mkdir(mode=0o700)
    path = artifact.write_new(root / artifact.artifact_digest)
    before = {p.relative_to(path): p.read_bytes() for p in path.rglob("*") if p.is_file()}
    reader = ReadOnlyCanonicalArtifactReader(
        tmp_path, artifact_root=root, allowed_artifact_digests=(artifact.artifact_digest,)
    )
    member = artifact.payload["state_members"][0]
    binding = {
        "artifact_digest": artifact.artifact_digest,
        "state_node_id": member["node_id"],
        "state_digest": member["state_digest"],
        "state_content_digest": member["state_content_digest"],
        "serializer": member["serializer"],
        "source_contract_digest": member["contract_digest"],
    }
    producer = type(node_registry.create_node(operation, "refit-forbidden", {}))
    monkeypatch.setattr(producer, "fit_fitted_state", lambda *a, **k: pytest.fail("application attempted refit"))
    node = node_registry.create_node(operation.replace("model.fitted_", "model.apply_fitted_"), "apply", binding)
    node.bind_execution_runtime(ExecutionRuntime(canonical_artifact_reader=reader))
    result = await node.execute(_dataset(historical))
    np.testing.assert_allclose(result.outputs["default"].ravel(), np.asarray(case["predictions"]).ravel(), rtol=1e-12)
    assert {p.relative_to(path): p.read_bytes() for p in path.rglob("*") if p.is_file()} == before
    current = node_registry.get_metadata(operation).resolved_execution_contract()
    for field in ("source_contract_digest", "state_content_digest", "serializer"):
        damaged = {**binding, field: "f" * 64}
        with pytest.raises(CanonicalArtifactStoreError):
            reader.load_bound_state(
                damaged, expected_source_contract_digest=current.digest, expected_serializer=binding["serializer"]
            )


@pytest.mark.parametrize("operation", _OPERATIONS)
def test_historical_graph_preserves_identity_but_cannot_execute(historical, operation):
    wire = historical["cases"][operation]["graph"]
    restored = HistoricalReconstructionContext().graph(wire)
    assert restored.as_dict() == wire
    with pytest.raises(ValidationGraphError, match="historical or noncanonical"):
        assert_admitted_validation_graph(restored, require_live_runtime=False)
    with pytest.raises(ValidationGraphError):
        validation_graph_from_dict(wire, require_live_runtime=False)
    altered = deepcopy(wire)
    altered["nodes"][0]["contract_digest"] = "f" * 64
    with pytest.raises(ValidationGraphError):
        HistoricalReconstructionContext().graph(altered)
    if operation == "model.fitted_pls":
        altered = deepcopy(wire)
        model = next(node for node in altered["nodes"] if node["operation_id"] == operation)
        model["parameters"]["component_selection_rule"] = "manual_parameter"
        altered["graph_digest"] = hashlib.sha256(
            json.dumps(
                {key: value for key, value in altered.items() if key != "graph_digest"},
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=True,
                allow_nan=False,
            ).encode()
        ).hexdigest()
        with pytest.raises(ValidationGraphError, match="post-profile controls"):
            HistoricalReconstructionContext().graph(altered)


def test_real_predecessor_capsule_reads_without_rewriting_any_identity(historical):
    assert CanonicalWorkflowCapsule.from_dict(historical["capsule"]).as_dict() == historical["capsule"]


def test_historical_execution_evidence_requires_explicit_context_and_rejects_changed_witness(historical):
    from spectra_sherpa.sdk.canonical_execution_evidence import (
        CanonicalExecutionEvidence,
        CanonicalExecutionEvidenceError,
    )

    wire = historical["capsule"]["execution_evidence"]
    with pytest.raises(CanonicalExecutionEvidenceError):
        CanonicalExecutionEvidence.from_dict(wire)
    assert (
        CanonicalExecutionEvidence.from_dict(wire, historical_context=HistoricalReconstructionContext()).as_dict()
        == wire
    )
    forged = deepcopy(wire)
    node = forged["node_execution_traces"][0]["nodes"][0]
    node["contract"]["implementation_components"][0]["digest"] = "f" * 64
    with pytest.raises(CanonicalExecutionEvidenceError):
        CanonicalExecutionEvidence.from_dict(forged, historical_context=HistoricalReconstructionContext())

    # A self-consistent new source witness is still not trusted historical
    # authority. Rehash every affected trace and the enclosing evidence so the
    # refusal must come from the catalog, not an ordinary integrity mismatch.
    from spectra_sherpa.app.services.dag.stable_execution_contract import implementation_digest_for_components

    operation = node["operation_id"]
    altered_contract = node["contract"]
    altered_contract["implementation_digest"] = implementation_digest_for_components(
        altered_contract["implementation_components"]
    )
    altered_digest = NodeExecutionContract.from_dict(altered_contract).digest
    for fold in forged["node_execution_traces"]:
        for trace in fold["nodes"]:
            if trace["operation_id"] == operation:
                trace["contract"] = deepcopy(altered_contract)
                trace["contract_digest"] = altered_digest
    forged["content_digest"] = hashlib.sha256(
        json.dumps(
            {k: v for k, v in forged.items() if k != "content_digest"},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        ).encode()
    ).hexdigest()
    with pytest.raises(CanonicalExecutionEvidenceError, match="unknown historical node execution trace"):
        CanonicalExecutionEvidence.from_dict(forged, historical_context=HistoricalReconstructionContext())


@pytest.mark.parametrize("operation", _OPERATIONS)
def test_native_application_refuses_unknown_predecessor_or_serializer(historical, operation):
    case = historical["cases"][operation]
    dataset = _dataset(historical)
    for field, value in (("serializer", "wrong/1"), ("source_contract_digest", "f" * 64)):
        payload = json.loads(case["native_state_utf8"])
        payload[field] = value
        arrays = {STATE_ARRAY: np.frombuffer(json.dumps(payload).encode(), dtype=np.uint8)}
        with pytest.raises(ValueError, match="contract is incompatible"):
            apply_saved_native_model(case["manifest"], arrays, dataset, dataset.X)


def test_load_apply_prospective_binding_changes_only_reviewed_source_component():
    """Reconstruct the previous pin; do not relabel a historical execution."""
    from spectra_sherpa.app.services.dag.stable_execution_contract import implementation_digest_for_components

    current = NodeExecutionContract.from_dict(
        inspection_predecessor_catalog("a66a3b73b19b1e864df07a5e1622b8f8c9fa75b65a36b83ee2b7c3b84da680cf")["contracts"][
            "model.load_apply"
        ]["payload"]
    )
    assert current.digest == "2f8785e9894436099e4e8de2755aa4107fa8930aba90ba597efacd8023b1bfbc"
    current_payload = current.as_dict()
    preceding_payload = deepcopy(current_payload)
    # Exact source bytes from the deployed 5de2b78ad, before baseline warnings.
    deployed_sources = {
        "spectra_sherpa.app.services.dag.nodes.modeling.load_apply_node": (
            "80d66b1edbba9c8b33f85e153896adde3a70ac3ef02302b429af85be7bc9bb29"
        ),
        "spectra_sherpa.app.services.dag.nodes.preprocessing.penalized_baseline_node": (
            "28596737ad0976250978f8221758a2c011799e7a3f8de6427f65e2c6adea8c7f"
        ),
    }
    changed = [c for c in preceding_payload["implementation_components"] if c["component_id"] in deployed_sources]
    assert len(changed) == len(deployed_sources)
    for component in changed:
        assert component["digest"] != deployed_sources[component["component_id"]]
        component["digest"] = deployed_sources[component["component_id"]]
    preceding_payload["implementation_digest"] = implementation_digest_for_components(
        preceding_payload["implementation_components"]
    )
    deployed = NodeExecutionContract.from_dict(preceding_payload)
    assert deployed.digest == "a6d6a6712ac63ce16ff15d96dae43b785496c43b3ce19169b7b7b28da59ca23b"
    # Exact source bytes from immutable Git074f13ad, recorded in the review.
    old_source_sha = "a524606fd2c56c05c93e820b4ce3993fdd5e49af7447cd3a9b0d802a94426bd8"
    new_source_sha = "890b29c9afc00a40c7a35a08870b2cb0936a23c5b8d40113b23854155434de9a"
    assert (
        inspection_predecessor_catalog("a66a3b73b19b1e864df07a5e1622b8f8c9fa75b65a36b83ee2b7c3b84da680cf")[
            "source_commit"
        ]
        == "195060f430b67bfa053829c9dfddc5709e38aed3"
    )
    source = next(
        component
        for component in preceding_payload["implementation_components"]
        if component["component_id"] == "spectra_sherpa.core.model_artifact"
    )
    assert source["digest"] == new_source_sha
    source["digest"] = old_source_sha
    preceding_payload["implementation_digest"] = implementation_digest_for_components(
        preceding_payload["implementation_components"]
    )
    preceding = NodeExecutionContract.from_dict(preceding_payload)
    assert preceding.digest == "272022dfaa41de8e593ed606612f4a3fd00d8fed2b0e8ca7080d33786bc43ee2"
    assert {
        key: value
        for key, value in preceding_payload.items()
        if key not in {"implementation_components", "implementation_digest"}
    } == {
        key: value
        for key, value in current_payload.items()
        if key not in {"implementation_components", "implementation_digest"}
    }


def test_load_apply_review_keeps_historical_inspection_and_refuses_execution(historical):
    catalog = predecessor_catalog()
    original = deepcopy(catalog)
    archived = catalog["contracts"]["model.load_apply"]
    context = HistoricalReconstructionContext()
    restored = context.contract("model.load_apply", archived["digest"])
    assert restored.as_dict() == archived["payload"]
    assert restored.digest == archived["digest"]
    assert restored.digest != node_registry.get_metadata("model.load_apply").resolved_execution_contract().digest
    # Use actual immutable predecessor graph bytes, not a new graph labeled old.
    old_graph = historical["cases"]["model.fitted_pls"]["graph"]
    graph_bytes = deepcopy(old_graph)
    inspected = context.graph(old_graph)
    assert inspected.as_dict() == graph_bytes
    with pytest.raises(ValidationGraphError, match="historical or noncanonical"):
        assert_admitted_validation_graph(inspected, require_live_runtime=False)
    with pytest.raises(ValidationGraphError):
        validation_graph_from_dict(old_graph, require_live_runtime=False)
    assert not any(entry.operation_id == "model.load_apply" for entry in saved_state_compatibilities())
    with pytest.raises(ValidationGraphError):
        context.contract("model.load_apply", "f" * 64)
    assert catalog == original and predecessor_catalog() == original
