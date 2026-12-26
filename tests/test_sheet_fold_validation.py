"""A sheet opened from a campaign candidate is scored with the campaign's exact folds."""

from __future__ import annotations

import numpy as np
import pytest

import spectra_sherpa.app.services.dag.nodes.data  # noqa: F401
import spectra_sherpa.app.services.dag.nodes.modeling  # noqa: F401
import spectra_sherpa.app.services.dag.nodes.preprocessing  # noqa: F401
import spectra_sherpa.app.services.dag.nodes.regression_evaluator_node  # noqa: F401
from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset, SpectralAxis
from spectra_sherpa.app.services.dag.executor import DAGExecutor
from spectra_sherpa.app.services.dag.executor_types import WorkflowEdge, WorkflowNode
from spectra_sherpa.app.services.dag.sheet_fold_validation import (
    SHEET_FOLD_VALIDATION_VERSION,
    SheetFoldValidationError,
    SheetFoldValidationPlan,
    fold_validation_chain,
    prepare_sheet_fold_validation,
    reconstruct_split_plan,
    run_sheet_fold_validation_async,
)
from spectra_sherpa.app.services.model_store import ModelStore
from spectra_sherpa.core.execution_runtime import ExecutionRuntime

CHAIN = [
    WorkflowNode("scale", "preprocess.scale", {"method": "autoscale", "center": True}),
    WorkflowNode("model", "model.fitted_pls", {"n_components": 2, "scale": True}),
    WorkflowNode("score", "diagnostics.regression_evaluator", {}),
]


def _dataset(n: int = 30) -> SherpaDataset:
    rng = np.random.default_rng(7)
    x = rng.normal(size=(n, 12))
    y = x[:, 0] * 2.0 - x[:, 3] + rng.normal(scale=0.05, size=n)
    return SherpaDataset(
        X=x, target=y, feature_axis=SpectralAxis(values=np.linspace(1000, 2000, 12), title="Wavenumber", units="cm-1")
    )


def _plan(dataset: SherpaDataset, **changes) -> SheetFoldValidationPlan:
    split = reconstruct_split_plan(
        task_type="regression", n_samples=dataset.shape[0], outer_splits=5, target=dataset.target, groups=None
    )
    value = {
        "schema_version": SHEET_FOLD_VALIDATION_VERSION,
        "task_type": "regression",
        "outer_splits": 5,
        "split_digest": split.digest,
        "dataset_content_digest": None,
        "origin": "campaign-1 · candidate-012",
        **changes,
    }
    return SheetFoldValidationPlan.from_dict(value)


def _executor(dataset: SherpaDataset, plan: SheetFoldValidationPlan | None, artifact_root) -> DAGExecutor:
    executor = DAGExecutor(process_pool=None, runtime=ExecutionRuntime(model_artifact_writer=ModelStore(artifact_root)))
    executor._process_pool = None
    executor.add_node(WorkflowNode("source", "data.file_load", {"experiment_id": 1, "file_id": 2}))
    for node in CHAIN:
        executor.add_node(node)
    executor.add_edge(WorkflowEdge("source", "scale"))
    executor.add_edge(WorkflowEdge("scale", "model"))
    executor.add_edge(WorkflowEdge("model", "score"))
    executor.inject_result("source", dataset)
    executor.fold_validation_plan = plan
    return executor


def _edges() -> list[WorkflowEdge]:
    return [WorkflowEdge("scale", "model"), WorkflowEdge("model", "score")]


async def test_the_evaluator_reports_campaign_fold_metrics_not_training_metrics(tmp_path):
    dataset = _dataset()
    plan = _plan(dataset)
    graph, capability, split = prepare_sheet_fold_validation(plan, CHAIN, _edges(), dataset)
    reference = await run_sheet_fold_validation_async(graph, capability, split)

    results = await _executor(dataset, plan, tmp_path).execute()
    metrics = results["score"]["default"]

    assert metrics["rmse"] == pytest.approx(reference["metrics"]["rmse"])
    assert metrics["n_samples"] == 30
    scope = metrics["fold_validation"]
    assert scope["scope"] == "cross_validation" and scope["n_folds"] == 5 and scope["method"] == "kfold"
    assert scope["split_digest"] == plan.split_digest
    assert len(scope["fold_metrics"]) == 5
    assert metrics["population_authority"]["role"] == "cross_validation"


