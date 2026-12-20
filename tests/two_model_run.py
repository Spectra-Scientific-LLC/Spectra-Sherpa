"""One saved Run with two fits on a shared split. Used by the G06 regression tests.

SNV with three components and MSC with five share one training and test set.
The bundled walnut spectra keep the case offline and deterministic.
"""

from __future__ import annotations

from copy import deepcopy

from sqlalchemy.ext.asyncio import async_sessionmaker

DATASET = "prepared-dryad-walnut-moisture-nir-manual"
SLUG = "two-model-regression-case"


def two_model_template(
    *, labels=("SNV · 3 LV", "MSC · 5 LV"), other_split=False, second_evaluator=False, extra_models=0, reverse=False
):
    """Derive the graph from a shipped template so data binding stays the shipped one."""
    from spectra_sherpa.app.core.template_loader import TemplateLoader

    base = next(t for t in TemplateLoader().load_all() if t["slug"] == "pub-peng-2021-walnut-moisture")
    data = deepcopy(base)
    graph = data["template_data"]
    source = next(n for n in graph["nodes"] if n["node_id"] == "data_1")
    nodes = [source, _node("split", "data.train_test_split", split_method="random", test_size=0.25, random_seed=42)]
    edges = [("data_1", "default", "split", "X")]
    for key, kind, params, components, label in (
        ("snv", "preprocess.normalize", {"method": "snv"}, 3, labels[0]),
        ("msc", "preprocess.msc", {"reference_method": "mean"}, 5, labels[1]),
    ):
        # A second split with another seed keeps every count and changes the samples.
        split = "other_split" if other_split and key == "msc" else "split"
        nodes += [
            _node(f"{key}_train", kind, **params),
            _node(f"{key}_test", kind, **params),
            _node(f"{key}_fit", "model.fitted_pls", label=label, n_components=components, scale=False),
            _node(f"{key}_predict", "model.predict_regression"),
            _node(f"{key}_score", "diagnostics.labeled_regression_evaluator"),
        ]
        edges += [
            (split, "X_train", f"{key}_train", "default"),
            (split, "X_test", f"{key}_test", "default"),
            (f"{key}_train", "default", f"{key}_fit", "default"),
            (split, "y_train", f"{key}_fit", "y"),
            (f"{key}_test", "default", f"{key}_predict", "default"),
            (f"{key}_fit", "fitted_state", f"{key}_predict", "fitted_state"),
            (f"{key}_predict", "default", f"{key}_score", "default"),
            (split, "y_test", f"{key}_score", "y_true"),
            (split, "X_test", f"{key}_score", "sample_context"),
        ]
        if kind == "preprocess.msc":
            edges += [(split, "X_train", f"{key}_{side}", "reference") for side in ("train", "test")]
    if other_split:
        nodes.insert(
            2, _node("other_split", "data.train_test_split", split_method="random", test_size=0.25, random_seed=7)
        )
        edges.append(("data_1", "default", "other_split", "X"))
    if second_evaluator:
        nodes.append(_node("msc_score_2", "diagnostics.labeled_regression_evaluator"))
        edges += [
            ("msc_predict", "default", "msc_score_2", "default"),
            ("split", "y_test", "msc_score_2", "y_true"),
            ("split", "X_test", "msc_score_2", "sample_context"),
        ]
    for index in range(extra_models):
        key = f"extra_{index:02d}"
        nodes += [
            _node(f"{key}_fit", "model.fitted_pls", label=key, n_components=1 + index % 4, scale=False),
            _node(f"{key}_predict", "model.predict_regression"),
            _node(f"{key}_score", "diagnostics.labeled_regression_evaluator"),
        ]
        edges += [
            ("split", "X_train", f"{key}_fit", "default"),
            ("split", "y_train", f"{key}_fit", "y"),
            ("split", "X_test", f"{key}_predict", "default"),
            (f"{key}_fit", "fitted_state", f"{key}_predict", "fitted_state"),
            (f"{key}_predict", "default", f"{key}_score", "default"),
            ("split", "y_test", f"{key}_score", "y_true"),
            ("split", "X_test", f"{key}_score", "sample_context"),
        ]
    if reverse:
        # List the MSC evaluation before the SNV one. Order must never decide attribution.
        nodes.sort(key=lambda node: node["node_id"] != "msc_score")
    graph.update(
        nodes=nodes,
        edges=[dict(from_node_id=a, from_output=b, to_node_id=c, to_input=d) for a, b, c, d in edges],
    )
    graph.pop("publication", None)
    return {**data, "slug": SLUG, "name": "Two models on one split"}


def _node(node_id, node_type, *, label=None, **parameters):
    return dict(
        node_id=node_id,
        node_type=node_type,
        label=label or node_id,
        parameters=parameters,
        position_x=0,
        position_y=0,
    )


async def run_two_models(auth_client, test_session, monkeypatch, **options):
    """Execute the case through the public API and return (project, workflow, run) ids."""
    from spectra_sherpa.app.db import session as db_session
    from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
    from spectra_sherpa.app.types import ensure_type_registry_loaded

    ensure_type_registry_loaded()
    monkeypatch.delenv("SPECTRA_LOCAL_EXAMPLE_PACK", raising=False)
    monkeypatch.setattr(db_session, "async_session", async_sessionmaker(test_session.bind, expire_on_commit=False))
    template = WorkflowTemplate(**two_model_template(**options))
    test_session.add(template)
    await test_session.commit()

    async def post(path, **body):
        response = await auth_client.post(f"/api/v1/{path}", json=body)
        assert response.is_success, response.text
        return response.json()

    project = await post("projects", name="Two models")
    workflow = await post(
        f"workflow-templates/{template.id}/instantiate",
        workflow_name="Two models",
        project_id=project["id"],
        launch_mode="example",
    )
    run = await post(f"workflows/{workflow['id']}/execute")
    assert run["status"] == "completed", run.get("error")
    return project["id"], workflow["id"], run["run_id"]
