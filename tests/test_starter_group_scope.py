"""Group loss is refused per validation consumer, not per source binding."""

from copy import deepcopy

import pytest

from spectra_sherpa.app.api.v1.routes import workflow_templates as routes
from spectra_sherpa.app.core.template_loader import TemplateLoader
from spectra_sherpa.app.types import ensure_type_registry_loaded


def binding():
    return routes.DataBindingSpec(
        source="experiment",
        experiment_id=1,
        file_id=2,
        stage="raw",
        group_column="specimen_id",
        target_authority={
            "schema_version": "spectrasherpa-target-authority/1",
            "column": "Response",
            "target_type": "continuous",
            "units": None,
            "source_digest": "a" * 64,
        },
    )


@pytest.mark.parametrize(
    "slug,refused",
    [
        ("pca", False),
        ("preprocessing", False),
        ("pls_calibration", True),
        ("classification_plsda", True),
        ("nested_cv_validation", True),
    ],
)
def test_group_refusal_follows_each_starter_graph(slug, refused):
    ensure_type_registry_loaded()
    template = next(t for t in TemplateLoader().load_all() if t["slug"] == slug)
    graph = template["template_data"]
    b = binding()
    assert routes._binding_to_file_load_params(b)["file_id"] == 2
    reason = routes._starter_group_binding_refusal(graph["nodes"], graph["edges"], {"data_1": b})
    assert bool(reason) == refused
    if reason:
        assert "Data Portfolio" in reason
    collection = b.model_copy(update={"file_id": None, "file_ids": [2]})
    assert routes._starter_group_binding_refusal(graph["nodes"], graph["edges"], {"data_1": collection}) is None


def test_group_refusal_does_not_leak_between_unconnected_sources():
    ensure_type_registry_loaded()
    nodes = [
        {"node_id": "a", "node_type": "data.file_load"},
        {"node_id": "b", "node_type": "data.file_load"},
        {"node_id": "pca", "node_type": "model.pca"},
        {"node_id": "split", "node_type": "data.train_test_split"},
    ]
    edges = [{"from_node_id": "a", "to_node_id": "pca"}, {"from_node_id": "b", "to_node_id": "split"}]
    assert routes._starter_group_binding_refusal(nodes, edges, {"a": binding()}) is None


@pytest.mark.parametrize(
    "slug",
    [
        "pls_calibration",
        "classification_plsda",
        "knn_classification",
        "simca_classification",
        "representative_calibration",
    ],
)
def test_all_starters_preserve_explicit_partition(slug):
    template = next(t for t in TemplateLoader().load_all() if t["slug"] == slug)
    graph = deepcopy(template["template_data"])
    routes._adapt_starter_to_source_assignment(
        analysis_profile={"source_assignment": {"validation_label": "Validation"}},
        nodes=graph["nodes"],
        edges=graph["edges"],
        source_node_id="data_1",
    )
    splits = [n for n in graph["nodes"] if n["node_type"] == "data.train_test_split"]
    assert splits and all(n["parameters"]["split_method"] == "group_holdout" for n in splits)
    assert all(n["parameters"]["held_out_groups"] == ["Validation"] for n in splits)


def test_source_assignment_does_not_change_other_source_or_inner_split():
    nodes = [
        {"node_id": n, "node_type": "data.train_test_split", "parameters": {"split_method": "random"}}
        for n in ("outer", "inner", "other")
    ]
    edges = [
        {"from_node_id": "a", "to_node_id": "outer"},
        {"from_node_id": "outer", "to_node_id": "inner"},
        {"from_node_id": "b", "to_node_id": "other"},
    ]
    routes._adapt_starter_to_source_assignment(
        analysis_profile={"source_assignment": {"validation_label": "Validation"}},
        nodes=nodes,
        edges=edges,
        source_node_id="a",
    )
    assert nodes[0]["parameters"]["split_method"] == "group_holdout"
    assert nodes[1]["parameters"]["split_method"] == nodes[2]["parameters"]["split_method"] == "random"