async def test_the_worker_pool_entry_point_matches_in_process_scoring():
    import asyncio

    from spectra_sherpa.app.services.dag.sheet_fold_validation import run_sheet_fold_validation

    dataset = _dataset()
    graph, capability, split = prepare_sheet_fold_validation(_plan(dataset), CHAIN, _edges(), dataset)
    in_process = await run_sheet_fold_validation_async(graph, capability, split)
    pooled = await asyncio.to_thread(run_sheet_fold_validation, graph, capability, split)
    assert pooled["validation_execution_digest"] == in_process["validation_execution_digest"]


async def test_changed_data_is_a_new_evaluation_not_claimed_reproduction(tmp_path):
    dataset = _dataset()
    plan = _plan(dataset)
    results = await _executor(_dataset(29), plan, tmp_path).execute()
    scope = results["score"]["default"]["fold_validation"]
    assert scope["data_identity"] == "unknown"
    assert scope["same_fold_indices"] is False
    assert "New cross-validation" in scope["comparison_notice"]


async def test_reordered_rows_do_not_claim_original_fold_membership(tmp_path):
    dataset = _dataset()
    _, original_wire, _ = prepare_sheet_fold_validation(_plan(dataset), CHAIN, _edges(), dataset)
    plan = _plan(dataset, dataset_content_digest=original_wire["content_digest"])
    same = (await _executor(dataset, plan, tmp_path).execute())["score"]["default"]["fold_validation"]
    assert same["data_identity"] == "verified_same"
    reordered = SherpaDataset(X=dataset.X[::-1], target=dataset.target[::-1], feature_axis=dataset.feature_axis)
    scope = (await _executor(reordered, plan, tmp_path).execute())["score"]["default"]["fold_validation"]
    assert scope["same_fold_indices"] is True
    assert scope["data_identity"] == "unknown"
    assert "original sample identity or fold membership is not verified" in scope["comparison_notice"]


async def test_without_a_plan_the_sheet_runs_as_before(tmp_path):
    executor = _executor(_dataset(), None, tmp_path)
    with pytest.raises(ValueError, match="explicit y_true edge"):
        await executor.execute()


@pytest.mark.parametrize("source_type", ["data.file_load", "data.collection_load"])
def test_the_chain_is_found_from_the_evaluator_back_to_the_data_boundary(source_type):
    nodes = {"source": source_type, "scale": "preprocess.scale", "model": "model.fitted_pls"}
    nodes["score"] = "diagnostics.regression_evaluator"
    edges = [WorkflowEdge("source", "scale"), *_edges()]
    assert fold_validation_chain(nodes, edges, "score") == ("source", ["scale", "model", "score"])
    assert fold_validation_chain(nodes, edges, "model") is None
    with_truth = [*edges, WorkflowEdge("source", "score", to_input="y_true")]
    assert fold_validation_chain(nodes, with_truth, "score") is None
    branched = [*edges, WorkflowEdge("source", "model", to_input="y")]
    with pytest.raises(SheetFoldValidationError, match="unbranched chain"):
        fold_validation_chain(nodes, branched, "score")


@pytest.mark.parametrize(
    "change",
    [{"extra": 1}, {"outer_splits": 1}, {"split_digest": "x"}, {"task_type": "clustering"}, {"origin": ""}],
)
def test_the_plan_is_a_closed_contract(change):
    dataset = _dataset()
    value = {**_plan(dataset).as_dict(), **change}
    with pytest.raises(SheetFoldValidationError):
        SheetFoldValidationPlan.from_dict(value)


def test_masked_samples_or_features_are_refused_rather_than_silently_scored():
    base = _dataset()
    plan = _plan(base)
    dataset = SherpaDataset(
        X=base.X,
        target=base.target,
        feature_axis=SpectralAxis(
            values=np.linspace(1000, 2000, 12),
            title="Wavenumber",
            units="cm-1",
            include_mask=np.array([True] * 11 + [False]),
        ),
    )
    with pytest.raises(SheetFoldValidationError, match="every sample and feature included"):
        prepare_sheet_fold_validation(plan, CHAIN, _edges(), dataset)


