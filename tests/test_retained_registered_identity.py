"""Synthetic catalog fixtures exercising real retained source validation, never a provider fit."""

from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from spectra_sherpa.app.lib.axes import SampleAxis, SpectralAxis
from spectra_sherpa.app.lib.collection_assembly import source_collection_manifest
from spectra_sherpa.app.lib.comparison_identity import INVALID_IDENTITY_REASON, LEGACY_IDENTITY_REASON
from spectra_sherpa.app.lib.reference_artifacts import ReferenceArtifact, ReferenceArtifactRegistry, ReferenceProjection
from spectra_sherpa.app.lib.reference_dataset_packages import reference_annotation_table_digest
from spectra_sherpa.app.lib.reference_datasets import feature_axis_values_digest
from spectra_sherpa.app.lib.registered_reference_collection_identity import registered_reference_collection_identity
from spectra_sherpa.app.lib.sherpa_dataset import DatasetSourceIdentity, Provenance, SherpaDataset, TargetContext
from spectra_sherpa.app.services import retained_registered_identity as recovery
from spectra_sherpa.app.services import run_output_retention as retention
from spectra_sherpa.app.services.dag.nodes.data.split_planner import materialize_split_outputs, plan_train_test_split
from spectra_sherpa.app.services.dag.regression_comparison import build_regression_comparison
from spectra_sherpa.app.services.retained_regression_comparison import retained_regression_evidence
from spectra_sherpa.sdk.dataset_identity import public_dataset_digest


@pytest.fixture
def registered(tmp_path, monkeypatch, request):
    # The test-only catalog is synthetic; canonical scientific/source validators
    # below run unchanged. Production always loads the installed governed catalog.
    monkeypatch.setattr(retention, "settings", replace(retention.settings, data_dir=tmp_path))
    x = np.arange(48, dtype=float).reshape(12, 4)
    if getattr(request, "param", None) == "varied":
        x = np.random.default_rng(32).normal(size=x.shape)
    y = np.arange(12, dtype=float)
    lactate = y + 10
    table = {"sample_id": [f"obs-{i}" for i in range(12)], "Glucose": y.tolist(), "Lactate": lactate.tolist()}
    fields = [
        {"name": "Glucose", "index": 0, "target_type": "continuous", "units": "wt%"},
        {"name": "Lactate", "index": 1, "target_type": "continuous", "units": "wt%"},
    ]
    annotation = reference_annotation_table_digest(np.column_stack([y, lactate]), fields)
    extra = {
        "reference.projection_id": "test-projection",
        "reference.artifact_id": "test-artifact",
        "reference.artifact_sha256": "a" * 64,
        "reference.member_sha256": "b" * 64,
        "reference.package_id": "test-package",
        "reference.view_id": "test-view",
        "reference.instrument_view": "nir",
        "reference.cohort": "test-cohort",
        "reference.annotation_table_sha256": annotation,
    }
    root = SherpaDataset(
        X=x,
        target=y,
        sample_axis=SampleAxis(labels=table["sample_id"], sample_table=table),
        feature_axis=SpectralAxis(values=np.arange(4.0), units="nm"),
        target_context=TargetContext(
            target_names=["Glucose"], selected_target="Glucose", target_units="wt%", target_type="continuous"
        ),
        source_identity=DatasetSourceIdentity(source_format="eigenvector-dso"),
        extra=extra,
        provenance=Provenance.from_list(
            [{"op_id": "import.matlab_dso", "op_version": "1", "parameters": {}, "timestamp": ""}]
        ),
    )
    manifest = source_collection_manifest(
        [{"file_name": "test.mat", "size_bytes": 10, "sha256": "b" * 64, "prepared_data_sha256": "c" * 64}]
    )
    root.meta["source_collection"] = {**manifest, **registered_reference_collection_identity(manifest, root)}
    registry = ReferenceArtifactRegistry(
        artifacts=(
            ReferenceArtifact(
                {
                    "artifact_id": "test-artifact",
                    "sha256": "a" * 64,
                    "members": [{"path": "test.mat", "sha256": "b" * 64, "expected_size_bytes": 10}],
                }
            ),
        ),
        projections=(
            ReferenceProjection(
                {
                    "projection_id": "test-projection",
                    "artifact_id": "test-artifact",
                    "member_path": "test.mat",
                    "n_samples": 12,
                    "n_features": 4,
                    "feature_axis_sha256": feature_axis_values_digest(np.arange(4.0)),
                    "feature_axis_title": root.feature_axis.title,
                    "feature_axis_units": "nm",
                    # As in CGL, the selected response need not be the
                    # projection's original default response column.
                    "target_name": "Lactate",
                    "scientific_sha256": public_dataset_digest(x, lactate),
                }
            ),
        ),
    )
    monkeypatch.setattr(recovery, "load_reference_artifact_registry", lambda: registry)
    monkeypatch.setattr(
        recovery,
        "package_view_projection",
        lambda _: {
            "package_id": "test-package",
            "view_id": "test-view",
            "instrument": "nir",
            "cohort": "test-cohort",
            "annotation_table": {"values_sha256": annotation, "fields": fields},
        },
    )
    plan = plan_train_test_split(x, y, method="random")
    split = materialize_split_outputs(root, x, y, plan, node_id="split", target_context=root.target_context)
    comparison = build_regression_comparison(
        y[plan.test_indices],
        y[plan.test_indices] + 0.1,
        role="held_out_test",
        target_names=["Glucose"],
        sample_dataset=split["X_test"],
    )
    comparison["metadata"]["population_authority"] = {
        "qualification": "graph_verified",
        "population": ["split", "test"],
        "fitted_populations": [["split", "train"]],
    }
    definition = {
        "schema_version": 1,
        "nodes": [
            {"node_id": "data", "node_type": "data.collection_load"},
            {"node_id": "split", "node_type": "data.train_test_split"},
            {"node_id": "eval", "node_type": "diagnostics.regression_evaluator"},
        ],
        "edges": [
            {"from_node_id": "data", "from_output": "default", "to_node_id": "split", "to_input": "X"},
            {"from_node_id": "predict", "from_output": "default", "to_node_id": "eval", "to_input": "default"},
            {"from_node_id": "split", "from_output": "y_test", "to_node_id": "eval", "to_input": "y_true"},
        ],
    }
    return root, split, comparison, definition, y[plan.test_indices] + 0.1


