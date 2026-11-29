"""Actual canonical PLS journey over labeled artificial single-step measurements."""

from __future__ import annotations

import hashlib
import json
import runpy
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
import yaml

from spectra_sherpa.app.lib.collection_assembly import CollectionMember, assemble_collection
from spectra_sherpa.app.lib.collection_definition import scientific_collection_identity
from spectra_sherpa.app.lib.export_artifact import build_export_artifact
from spectra_sherpa.app.lib.io import load_canonical_file_as_sherpa
from spectra_sherpa.app.lib.target_authority import issue_target_authority
from spectra_sherpa.app.services.dag.nodes.data.sample_preparation import attach_selected_target_dataset
from spectra_sherpa.app.services.dag.nodes.modeling.component_validation import cv_unavailable_reason
from spectra_sherpa.app.services.dag.nodes.modeling.fitted_pls_node import verify_fitted_pls_state_envelope
from spectra_sherpa.app.services.dag.supervision_binding import admit_attached_sample_table_supervision
from spectra_sherpa.app.services.measurement_import import prepare_measurement_import, read_measurement_table
from spectra_sherpa.sdk import deployment, runtime, validate, workflow

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples" / "single_step_measurements"


def prepared_source(tmp_path, label="multi-wafer", specimen_column="wafer_id", held_out_reference_offset=0):
    references = read_measurement_table(FIXTURE / f"{label}-references.csv")
    for row in references:
        if row["measurement_id"].startswith(("measurement-011-", "measurement-012-")):
            row["thickness_nm"] = str(float(row["thickness_nm"]) + held_out_reference_offset)
    prepared = prepare_measurement_import(
        load_canonical_file_as_sherpa(FIXTURE / f"{label}-spectra.json"),
        read_measurement_table(FIXTURE / f"{label}-measurements.csv"),
        references,
        measurement_column="measurement_id",
        specimen_column=specimen_column,
        step_column="measurement_step",
        selected_step="002",
        target_column="thickness_nm",
        target_units="nm",
        annotation_columns=["lot_id", "wafer_id", "site_id", "metrology_tool"],
    )
    path = tmp_path / f"{label}-prepared.json"
    path.write_text(
        build_export_artifact(prepared, filename=path.name, format="json")["content"], encoding="utf-8", newline="\n"
    )
    loaded = load_canonical_file_as_sherpa(path)
    admitted = assemble_collection(
        [CollectionMember(loaded, path.name, path.stat().st_size, hashlib.sha256(path.read_bytes()).hexdigest())],
        title=loaded.title,
    )
    manifest = admitted.meta["source_collection"]
    manifest.update(scientific_collection_identity(manifest, None))
    return attach_selected_target_dataset(
        admitted,
        target_type="continuous",
        target_column="thickness_nm",
        group_column="specimen_id",
        node_id="source",
        target_authority=issue_target_authority(admitted, column="thickness_nm", target_type="continuous"),
    )


def baseline_workflow(held_out_groups):
    # Reuse the production PLS template. Only the explicit SDK input and the
    # scientist's grouped split replace application-owned source configuration.
    definition = yaml.safe_load((ROOT / "src/spectra_sherpa/data/templates/pls_calibration.yaml").read_text())
    template = definition["template_data"]
    nodes = [{k: deepcopy(node[k]) for k in ("node_id", "node_type", "parameters")} for node in template["nodes"]]
    for node in nodes:
        if node["node_id"] == "data_1":
            node.update(
                node_type="deploy.input",
                parameters={
                    "stream_name": "measurements",
                    "schema_version": deployment.DEPLOYMENT_INPUT_SCHEMA,
                },
            )
        if node["node_id"] == "partition_1":
            node["parameters"] = {
                "split_method": "group_holdout",
                "held_out_groups": held_out_groups,
                "test_size": 0.25,
            }
    return workflow.workflow_spec(nodes=nodes, edges=template["edges"])


def test_example_bytes_are_seeded_and_bound_to_explicit_limitations(tmp_path):
    generated = tmp_path / "regenerated"
    runpy.run_path(str(ROOT / "scripts/generate_measurement_step_example.py"))["generate"](generated)
    manifest = json.loads((FIXTURE / "manifest.json").read_text())
    assert manifest["data_license"] == "CC0-1.0"
    assert "not measured" in manifest["purpose"]
    assert len(manifest["limitations"]) == 4
    for name, digest in manifest["files_sha256"].items():
        assert hashlib.sha256((FIXTURE / name).read_bytes()).hexdigest() == digest
        assert (generated / name).read_bytes() == (FIXTURE / name).read_bytes()