async def test_the_fold_run_survives_a_real_isolated_worker_process(tmp_path):
    from spectra_sherpa.app.services.dag.executor_pool import IsolatedWorkerPool

    dataset = _dataset()
    plan = _plan(dataset)
    graph, capability, split = prepare_sheet_fold_validation(plan, CHAIN, _edges(), dataset)
    in_process = await run_sheet_fold_validation_async(graph, capability, split)
    executor = _executor(dataset, plan, tmp_path)
    pool = IsolatedWorkerPool(max_workers=1)
    executor._process_pool = pool
    try:
        results = await executor.execute()
    finally:
        pool.shutdown()
    scope = results["score"]["default"]["fold_validation"]
    assert scope["validation_execution_digest"] == in_process["validation_execution_digest"]


def test_target_attachment_cannot_hide_global_fitted_preprocessing():
    nodes = {
        "source": "data.file_load",
        "scale": "preprocess.scale",
        "attach": "data.attach_target",
        "model": "model.fitted_pls",
        "score": "diagnostics.regression_evaluator",
    }
    edges = [
        WorkflowEdge("source", "scale"),
        WorkflowEdge("scale", "attach"),
        WorkflowEdge("attach", "model"),
        WorkflowEdge("model", "score"),
    ]
    with pytest.raises(SheetFoldValidationError, match="inside each validation fold"):
        fold_validation_chain(nodes, edges, "score")


@pytest.mark.parametrize(
    "operation,parameters,allowed",
    [
        ("data.file_load", {"stage": "raw"}, True),
        ("data.train_test_split", {"split": "train"}, True),
        ("preprocess.scale", {}, False),
        ("data.train_test_split", {"split": "test"}, False),
        ("data.file_load", {"stage": "preprocessed"}, False),
    ],
)
async def test_automatic_selection_checks_source_provenance_before_fold_reduction(operation, parameters, allowed):
    dataset = _dataset()
    dataset.provenance.append(op_id=operation, parameters=parameters)
    chain = [
        WorkflowNode("model", "model.fitted_pls", {"component_fit_mode": "one_standard_error", "n_components": 2}),
        WorkflowNode("score", "diagnostics.regression_evaluator", {}),
    ]
    edges = [WorkflowEdge("model", "score")]
    if allowed:
        graph, capability, split = prepare_sheet_fold_validation(_plan(dataset), chain, edges, dataset)
        result = await run_sheet_fold_validation_async(graph, capability, split)
        assert np.isfinite(result["metrics"]["rmse"])
    else:
        with pytest.raises(SheetFoldValidationError, match="Input"):
            prepare_sheet_fold_validation(_plan(dataset), chain, edges, dataset)
        # Historical manual fitting keeps its admission behaviour.
        manual = [WorkflowNode("model", "model.fitted_pls", {"n_components": 2}), chain[1]]
        prepare_sheet_fold_validation(_plan(dataset), manual, edges, dataset)


def _file_classification_sheet():
    from spectra_sherpa.app.lib.io import select_dataset_target
    from spectra_sherpa.app.services.dag.managed_port_topology import managed_chain_edges
    from spectra_sherpa.app.services.dag.spectral_capability import SpectralDatasetCapability

    labels = ["α", "nan"] * 6
    data = SherpaDataset(
        X=np.tile([[0.0, 1.0], [1.0, 0.0]], (6, 1)),
        feature_axis=SpectralAxis(values=[600.0, 700.0], units="cm-1"),
        extra={"properties": {"species": labels}},
    )
    data = select_dataset_target(data, selected_target="species", target_type="categorical")
    assert data.target.dtype.kind == "O"
    worker = SherpaDataset(X=data.X, target=np.asarray(labels, dtype=str), feature_axis=data.feature_axis)
    split = reconstruct_split_plan(
        task_type="classification", n_samples=12, outer_splits=3, target=worker.target, groups=None
    )
    capability = SpectralDatasetCapability.from_dataset(worker, custody_id="campaign", split_plan_digest=split.digest)
    plan = SheetFoldValidationPlan("classification", 3, split.digest, capability.content_digest, "candidate")
    nodes = [
        WorkflowNode("fit", "classification.knn", {"n_neighbors": 1}),
        WorkflowNode("score", "diagnostics.classification_evaluator", {}),
    ]
    return plan, nodes, managed_chain_edges(nodes), data