def resolve(values):
    root, split, comparison, definition, predictions = values
    calibration = (
        next(node for node in definition["nodes"] if node["node_id"] == "eval")["node_type"] == "model.fitted_pls"
    )
    data = {
        "data": {"default": root},
        "split": split,
        "predict": {"default": predictions},
        "eval": {"calibration_comparison" if calibration else "comparison": comparison},
        "__workflow__": {"definition": definition},
    }
    run = SimpleNamespace(id="registered", user_id=1, evidence_completeness=retention.retain_run_outputs(1, data, {}))
    return retained_regression_evidence(run)


def test_registered_root_recovers_exact_retained_branch_without_rewriting_producer(registered):
    comparison = registered[2]
    before = deepcopy(comparison)
    records, population, complete = resolve(registered)
    assert len(records) == 1
    assert population.response == "Glucose" and population.units == "wt%"
    assert records[0].role == "held_out" and population.verification == "partial"
    assert complete and comparison == before
    assert comparison["metadata"]["sample_identity_unavailable"] == LEGACY_IDENTITY_REASON


@pytest.mark.parametrize(
    "damage",
    [
        "root_receipt",
        "catalog",
        "ids",
        "table",
        "source",
        "indices",
        "features",
        "multisource",
        "unknown_refusal",
        "invalid_refusal",
        "unknown_branch",
        "prediction_values",
        "prediction_binding",
        "generic_dso",
        "root_units",
    ],
)
def test_registered_recovery_refuses_drift_but_keeps_retained_response(registered, damage):
    root, split, comparison, definition, predictions = registered
    if damage == "root_receipt":
        root.meta["source_collection"]["collection_definition_sha256"] = "0" * 64
    elif damage == "catalog":
        root.meta["reference.artifact_sha256"] = "0" * 64
    elif damage == "ids":
        axis = split["X_test"].sample_axis.model_dump(mode="python")
        axis["sample_table"]["sample_id"].reverse()
        split["X_test"].sample_axis = SampleAxis.model_validate(axis)
    elif damage == "table":
        axis = split["X_test"].sample_axis.model_dump(mode="python")
        axis["sample_table"]["Glucose"][0] += 1
        split["X_test"].sample_axis = SampleAxis.model_validate(axis)
    elif damage == "source":
        split["X_test"].meta["source_collection"] = {"source_manifest_sha256": "d" * 64}
    elif damage == "indices":
        entries = split["X_test"].provenance.to_list()
        entries[-1]["parameters"]["split"] = "train"
        split["X_test"].provenance = Provenance.from_list(entries)
    elif damage == "features":
        split["X_test"].data[0, 0] += 1
    elif damage == "multisource":
        definition["edges"].append({**definition["edges"][0], "from_node_id": "other"})
    elif damage == "unknown_refusal":
        comparison["metadata"]["sample_identity_unavailable"] = "A different producer refusal"
    elif damage == "invalid_refusal":
        comparison["metadata"]["sample_identity_unavailable"] = INVALID_IDENTITY_REASON
    elif damage == "generic_dso":
        root.meta.pop("reference.projection_id")
    elif damage == "root_units":
        context = root.target_context.model_dump(mode="python")
        context["target_units"] = "mg/L"
        root.target_context = TargetContext.model_validate(context)
    elif damage == "prediction_values":
        predictions[0] += 1
    elif damage == "prediction_binding":
        definition["edges"].pop(1)
    else:
        comparison["metadata"]["population_authority"]["population"][1] = "other"
    records, population, _ = resolve(registered)
    assert not records
    if damage != "unknown_branch":
        assert population.response == "Glucose" and population.units == "wt%"
        assert population.verification == "unknown" and population.limitations
    if damage == "generic_dso":
        assert "canonical source authority" in " ".join(population.limitations)
    if damage == "invalid_refusal":
        assert INVALID_IDENTITY_REASON in population.limitations