@pytest.mark.asyncio
@pytest.mark.parametrize("slug", ["classification_plsda", "knn_classification", "simca_classification"])
async def test_classifier_http_starter_uses_declared_training_validation_rows(
    auth_client, test_session, test_user, slug
):
    import hashlib

    from spectra_sherpa.app.lib.io import load_csv_as_sherpa
    from spectra_sherpa.app.models.project import Project
    from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
    from spectra_sherpa.app.services.dag.nodes.data.transforms import TrainTestSplitNode
    from spectra_sherpa.app.services.experiments import relative_to_data_dir
    from spectra_sherpa.app.services.prepared_data import save_prepared_data_overrides
    from spectra_sherpa.core.prepared_data import apply_dataset_prepared_data_overrides
    from tests.test_canonical_template_project_corpus import _bound_source, _template_record

    ensure_type_registry_loaded()
    project = Project(user_id=test_user.id, name="Explicit classifier partition")
    template = WorkflowTemplate(**_template_record(slug))
    test_session.add_all([project, template])
    await test_session.flush()
    experiment, source_file = await _bound_source(
        session=test_session, user=test_user, project=project, node_id="data_1"
    )
    path = routes.experiment_dir(experiment.id) / source_file.file_path
    path.write_text(
        "Class,f1,f2,Assignment\n"
        + "".join(f"{'A' if i % 2 else 'B'},{i},{i*i},{'Training' if i < 18 else 'Validation'}\n" for i in range(24))
    )
    overrides = {"target_column": "Class", "target_type": "categorical", "assignment_column": "Assignment"}
    save_prepared_data_overrides(overrides, file_path=relative_to_data_dir(path))
    binding = {
        "source": "experiment",
        "experiment_id": experiment.id,
        "file_id": source_file.id,
        "stage": "raw",
        "target_authority": {
            "schema_version": "spectrasherpa-target-authority/1",
            "column": "Class",
            "target_type": "categorical",
            "units": None,
            "source_digest": hashlib.sha256(path.read_bytes()).hexdigest(),
        },
    }
    await test_session.commit()
    preview = await auth_client.post(
        "/api/v1/workflow-templates/binding-compatibility-preview", json={"project_id": project.id, "binding": binding}
    )
    assert preview.status_code == 200, preview.text
    decision = next(d for d in preview.json()["decisions"] if d["template_slug"] == slug)
    assert decision["validation_preview"]["status"] == "feasible", decision
    split_preview = decision["validation_preview"]["splits"][0]
    assert (split_preview["training_count"], split_preview["held_out_count"]) == (18, 6)
    if slug == "classification_plsda":
        assert split_preview["component_cv"]["status"] == "population_feasible"
    created = await auth_client.post(
        f"/api/v1/workflow-templates/{template.id}/instantiate",
        json={"workflow_name": "Source partition", "project_id": project.id, "data_bindings": {"data_1": binding}},
    )
    assert created.status_code == 201, created.text
    split = next(n for n in created.json()["nodes"] if n["node_type"] == "data.train_test_split")
    source = apply_dataset_prepared_data_overrides(load_csv_as_sherpa(path, _infer_implicit_target=False), overrides)
    result = await TrainTestSplitNode(split["node_id"], split["parameters"]).execute(X=source)
    assert result["X_train"].n_samples == 18
    assert result["X_test"].n_samples == 6
    assert set(result["X_train"].sample_axis.sample_table["Assignment"]) == {"Training"}
    assert set(result["X_test"].sample_axis.sample_table["Assignment"]) == {"Validation"}


def test_response_source_cannot_overwrite_predictor_partition():
    nodes = [{"node_id": "split", "node_type": "data.train_test_split", "parameters": {}}]
    edges = [
        {"from_node_id": "x", "to_node_id": "split", "to_input": "X"},
        {"from_node_id": "y", "from_output": "target", "to_node_id": "split", "to_input": "y"},
    ]
    for source in ("x", "y"):
        routes._adapt_starter_to_source_assignment(
            analysis_profile={"source_assignment": {"validation_label": f"{source}-validation"}},
            nodes=nodes,
            edges=edges,
            source_node_id=source,
        )
    assert nodes[0]["parameters"]["held_out_groups"] == ["x-validation"]