async def test_file_classification_sheet_replays_worker_labels_and_folds():
    plan, nodes, edges, data = _file_classification_sheet()
    graph, wire, split = prepare_sheet_fold_validation(plan, nodes, edges, data)
    assert split.digest == plan.split_digest
    assert wire["content_digest"] == plan.dataset_content_digest
    assert data.target.dtype.kind == "O"
    result = await run_sheet_fold_validation_async(graph, wire, split)
    assert result["metrics"]["accuracy"] == pytest.approx(1.0)


@pytest.mark.parametrize("invalid", [None, np.nan, "", 1, False, "label\x00"])
def test_file_classification_sheet_never_coerces_invalid_labels(invalid):
    plan, nodes, edges, data = _file_classification_sheet()
    data.target[0] = invalid
    with pytest.raises(SheetFoldValidationError, match="class labels"):
        prepare_sheet_fold_validation(plan, nodes, edges, data)


def test_grouped_classification_keeps_more_than_twenty_specimens_together():
    groups = np.repeat(np.arange(40), 2)
    target = np.tile(["a", "b"], 40)
    plan = reconstruct_split_plan(
        task_type="classification", n_samples=len(target), outer_splits=5, target=target, groups=groups
    )
    assert plan.method == "stratified_group_kfold"
    assert len(plan.folds) == 5
    plan.validate(groups)
    with pytest.raises(ValueError, match="valid group"):
        reconstruct_split_plan(
            task_type="classification",
            n_samples=len(target),
            outer_splits=5,
            target=target,
            groups=[*groups[:-1], None],
        )


@pytest.mark.parametrize("correction", ["msc", "emsc"])
@pytest.mark.parametrize(
    ("method", "rule"),
    [
        ("contiguous", "fixed"),
        ("venetian", "minimum"),
        ("random", "one_standard_error"),
        ("leave_one_out", "minimum"),
        ("group", "fixed"),
        ("published", "minimum"),
    ],
)
async def test_visible_validation_refits_only_training_rows(tmp_path, monkeypatch, correction, method, rule):
    from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis
    from spectra_sherpa.app.services.dag.nodes.modeling.calibration_cv_node import calibration_cv, fold_plan
    from spectra_sherpa.app.services.dag.nodes.preprocessing.emsc_node import EMSCNode
    from spectra_sherpa.app.services.dag.nodes.preprocessing.msc_node import MSCNode

    data = _dataset(12)
    groups = np.repeat(np.arange(6), 2)
    labels = groups % 3
    data.sample_axis = SampleAxis(
        labels=[f"s{i}" for i in range(12)],
        sample_table={
            "specimen": groups.tolist(),
            "published": labels.tolist(),
            **({"specimen_id": groups.tolist()} if method in {"group", "published"} else {}),
        },
    )
    kind = f"preprocess.{correction}"
    design = dict(
        cv_method=method,
        folds=3,
        repeats=2 if method == "random" else 1,
        random_seed=42,
        selection_rule=rule,
        max_components=3,
    )
    column = {"group": "specimen", "published": "published"}.get(method)
    expected = await calibration_cv(
        data,
        **design,
        group_column=column or "",
        n_components=2,
        scale=True,
        preprocessing=[{"node_type": kind, "parameters": {}}],
    )
    seen = []
    cls = MSCNode if correction == "msc" else EMSCNode
    fit = cls.fit_fitted_state

    def record_fit(self, source, *args, **kwargs):
        seen.append(np.array(source.X))
        return fit(self, source, *args, **kwargs)

    monkeypatch.setattr(cls, "fit_fitted_state", record_fit)
    if column:
        design["fold_column" if method == "published" else "group_column"] = column
    executor = DAGExecutor(process_pool=None, runtime=ExecutionRuntime(model_artifact_writer=ModelStore(tmp_path)))
    executor._process_pool = None
    for node in (
        WorkflowNode("source", "data.file_load", {"experiment_id": 1, "file_id": 2}),
        WorkflowNode("scale", kind, {}),
        CHAIN[1],
        WorkflowNode("score", "diagnostics.regression_evaluator", design),
    ):
        executor.add_node(node)
    for edge in [WorkflowEdge("source", "scale"), *_edges()]:
        executor.add_edge(edge)
    executor.inject_result("source", data)
    results = await executor.execute()
    score = results["score"]["default"]
    assert score["selected_components"] == expected["selected_components"]
    assert score["selected"] == expected["selected"]
    assert score["out_of_fold_predictions"] == expected["out_of_fold_predictions"]
    assert results["model"]["fitted_state"]["state"]["n_components"] == expected["selected_components"]
    # The visible preprocessing node also computes a full-population preview.
    np.testing.assert_array_equal(seen.pop(0), data.X)
    for repeat in range(design["repeats"]):
        for train, _ in fold_plan(
            len(data.X),
            method=method,
            folds=3,
            repeat=repeat,
            groups=groups if method == "group" else labels if method == "published" else None,
        ):
            np.testing.assert_array_equal(seen.pop(0), data.X[train])
    assert not seen