def test_valid_registered_reference_does_not_upgrade_unrelated_legacy_prediction(registered):
    root, split, comparison, definition, predictions = registered
    unrelated = SherpaDataset(
        X=predictions[:, None],
        sample_axis=split["X_test"].sample_axis.copy(),
        source_identity=DatasetSourceIdentity(source_format="eigenvector-dso"),
    )
    records, population, _ = resolve((root, split, comparison, definition, unrelated))
    assert not records
    assert population.response == "Glucose" and population.verification == "unknown"
    assert "source custody" in " ".join(population.limitations)


def test_registered_calibration_recovers_without_promoting_oof_or_rewriting_metadata(registered):
    root, split, _, definition, predictions = registered
    observed = split["X_train"].target
    comparison = build_regression_comparison(
        observed, observed + 0.1, role="calibration", target_names=["Glucose"], sample_dataset=split["X_train"]
    )
    definition["nodes"][-1]["node_type"] = "model.fitted_pls"
    definition["edges"] = [
        definition["edges"][0],
        {"from_node_id": "split", "from_output": "X_train", "to_node_id": "eval", "to_input": "default"},
    ]
    before = deepcopy(comparison)
    records, population, complete = resolve((root, split, comparison, definition, predictions))
    assert complete and len(records) == 1 and records[0].role == "calibration"
    assert population.response == "Glucose" and population.units == "wt%"
    assert population.verification == "partial" and comparison == before


def test_registered_recovery_reuses_full_root_validation_per_read(registered, monkeypatch):
    original = recovery.validate_registered_reference_source_identity
    calls = []

    def validate(source, root):
        calls.append(root)
        return original(source, root)

    monkeypatch.setattr(recovery, "validate_registered_reference_source_identity", validate)
    assert len(resolve(registered)[0]) == 1
    assert len(calls) == 1


def test_registered_root_must_reproduce_saved_scientific_manifest(registered):
    from spectra_sherpa.app.services.serialization import serialize_result

    root, *rest = registered
    wire = serialize_result(root)
    wire["manifest"]["scientific_digest"] = "0" * 64
    records, population, _ = resolve((wire, *rest))
    assert not records
    assert "scientific receipt" in " ".join(population.limitations)


def test_recomputing_source_metadata_cannot_substitute_registered_feature_content(registered):
    root, *rest = registered
    root.data[0, 0] += 1
    # Reproduce the same count/table/source collection and even its local
    # scientific receipt. The governed projection digest must still reject it.
    plan = plan_train_test_split(root.data, root.target, method="random")
    rest[0] = materialize_split_outputs(
        root, root.data, root.target, plan, node_id="split", target_context=root.target_context
    )
    records, population, _ = resolve((root, *rest))
    assert not records
    assert "governed projection" in " ".join(population.limitations)