@pytest.mark.asyncio
@pytest.mark.parametrize("scope", ["file_ids", "file_id"])
async def test_grouped_coffee_starter_holds_out_whole_lots_and_fits_every_fold_by_lot(
    auth_client, test_session, test_user, scope
):
    import hashlib
    from pathlib import Path

    import numpy as np
    from sqlalchemy import select

    from spectra_sherpa.app.lib.target_authority import issue_target_authority
    from spectra_sherpa.app.models.project import Project
    from spectra_sherpa.app.models.workflow import Workflow
    from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
    from spectra_sherpa.app.services.dag.nodes.data.transforms import TrainTestSplitNode
    from spectra_sherpa.app.services.dag.nodes.modeling.fitted_pls_node import FittedPLSV2Node
    from tests.test_canonical_template_project_corpus import _bound_source, _template_record

    ensure_type_registry_loaded()
    fixtures = Path(__file__).parents[1] / "src/spectra_sherpa/data/release_reference_datasets"
    coffee = next(fixtures.glob("prepared-mendeley-coffee-drying-ftnir-moisture-*.csv"))
    project = Project(user_id=test_user.id, name="Coffee moisture")
    template = WorkflowTemplate(**_template_record("pls_calibration"))
    test_session.add_all([project, template])
    await test_session.flush()
    experiment, member = await _bound_source(
        session=test_session, user=test_user, project=project, node_id="coffee", fixture=coffee
    )
    await test_session.commit()
    loaded = await routes.load_project_dataset(
        test_session, user_id=test_user.id, experiment_id=experiment.id, file_ids=[member.id]
    )
    authority = issue_target_authority(
        loaded.dataset,
        column="Wet-basis moisture",
        target_type="continuous",
        source_digest=hashlib.sha256(coffee.read_bytes()).hexdigest() if scope == "file_id" else None,
    )
    binding = {
        "source": "experiment",
        "stage": "raw",
        "experiment_id": experiment.id,
        scope: member.id if scope == "file_id" else [member.id],
        "target_authority": authority.canonical_dict(),
        "group_column": "analysis_group",
    }
    if scope == "file_id":
        stale = deepcopy(binding)
        stale["target_authority"]["source_digest"] = "0" * 64
        refusal = await auth_client.post(
            "/api/v1/workflow-templates/binding-compatibility-preview",
            json={"project_id": project.id, "binding": stale},
        )
        assert refusal.status_code == 400
    preview = await auth_client.post(
        "/api/v1/workflow-templates/binding-compatibility-preview", json={"project_id": project.id, "binding": binding}
    )
    assert preview.status_code == 200, preview.text
    decision = next(d for d in preview.json()["decisions"] if d["template_slug"] == "pls_calibration")
    assert decision["validation_preview"]["status"] == "feasible", decision["validation_preview"]
    created = await auth_client.post(
        f"/api/v1/workflow-templates/{template.id}/instantiate",
        json={"workflow_name": "Coffee PLS", "project_id": project.id, "data_bindings": {"data_1": binding}},
    )
    assert created.status_code == 201, created.text
    # A companion file-only sheet would silently discard the lot selection.
    purposes = await test_session.scalars(select(Workflow.purpose).where(Workflow.project_id == project.id))
    assert purposes.all() == ["analysis"]
    nodes = {n["node_type"]: n for n in created.json()["nodes"]}
    source = nodes["data.collection_load"]["parameters"]
    assert source["selected_file_ids"] == [str(member.id)]
    assert source["group_column"] == "analysis_group"
    selected = await routes.validate_selection(
        test_session,
        selection=routes.selection_from_parameters(source, dataset_name="Coffee"),
        user_id=test_user.id,
        workflow_project_id=project.id,
    )
    dataset = routes.attach_selected_target_dataset(
        selected.dataset,
        target_type="continuous",
        target_column=authority.column,
        group_column=source["group_column"],
        node_id="data_1",
        target_authority=routes.TargetAuthority.model_validate(source["target_authority"]),
    )
    split = nodes["data.train_test_split"]
    result = await TrainTestSplitNode(split["node_id"], split["parameters"]).execute(X=dataset)
    train, test = result["X_train"], result["X_test"]
    groups = np.asarray(train.sample_axis.sample_table["analysis_group"])
    held = set(test.sample_axis.sample_table["analysis_group"])
    assert train.n_samples + test.n_samples == 73
    assert set(groups).isdisjoint(held)
    assert (len(set(groups)), len(held)) == (15, 5)
    preview_split = decision["validation_preview"]["splits"][0]
    assert (train.n_samples, test.n_samples) == (preview_split["training_count"], preview_split["held_out_count"])
    model = nodes["model.fitted_pls"]
    fitted = await FittedPLSV2Node(model["node_id"], model["parameters"]).execute(input_data=train)
    cv = fitted.outputs["component_curve"]["cross_validation"]
    assert cv["n_groups"] == 15
    assignments = np.asarray(cv["fold_assignments"])
    assert len(assignments) == train.n_samples and len(set(assignments)) == cv["n_folds"]
    for fold in set(assignments):
        assert set(groups[assignments == fold]).isdisjoint(groups[assignments != fold])