def test_published_fold_labels_cannot_split_specimens():
    from spectra_sherpa.app.services.dag.sheet_fold_validation import study_split_plan

    with pytest.raises(ValueError, match="group"):
        study_split_plan(6, method="published", folds=2, groups=[1, 1, 2, 2, 3, 3], published_folds=[1, 2, 1, 1, 2, 2])


@pytest.mark.parametrize(
    "rule,model",
    [("minimum", "model.fitted_pls"), ("one_standard_error", "model.fitted_pls"), ("minimum", "model.fitted_pcr")],
)
async def test_campaign_study_scores_fixed_candidate_after_filter(tmp_path, monkeypatch, rule, model):
    from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis
    from spectra_sherpa.app.services.dag import study_validation
    from spectra_sherpa.app.services.dag.sheet_fold_validation import study_split_plan

    data = _dataset(18)
    data.sample_axis = SampleAxis(
        labels=[f"s{i}" for i in range(18)], sample_table={"source_partition": ["train"] * 12 + ["test"] * 6}
    )
    split = study_split_plan(12, method="venetian", folds=3)
    plan = _plan(data, outer_splits=3, split_digest=split.digest)
    chain = [
        WorkflowNode("model", model, {"n_components": 1}),
        WorkflowNode(
            "score",
            "diagnostics.regression_evaluator",
            {"cv_method": "venetian", "folds": 3, "selection_rule": rule, "max_components": 5},
        ),
    ]
    filtered = SherpaDataset(X=data.X[:12], target=data.target[:12], feature_axis=data.feature_axis)
    edges = [WorkflowEdge("model", "score")]
    graph, capability, actual = prepare_sheet_fold_validation(plan, chain, edges, filtered)
    expected = await run_sheet_fold_validation_async(graph, capability, actual)
    with pytest.raises(SheetFoldValidationError, match="saved campaign"):
        prepare_sheet_fold_validation(_plan(data, outer_splits=3, split_digest="a" * 64), chain, edges, filtered)
    monkeypatch.setattr(study_validation, "fit_study", lambda *args: pytest.fail("campaign selected LVs again"))
    executor = DAGExecutor(process_pool=None, runtime=ExecutionRuntime(model_artifact_writer=ModelStore(tmp_path)))
    executor._process_pool = None
    for node in (
        WorkflowNode("source", "data.file_load", {"experiment_id": 1, "file_id": 2}),
        WorkflowNode(
            "filter",
            "data.filter_samples",
            {
                "field": "sample_table",
                "sample_table_column": "source_partition",
                "pattern": "train",
                "match_mode": "equals",
                "case_sensitive": True,
                "invert": False,
            },
        ),
        *chain,
    ):
        executor.add_node(node)
    for edge in [WorkflowEdge("source", "filter"), WorkflowEdge("filter", "model"), *edges]:
        executor.add_edge(edge)
    executor.fold_validation_plan = _plan(
        data, outer_splits=3, split_digest=split.digest, dataset_content_digest=capability["content_digest"]
    )
    executor.inject_result("source", data)
    results = await executor.execute()
    metrics = results["score"]["default"]
    assert metrics["fold_validation"]["data_identity"] == "verified_same"
    assert metrics["rmse"] == pytest.approx(expected["metrics"]["rmse"])
    assert results["model"]["fitted_state"]["state"]["n_components"] == 1
    rows = results["score"]["comparison"]["data"]
    assert len(rows) == 12 and all(r["role"] == "cross_validation" for r in rows)
    assert np.sqrt(np.mean([r["residual"] ** 2 for r in rows])) == pytest.approx(metrics["rmse"])
    if model == "model.fitted_pls":
        assert results["model"]["component_curve"]["cross_validation"]["status"] != "available"

    executor.fold_validation_plan = _plan(
        data, outer_splits=3, split_digest=split.digest, dataset_content_digest="0" * 64
    )
    changed = await executor.execute()
    scope = changed["score"]["default"]["fold_validation"]
    assert scope["same_fold_indices"] and scope["data_identity"] == "unknown"
    assert "New cross-validation" in scope["comparison_notice"]