def test_calibration_population_namespace_uses_raw_split_signal_not_fitted_transform(registered):
    from spectra_sherpa.app.contracts.comparison_evidence import ResolvedComparisonEvidence
    from spectra_sherpa.app.schemas.scientific_comparison import EvidenceReference
    from spectra_sherpa.app.services.dag.io_contracts import build_dataset_like
    from spectra_sherpa.app.services.scientific_comparison import compare_evidence
    from spectra_sherpa.app.services.serialization import serialize_result

    root, split, _, definition, _ = registered
    raw = split["X_train"]
    transformed = build_dataset_like(raw.data * 2, raw, units="dimensionless")
    transformed.domain = transformed.domain.model_copy(update={"technique": "derived_features"})
    transformed.data_role = "X_features"
    wire = serialize_result(transformed)
    wire["metadata"] = {**wire.get("metadata", {}), "value_units": "scaled", "value_units_label": "Scaled signal"}
    raw_wire = serialize_result(raw)
    assert all(wire.get(key) != raw_wire.get(key) for key in ("units", "domain", "data_role"))
    assert wire["metadata"]["value_units"] != raw_wire.get("metadata", {}).get("value_units")
    assert wire["metadata"]["value_units_label"] != raw_wire.get("metadata", {}).get("value_units_label")
    resolved = []
    for index, fitted_input in enumerate((raw, wire), 1):
        comparison = build_regression_comparison(
            raw.target, raw.target + index * 0.1, role="calibration", target_names=["Glucose"], sample_dataset=raw
        )
        saved_definition = deepcopy(definition)
        saved_definition["nodes"][-1]["node_type"] = "model.fitted_pls"
        saved_definition["edges"] = [
            saved_definition["edges"][0],
            {"from_node_id": "fit-input", "from_output": "default", "to_node_id": "eval", "to_input": "default"},
        ]
        outputs = {
            "data": {"default": root},
            "split": split,
            "fit-input": {"default": fitted_input},
            "eval": {"calibration_comparison": comparison},
            "__workflow__": {"definition": saved_definition},
        }
        run = SimpleNamespace(id=index, user_id=1, evidence_completeness=retention.retain_run_outputs(1, outputs, {}))
        records, population, complete = retained_regression_evidence(run)
        assert complete and len(records) == 1 and records[0].role == "calibration"
        resolved.append(
            ResolvedComparisonEvidence(
                EvidenceReference(kind="run", provider="runs", id=str(index), revision=str(index) * 64),
                f"Calibration {index}",
                records,
                population,
            )
        )
    left, right = (item.evaluations[0] for item in resolved)
    assert left.feature_receipt == right.feature_receipt
    assert left.sample_ids == right.sample_ids and left.fitted_sample_ids == right.fitted_sample_ids
    assert left.response_identity == right.response_identity and left.units == right.units == "wt%"
    result = compare_evidence(resolved)
    sections = {section.role: section for section in result.pairs[0].sections}
    assert sections["calibration"].state == "comparable"
    assert sections["held_out"].state == sections["training_cv"].state == "unavailable"
    assert not sections["held_out"].metric_values and not sections["training_cv"].metric_values


def baseline_case(registered):
    from spectra_sherpa.app.services.dag.nodes.preprocessing.penalized_baseline_node import (
        BaselinePenalizedLSNode,
        _build_penalized_baseline_result,
        _penalized_baseline_dispatch,
    )

    root, _, _, definition, _ = deepcopy(registered)
    params = BaselinePenalizedLSNode.metadata.canonicalize_parameters({"method": "als"})
    corrected, diagnostics = _penalized_baseline_dispatch(root.data, **params)
    result = _build_penalized_baseline_result(corrected, root, params, diagnostics, node_id="baseline")
    plan = plan_train_test_split(result.data, root.target, method="random")
    split = materialize_split_outputs(
        result, result.data, root.target, plan, node_id="split", target_context=root.target_context
    )
    comparison = build_regression_comparison(
        split["X_test"].target,
        split["X_test"].target + 0.2,
        role="held_out_test",
        target_names=["Glucose"],
        sample_dataset=split["X_test"],
    )
    comparison["metadata"]["population_authority"] = {
        "qualification": "graph_verified",
        "population": ["split", "test"],
        "fitted_populations": [["split", "train"]],
    }
    definition["nodes"].append({"node_id": "baseline", "node_type": "baseline.penalized_ls", "parameters": params})
    definition["edges"][0]["from_node_id"] = "baseline"
    definition["edges"].append(
        {"from_node_id": "data", "from_output": "default", "to_node_id": "baseline", "to_input": "default"}
    )
    outputs = {
        "data": {"default": root},
        "baseline": {"default": result},
        "split": split,
        "predict": {"default": split["X_test"].target + 0.2},
        "eval": {"comparison": comparison},
        "__workflow__": {"definition": definition},
    }
    return outputs