def test_actual_pls_template_keeps_wafers_out_of_holdout_and_development_folds(tmp_path):
    source = prepared_source(tmp_path)
    executed = runtime.execute_workflow(
        baseline_workflow(["wafer-011", "wafer-012"]),
        deployment_inputs={"measurements": source},
    )
    training = executed.output("partition_1", "X_train")
    held_out = executed.output("partition_1", "X_test")
    train_ids = training.sample_axis.sample_table["specimen_id"]
    test_ids = held_out.sample_axis.sample_table["specimen_id"]
    assert set(train_ids).isdisjoint(test_ids)
    assert set(test_ids) == {"wafer-011", "wafer-012"}
    assert training.n_samples == 40 and held_out.n_samples == 8
    assert admit_attached_sample_table_supervision(training) is not None
    curve = executed.output("model_1", "component_curve")
    folds = validate.make_split_plan(40, n_splits=5, groups=train_ids)
    assert curve["cross_validation"]["status"] == "available"
    assert curve["cross_validation"]["split_digest"] == folds.digest
    for fold in folds.folds:
        assert {train_ids[i] for i in fold.train}.isdisjoint(train_ids[i] for i in fold.test)
    assert curve["response_names"] == ["thickness_nm"]
    assert curve["response_units"] == ["nm"]
    state = json.loads(json.dumps(executed.output("model_1", "fitted_state")))
    assert verify_fitted_pls_state_envelope(state)
    # Both branches expose their own canonical comparisons/metrics. These are
    # software-fixture results, not a numerical acceptance threshold for a fab.
    calibration = executed.output("model_1", "calibration_comparison")
    comparison = executed.output("eval_1", "comparison")
    for output, population, count in ((calibration, "calibration", 40), (comparison, "held_out_test", 8)):
        assert output["metadata"]["role"] == population
        assert output["metadata"]["n_samples"] == count
        observed = np.array([row["reference"] for row in output["data"]])
        predicted = np.array([row["predicted"] for row in output["data"]])
        residuals = np.array([row["residual"] for row in output["data"]])
        np.testing.assert_allclose(residuals, observed - predicted)
        metrics = output["statistics"]["targets"][0]["metrics"]
        assert metrics["n_samples"] == count
        assert metrics["rmse"] == pytest.approx(np.sqrt(np.mean((predicted - observed) ** 2)))
        assert metrics["bias"] == pytest.approx(np.mean(predicted - observed))
        assert metrics["slope"] == pytest.approx(np.polyfit(observed, predicted, 1)[0])
    assert comparison["metadata"]["response_identity"] == {"names": ["thickness_nm"], "units": ["nm"]}
    metrics = executed.output("eval_1")
    assert metrics["population_authority"]["role"] == "held_out_test"
    assert executed.artifacts


def test_held_out_reference_changes_do_not_change_training_fit_or_lv_selection(tmp_path):
    first = tmp_path / "first"
    changed = tmp_path / "changed"
    first.mkdir()
    changed.mkdir()
    design = baseline_workflow(["wafer-011", "wafer-012"])
    original = runtime.execute_workflow(design, deployment_inputs={"measurements": prepared_source(first)})
    altered = runtime.execute_workflow(
        design,
        deployment_inputs={"measurements": prepared_source(changed, held_out_reference_offset=1000)},
    )
    for node in ("model_1", "predict_1"):
        np.testing.assert_allclose(original.output(node), altered.output(node), rtol=1e-12, atol=1e-12)
    assert original.output("model_1", "component_curve") == altered.output("model_1", "component_curve")
    assert original.output("eval_1")["rmse"] < altered.output("eval_1")["rmse"]


def test_one_wafer_is_importable_but_cannot_acquire_an_unseen_wafer_claim(tmp_path):
    source = prepared_source(tmp_path, "one-wafer")
    assert source.n_samples == 4
    with pytest.raises(ValueError, match="Only one independent specimen_id"):
        runtime.execute_workflow(baseline_workflow(["wafer-001"]), deployment_inputs={"measurements": source})
    exploratory = workflow.workflow_spec(
        nodes=[
            {
                "node_id": "source",
                "node_type": "deploy.input",
                "parameters": {
                    "stream_name": "measurements",
                    "schema_version": deployment.DEPLOYMENT_INPUT_SCHEMA,
                },
            },
            {
                "node_id": "fit",
                "node_type": "model.fitted_pls",
                "parameters": {
                    "n_components": 1,
                    "component_fit_mode": "manual",
                },
            },
        ],
        edges=[{"from_node_id": "source", "to_node_id": "fit"}],
    )
    fitted = runtime.execute_workflow(exploratory, deployment_inputs={"measurements": source})
    assert fitted.output("fit", "calibration_comparison")["metadata"]["role"] == "calibration"
    assert fitted.output("fit", "component_curve")["cross_validation"]["status"] == "unavailable"


def test_import_provenance_never_launders_unknown_upstream_preprocessing(tmp_path):
    source = prepared_source(tmp_path)
    assert cv_unavailable_reason(source) is None
    source.provenance.append(op_id="unreviewed.population_fit", parameters={})
    assert "unreviewed.population_fit" in cv_unavailable_reason(source)