@pytest.mark.parametrize(
    "design,reason",
    [
        ({"cv_method": "leave_one_out", "selection_rule": "minimum"}, "Repeated specimen_id"),
        ({"cv_method": "leave_one_out", "selection_rule": "one_standard_error"}, "Repeated specimen_id"),
        ({"cv_method": "group", "group_column": "bad"}, "divides repeated specimen_id"),
        ({"cv_method": "published", "fold_column": "bad"}, "divides repeated specimen_id"),
        ({"cv_method": "contiguous"}, "verified raw stage"),
    ],
)
async def test_visible_study_refuses_unsafe_raw_boundary(tmp_path, design, reason):
    from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis

    data = _dataset(12)
    data.sample_axis = SampleAxis(
        labels=[f"s{i}" for i in range(12)],
        sample_table={"specimen_id": np.repeat(np.arange(6), 2).tolist(), "bad": (np.arange(12) % 3).tolist()},
    )
    data.provenance.append(
        "data.file_load", {"stage": "preprocessed" if design["cv_method"] == "contiguous" else "raw"}
    )
    executor = _executor(data, None, tmp_path)
    params = {**design, "folds": 3, "max_components": 3}
    executor.nodes["score"].parameters.update(params)
    with pytest.raises(SheetFoldValidationError, match=reason):
        prepare_sheet_fold_validation(
            _plan(data), [*CHAIN[:2], WorkflowNode("score", "diagnostics.regression_evaluator", params)], _edges(), data
        )
    with pytest.raises(ValueError, match=reason):
        await executor.execute()


@pytest.mark.parametrize("columns", [("lot",), ("plant", "lot")])
def test_campaign_plan_replays_unattached_specimens_without_changing_old_plans(monkeypatch, columns):
    from spectra_sherpa.app.lib import local_example_pack
    from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis
    from spectra_sherpa.app.services.dag import sheet_fold_validation as sheets
    from spectra_sherpa.app.services.dag.spectral_capability import SpectralDatasetCapability

    original_data = _dataset()
    dataset = SherpaDataset(
        X=original_data.X.astype(np.float32),
        target=original_data.target.astype(np.float32),
        feature_axis=original_data.feature_axis,
    )
    lots = np.repeat(np.arange(15), 2)
    plants = ["A"] * dataset.n_samples
    dataset.sample_axis = SampleAxis(sample_table={"lot": lots.tolist(), "plant": plants})
    dataset.set_extra("ingestion.authority", {"source_members": [{"sha256": "a" * 64}]})
    monkeypatch.setattr(
        local_example_pack,
        "_specimen_identity_manifest",
        lambda: {"example": {"file_sha256": ["a" * 64], "columns": list(columns)}},
    )
    groups = lots if len(columns) == 1 else np.asarray([f"A|{lot}" for lot in lots])
    expected = reconstruct_split_plan(
        task_type="regression", n_samples=dataset.n_samples, outer_splits=5, target=dataset.target, groups=groups
    )
    original = _plan(dataset)
    plan = _plan(
        dataset,
        schema_version=sheets.GROUPED_SHEET_FOLD_VALIDATION_VERSION,
        group_column=" + ".join(columns),
        split_digest=expected.digest,
    )
    assert SheetFoldValidationPlan.from_dict(plan.as_dict()) == plan
    _, wire, split = prepare_sheet_fold_validation(plan, CHAIN, _edges(), dataset)
    assert split.digest == expected.digest
    worker = SpectralDatasetCapability.from_dataset(
        SherpaDataset(
            X=dataset.X.astype(float), target=dataset.target.astype(float), feature_axis=dataset.feature_axis
        ),
        groups=groups,
        custody_id="worker",
    )
    assert wire["content_digest"] == worker.content_digest
    np.testing.assert_array_equal(SpectralDatasetCapability.from_wire(wire).arrays["groups"], groups)
    for fold in split.folds:
        assert set(groups[fold.train]).isdisjoint(groups[fold.test])
    # A historical row-wise evaluation must not acquire new grouped semantics.
    assert "group_column" not in original.as_dict()
    assert prepare_sheet_fold_validation(original, CHAIN, _edges(), dataset)[2].digest == original.split_digest
    if len(columns) == 2:
        dataset.set_extra("ingestion.authority", {"source_members": [{"sha256": "b" * 64}]})
    else:
        dataset.sample_axis = SampleAxis(sample_table={"plant": plants})
    with pytest.raises(SheetFoldValidationError, match="group"):
        prepare_sheet_fold_validation(plan, CHAIN, _edges(), dataset)