def resolve_baseline(outputs):
    run = SimpleNamespace(id="baseline", user_id=1, evidence_completeness=retention.retain_run_outputs(1, outputs, {}))
    return retained_regression_evidence(run)


def test_registered_baseline_before_split_compares_to_raw_without_rewriting_evidence(registered):
    from spectra_sherpa.app.contracts.comparison_evidence import ResolvedComparisonEvidence
    from spectra_sherpa.app.schemas.scientific_comparison import EvidenceReference
    from spectra_sherpa.app.services.scientific_comparison import compare_evidence

    outputs = baseline_case(registered)
    before = outputs["baseline"]["default"].scientific_digest
    baseline = resolve_baseline(outputs)
    raw = resolve(registered)
    assert baseline[2] and len(baseline[0]) == 1
    assert baseline[1].units == "wt%" and baseline[1].admitted_count == 12
    assert baseline[0][0].sample_ids == raw[0][0].sample_ids
    assert baseline[0][0].feature_receipt == raw[0][0].feature_receipt
    assert outputs["baseline"]["default"].scientific_digest == before
    result = compare_evidence(
        [
            ResolvedComparisonEvidence(
                EvidenceReference(kind="run", provider="runs", id=str(i), revision=str(i) * 64),
                f"Run {i}",
                evidence[0],
                evidence[1],
            )
            for i, evidence in enumerate([raw, baseline], 1)
        ]
    )
    held_out = next(s for s in result.pairs[0].sections if s.role == "held_out")
    assert held_out.state == "comparable" and held_out.metric_values


@pytest.mark.parametrize(
    "damage",
    [
        "raw_content",
        "rows",
        "target",
        "axis",
        "custody",
        "provenance",
        "parameters",
        "multisource",
        "unsupported",
        "missing",
    ],
)
def test_baseline_recovery_keeps_raw_source_and_transformed_split_checks(registered, damage):
    outputs = baseline_case(registered)
    root, corrected = outputs["data"]["default"], outputs["baseline"]["default"]
    definition = outputs["__workflow__"]["definition"]
    if damage == "raw_content":
        root.data[0, 0] += 1
    elif damage == "rows":
        axis = corrected.sample_axis.model_dump(mode="python")
        axis["sample_table"]["sample_id"].reverse()
        corrected.sample_axis = SampleAxis.model_validate(axis)
    elif damage == "target":
        corrected.target[0] += 1
    elif damage == "axis":
        corrected.feature_axis = corrected.feature_axis.model_copy(update={"units": "cm^-1"})
    elif damage == "custody":
        corrected.meta["source_collection"] = {}
    elif damage == "provenance":
        corrected.provenance = root.provenance
    elif damage == "parameters":
        definition["nodes"][-1]["parameters"]["lam"] *= 2
    elif damage == "multisource":
        definition["edges"].append({**definition["edges"][-1], "from_node_id": "other"})
    elif damage == "unsupported":
        definition["nodes"][-1]["node_type"] = "preprocess.pca"
    else:
        del outputs["data"]
    records, population, _ = resolve_baseline(outputs)
    assert not records
    assert population.limitations