@pytest.mark.parametrize("method", ["kennard_stone", "duplex", "spxy"])
def test_grouped_starter_switches_only_outer_space_filling_defaults(method):
    nodes = [
        {
            "node_id": key,
            "node_type": "data.train_test_split",
            "parameters": {"split_method": method, "test_size": 0.25},
        }
        for key in ("outer", "inner", "other")
    ]
    edges = [
        {"from_node_id": "x", "to_node_id": "outer", "to_input": "X"},
        {"from_node_id": "outer", "to_node_id": "inner"},
        {"from_node_id": "x", "to_node_id": "other", "from_output": "target", "to_input": "y"},
    ]
    routes._adapt_starter_to_source_assignment(
        analysis_profile={}, nodes=nodes, edges=edges, source_node_id="x", group_column="lot"
    )
    assert nodes[0]["parameters"] == {"split_method": "random", "test_size": 0.25}
    assert nodes[1]["parameters"]["split_method"] == nodes[2]["parameters"]["split_method"] == method
    routes._adapt_starter_to_source_assignment(
        analysis_profile={"source_assignment": {"validation_label": "Test"}},
        nodes=nodes,
        edges=edges,
        source_node_id="x",
        group_column="lot",
    )
    assert nodes[0]["parameters"]["split_method"] == "group_holdout"
    assert nodes[0]["parameters"]["held_out_groups"] == ["Test"]


@pytest.mark.asyncio
@pytest.mark.parametrize("overlap", [False, True])
async def test_grouped_starter_preserves_or_refuses_original_assignment(overlap):
    from spectra_sherpa.app.services.dag.nodes.data.sample_preparation import attach_target_dataset
    from spectra_sherpa.app.services.starter_validation import preview_starter_validation
    from tests.test_starter_validation import categorical_source, graph

    dataset = categorical_source(["A", "B"] * 12)
    axis = dataset.sample_axis
    axis.sample_table["assignment"] = ["Training"] * 16 + ["Test"] * 8
    axis.sample_table["lot"] = [f"lot-{i % (16 if overlap else 24)}" for i in range(24)]
    dataset.sample_axis = axis
    dataset.meta["csv.assignment_column"] = "assignment"
    dataset = attach_target_dataset(
        dataset,
        None,
        target_type="categorical",
        target_source="sample_table_column",
        target_column="class",
        group_column="lot",
        node_id="target",
    )
    nodes, edges = graph(
        {"split_method": "group_holdout", "held_out_groups": ["Test"], "validation_goal": "source_assignment"}
    )
    preview = await preview_starter_validation(nodes, edges, {"source": dataset})
    if overlap:
        assert preview["status"] == "refused"
        assert "group" in preview["reason"]
    else:
        assert preview["status"] == "feasible"
        assert preview["splits"][0]["held_out_count"] == 8