@pytest.mark.parametrize("grouped", [False, True])
async def test_reopened_candidate_applies_only_verified_worker_masks(tmp_path, grouped):
    from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis
    from spectra_sherpa.app.lib.workflow_population import source_population_outputs
    from spectra_sherpa.app.services.dag.sheet_fold_validation import GROUPED_SHEET_FOLD_VALIDATION_VERSION
    from spectra_sherpa.app.services.dag.spectral_capability import SpectralDatasetCapability

    data = _dataset(24)
    lots = np.repeat(np.arange(12), 2)
    data.sample_axis = SampleAxis(
        labels=[f"sample-{i}" for i in range(24)], include_mask=np.arange(24) >= 4, sample_table={"lot": lots.tolist()}
    )
    data.feature_axis = data.feature_axis.model_copy(update={"include_mask": np.arange(12) != 2})
    # Match the saved-run worker's ordered projection, before preprocessing.
    selected = data[np.flatnonzero(data.sample_axis.include_mask), :][:, np.flatnonzero(data.feature_axis.include_mask)]
    groups = lots[4:] if grouped else None
    split = reconstruct_split_plan(
        task_type="regression", n_samples=20, outer_splits=5, target=selected.target, groups=groups
    )
    expected = SpectralDatasetCapability.from_dataset(
        SherpaDataset(X=selected.X, target=selected.target, feature_axis=selected.feature_axis),
        groups=groups,
        custody_id="worker",
    )
    params = {"schema_version": GROUPED_SHEET_FOLD_VALIDATION_VERSION, "group_column": "lot"} if grouped else {}
    plan = _plan(data, split_digest=split.digest, dataset_content_digest=expected.content_digest, **params)
    source = source_population_outputs(data, node_id="source")["default"]
    assert source.shape == (20, 12)
    results = await _executor(source, plan, tmp_path).execute()
    assert results["scale"]["default"].shape == (20, 11)
    scope = results["score"]["default"]["fold_validation"]
    assert scope["data_identity"] == "verified_same" and scope["same_fold_indices"]
    _, wire, actual = prepare_sheet_fold_validation(plan, CHAIN, _edges(), data)
    assert actual.digest == split.digest and wire["content_digest"] == expected.content_digest
    data.feature_axis = data.feature_axis.model_copy(update={"include_mask": np.arange(12) != 1})
    changed = source_population_outputs(data, node_id="source")["default"]
    with pytest.raises(ValueError, match="campaign"):
        await _executor(changed, plan, tmp_path).execute()


def test_masked_holdout_keeps_test_membership_and_requires_identical_training_features():
    from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis
    from spectra_sherpa.app.services.dag.sheet_fold_validation import selected_holdout_features

    data = _dataset()
    data.feature_axis = data.feature_axis.model_copy(update={"include_mask": np.arange(12) != 2})
    train, test = data[:20], data[20:]
    selected = selected_holdout_features(train, test)
    np.testing.assert_array_equal(selected.X, data.X[20:, np.arange(12) != 2])
    np.testing.assert_array_equal(selected.target, test.target)
    test.sample_axis = SampleAxis(include_mask=[True] * 9 + [False])
    with pytest.raises(SheetFoldValidationError, match="membership"):
        selected_holdout_features(train, test)
    test.feature_axis = test.feature_axis.model_copy(update={"include_mask": np.arange(12) != 3})
    with pytest.raises(SheetFoldValidationError, match="features"):
        selected_holdout_features(train, test)