@pytest.mark.parametrize("baseline", [False, True])
@pytest.mark.parametrize("damage", [None, "mask", "content", "branch_ids"])
def test_registered_recovery_uses_declared_inclusion_before_split(registered, baseline, damage):
    from spectra_sherpa.app.services.dag.nodes.data.split_planner import prepare_split_source

    root = registered[0]
    axis = root.sample_axis.model_dump(mode="python")
    axis["include_mask"] = [True] * root.n_samples
    axis["include_mask"][2] = False
    root.sample_axis = SampleAxis.model_validate(axis)
    outputs = (
        baseline_case(registered)
        if baseline
        else {
            "data": {"default": root},
            "__workflow__": {"definition": registered[3]},
        }
    )
    source = outputs["baseline" if baseline else "data"]["default"]
    admitted, x, y, context, source_indices = prepare_split_source(source, None)
    plan = plan_train_test_split(x, y, method="random")
    split = materialize_split_outputs(
        admitted, x, y, plan, node_id="split", target_context=context, source_indices=source_indices
    )
    predictions = split["X_test"].target + 0.2
    comparison = build_regression_comparison(
        split["X_test"].target,
        predictions,
        role="held_out_test",
        target_names=["Glucose"],
        sample_dataset=split["X_test"],
    )
    comparison["metadata"]["population_authority"] = {
        "qualification": "graph_verified",
        "population": ["split", "test"],
        "fitted_populations": [["split", "train"]],
    }
    outputs.update({"split": split, "predict": {"default": predictions}, "eval": {"comparison": comparison}})
    if damage == "mask":
        # Keep the count identical but swap which observation is excluded.
        for key in ("data", "baseline") if baseline else ("data",):
            dataset = outputs[key]["default"]
            axis = dataset.sample_axis.model_dump(mode="python")
            axis["include_mask"][2], axis["include_mask"][3] = True, False
            dataset.sample_axis = SampleAxis.model_validate(axis)
    elif damage == "content":
        outputs["data"]["default"].data[0, 0] += 1
    elif damage == "branch_ids":
        axis = split["X_test"].sample_axis.model_dump(mode="python")
        axis["sample_table"]["sample_id"].reverse()
        split["X_test"].sample_axis = SampleAxis.model_validate(axis)
    records, population, complete = resolve_baseline(outputs)
    if damage:
        assert not records and population.limitations
        return
    assert complete and len(records) == 1
    assert population.admitted_count == 11 and population.units == "wt%"
    assert population.source_count == 12 and population.excluded_count == 1
    assert [sid.rsplit(":", 1)[-1] for sid in records[0].sample_ids] == split["X_test"].sample_axis.sample_table[
        "sample_id"
    ]
    assert all(not sid.endswith(":obs-2") for sid in (*records[0].sample_ids, *records[0].fitted_sample_ids))


@pytest.mark.parametrize("baseline", [False, True])
@pytest.mark.parametrize("damage", [None, "missing_full", "active_rows", "decision", "full_content"])
def test_registered_workflow_exclusions_recover_from_exact_full_source(registered, baseline, damage):
    import asyncio

    from spectra_sherpa.app.lib.workflow_population import source_population_outputs
    from spectra_sherpa.app.services.dag.population_display import retain_population_display

    root, _, _, definition, _ = registered
    initial = source_population_outputs(root, node_id="data")
    decision = {
        "source_digest": initial["exclusions"]["source_digest"],
        "excluded_refs": [initial["exclusions"]["rows"][2]["observation_ref"]],
    }
    definition["nodes"][0]["parameters"] = {"workflow_exclusions": decision}
    source = source_population_outputs(root, node_id="data", exclusions=decision)
    executor = SimpleNamespace(nodes={"data": object()}, results={"data": source})
    asyncio.run(retain_population_display(executor, "data"))
    active = source["default"]
    outputs = (
        baseline_case((active, registered[1], registered[2], definition, registered[4]))
        if baseline
        else {
            "data": source,
            "__workflow__": {"definition": definition},
        }
    )
    outputs["data"] = source
    split_source = outputs["baseline"]["default"] if baseline else active
    plan = plan_train_test_split(split_source.data, split_source.target, method="random")
    split = materialize_split_outputs(
        split_source,
        split_source.data,
        split_source.target,
        plan,
        node_id="split",
        target_context=split_source.target_context,
    )
    predictions = split["X_test"].target + 0.2
    comparison = build_regression_comparison(
        split["X_test"].target,
        predictions,
        role="held_out_test",
        target_names=["Glucose"],
        sample_dataset=split["X_test"],
    )
    comparison["metadata"]["population_authority"] = {
        "qualification": "graph_verified",
        "population": ["split", "test"],
        "fitted_populations": [["split", "train"]],
    }
    outputs.update({"split": split, "predict": {"default": predictions}, "eval": {"comparison": comparison}})
    if damage == "missing_full":
        source.pop("__workflow_population")
    elif damage == "active_rows":
        active.data[0, 0] += 1
    elif damage == "decision":
        outputs["__workflow__"]["definition"]["nodes"][0]["parameters"]["workflow_exclusions"] = None
    elif damage == "full_content":
        source["__workflow_population"]["outputs"]["default"].data[0, 0] += 1
    records, population, complete = resolve_baseline(outputs)
    if damage:
        assert not records and population.limitations
        return
    assert complete and len(records) == 1
    assert population.admitted_count == 11 and population.units == "wt%"
    assert population.source_count == 12 and population.excluded_count == 1
    assert [sid.rsplit(":", 1)[-1] for sid in records[0].sample_ids] == split["X_test"].sample_axis.sample_table[
        "sample_id"
    ]
    assert all(not sid.endswith(":obs-2") for sid in (*records[0].sample_ids, *records[0].fitted_sample_ids))


def transformed_case(registered, derivative):
    import asyncio

    from spectra_sherpa.app.services.dag.nodes.preprocessing.derivative_node import DerivativeNode
    from spectra_sherpa.app.services.dag.nodes.preprocessing.normalize_node import NormalizeNode

    root, _, _, definition, _ = deepcopy(registered)
    outputs = {"data": {"default": root}, "__workflow__": {"definition": definition}}
    current, parent = root, "data"
    chain = [("snv", NormalizeNode, {"method": "snv"})]
    if derivative is None:
        chain = []
    elif derivative:
        chain.append(("d", DerivativeNode, dict(method="savitzky_golay", size=3, order=2, deriv=str(derivative))))
    for key, cls, params in chain:
        node = cls(key, params)
        current = asyncio.run(node.execute(input_data=current)).outputs["default"]
        definition["nodes"].append(dict(node_id=key, node_type=cls.metadata.node_type, parameters=params))
        definition["edges"].append(dict(from_node_id=parent, from_output="default", to_node_id=key, to_input="default"))
        parent = key
        outputs[key] = {"default": current}
    definition["edges"][0]["from_node_id"] = parent
    plan = plan_train_test_split(current.data, root.target, method="random")
    outputs["split"] = materialize_split_outputs(
        current, current.data, root.target, plan, node_id="split", target_context=root.target_context
    )
    outputs["predict"] = {"default": registered[4]}
    outputs["eval"] = {"comparison": registered[2]}
    return outputs


@pytest.mark.parametrize("derivative", [0, 1, 2])
def test_registered_samplewise_chain(registered, derivative):
    outputs = transformed_case(registered, derivative)
    rows, _, *_ = resolve_baseline(outputs)
    assert rows and rows[0].sample_ids == resolve(registered)[0][0].sample_ids
    outputs["__workflow__"]["definition"]["nodes"][3]["parameters"]["method"] = "scale"
    assert not resolve_baseline(outputs)[0]


@pytest.mark.parametrize("registered", ["varied"], indirect=True)
def test_seven_reopened_runs(registered):
    import asyncio

    from spectra_sherpa.app.services.dag.nodes.modeling.fitted_pls_node import FittedPLSV2Node
    from spectra_sherpa.app.services.dag.nodes.selection.nested_cv_node import NestedCVNode
    from spectra_sherpa.app.services.scientific_comparison import compare_evidence, resolve_run_evidence

    items = []
    for i, order in enumerate([0, 1, 2, None, None, 0, 2]):
        outputs = transformed_case(registered, order)
        graph = outputs["__workflow__"]["definition"]
        train = outputs["split"]["X_train"]
        params = dict(n_components=1, component_cv_folds=3, component_curve_max=2)
        fit = asyncio.run(FittedPLSV2Node("pls", params).execute(input_data=train))
        graph["nodes"].append(dict(node_id="pls", node_type="model.fitted_pls", parameters=params))
        graph["edges"].append(dict(from_node_id="split", from_output="X_train", to_node_id="pls", to_input="default"))
        outputs["pls"] = {k: fit.outputs[k] for k in ("component_curve", "calibration_comparison")}
        from spectra_sherpa.app.services.dag.nodes.modeling.predict_regression_node import PredictRegressionNode

        test = outputs["split"]["X_test"]
        graph["nodes"].append(dict(node_id="predict", node_type="model.predict_regression", parameters={}))
        for source, port, to in [("pls", "fitted_state", "fitted_state"), ("split", "X_test", "default")]:
            graph["edges"].append(dict(from_node_id=source, from_output=port, to_node_id="predict", to_input=to))
        outputs["predict"] = asyncio.run(
            PredictRegressionNode("predict", {}).execute(default=test, fitted_state=fit.outputs["fitted_state"])
        ).outputs
        held = build_regression_comparison(
            test.target,
            outputs["predict"]["default"],
            role="held_out_test",
            target_names=["Glucose"],
            sample_dataset=test,
        )
        held["metadata"]["population_authority"] = outputs["eval"]["comparison"]["metadata"]["population_authority"]
        outputs["eval"] = {"comparison": held}
        if i >= 4:
            params = dict(selection_method="none", n_components=1, cv_folds=3, n_repeats=2)
            nested = NestedCVNode("nested", params)
            graph["nodes"].append(dict(node_id="nested", node_type="selection.nested_cv", parameters=params))
            for key in ("X", "y"):
                graph["edges"].append(
                    dict(from_node_id="split", from_output=key + "_train", to_node_id="nested", to_input=key)
                )
            outputs["nested"] = asyncio.run(nested.execute(X=train, y=train.target)).outputs
        run = SimpleNamespace(
            id=i + 1,
            user_id=1,
            diagnostics={},
            source_metadata={},
            evidence_completeness=retention.retain_run_outputs(1, outputs, {}),
        )
        item = resolve_run_evidence(run)
        from dataclasses import replace

        from spectra_sherpa.app.services.retained_training_cv import training_cv

        assert training_cv(run, item.evaluations)
        anchor = next(entry for entry in item.evaluations if entry.role == "calibration")
        for producer in (("evaluator", "calibration_comparison"), ("pls", "comparison"), None):
            assert training_cv(run, [replace(anchor, producer=producer)]) is None
        assert len(item.evaluations) == 3, item
        from spectra_sherpa.app.schemas.run_evidence import RunEvidence
        from spectra_sherpa.app.services.inspection_science import _selected_rmsecv
        from spectra_sherpa.app.services.run_validation_summary import _nested_statistics

        evidence = RunEvidence.model_validate(run.evidence_completeness)
        metric = _selected_rmsecv(
            run,
            evidence,
            dict(
                node_id="pls", target="Glucose", metrics={"n_samples": train.n_samples}, unit_context={"value": "wt%"}
            ),
        )
        assert metric["component_rmsecv"] == pytest.approx(
            outputs["pls"]["component_curve"]["cross_validation"]["rows"][0]["rmsecv"][0]
        )
        if i >= 4:
            from spectra_sherpa.app.services.retained_regression_comparison import _BoundedOutputReader

            reader = _BoundedOutputReader(run, evidence)
            for rep in outputs["nested"]["repeated_evidence"]["repeats"]:
                stats = rep["outputs"]["cv_metrics"]["statistics"]
                (entry,) = _nested_statistics(run, reader, graph, "nested", "repeated_evidence", stats)
                assert (entry["target"], entry["units"]) == ("Glucose", "wt%"), entry
        items.append(item)
    from itertools import combinations

    assert len({e.predictions for it in items for e in it.evaluations if e.role == "held_out"}) > 1
    for left, right in combinations(items, 2):
        pair = compare_evidence([left, right]).pairs[0]
        for section in pair.sections:
            if section.role in ("calibration", "held_out"):
                assert section.state == "comparable", section
                for side, entry in zip(("left", "right"), (left, right)):
                    ev = next(e for e in entry.evaluations if e.role == section.role)
                    assert section.metric_values["rmse"][side] == pytest.approx(
                        np.sqrt(np.mean((np.asarray(ev.observations) - ev.predictions) ** 2))
                    )
            elif section.role == "training_cv":
                mixed = int(left.reference.id) <= 4 < int(right.reference.id)
                assert section.state == ("reevaluation_needed" if mixed else "comparable"), section
                assert section.metric_values["rmse"]
    nested_params = next(n["parameters"] for n in graph["nodes"] if n["node_id"] == "nested")
    nested_params["n_repeats"] = 3
    run.evidence_completeness = retention.retain_run_outputs(1, outputs, {})
    assert [e.role for e in resolve_run_evidence(run).evaluations] == ["held_out", "calibration"]
    nested_params["n_repeats"] = 2
    outputs["__workflow__"]["definition"]["nodes"][3]["parameters"]["method"] = "scale"
    run.evidence_completeness = retention.retain_run_outputs(1, outputs, {})
    failed = compare_evidence([items[0], resolve_run_evidence(run)])
    for key in ("calibration", "held_out"):
        section = failed.items[1].sections[key]
        assert section.state == "descriptive_only" and section.metrics["rmse"] > 0
        assert section.population.units == "wt%" and "out-of-fold" not in section.reason
