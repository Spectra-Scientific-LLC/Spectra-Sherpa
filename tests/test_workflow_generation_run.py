"""Public graph validation and layout tests."""

import pytest

from spectra_sherpa.app.api.v1.routes.workflows.crud import _layout_dag_spec_nodes
from spectra_sherpa.app.schemas.workflows import (
    WorkflowDagSpecEdge,
    WorkflowDagSpecNode,
)
from spectra_sherpa.app.services.tools.builtin.workflow import validate_workflow

_PLSDA_HOLDOUT_NODES = [
    {
        "id": "data_1",
        "type": "data.file_load",
        "parameters": {"experiment_id": 1, "file_id": 1, "stage": "raw"},
    },
    {
        "id": "partition_1",
        "type": "data.train_test_split",
        "parameters": {"split_method": "stratified", "test_size": 0.25},
    },
    {
        "id": "preprocess_train",
        "type": "preprocess.scale",
        "parameters": {"method": "autoscale"},
    },
    {
        "id": "preprocess_test",
        "type": "preprocess.scale",
        "parameters": {"method": "autoscale"},
    },
    {
        "id": "model_1",
        "type": "classification.plsda",
        "parameters": {"n_components": 3},
    },
    {"id": "predict_1", "type": "classification.apply_plsda", "parameters": {}},
    {
        "id": "eval_1",
        "type": "diagnostics.classification_evaluator",
        "parameters": {},
    },
]

_PLSDA_HOLDOUT_EDGES = [
    {"source": "data_1", "target": "partition_1", "to_input": "X"},
    {
        "source": "partition_1",
        "target": "preprocess_train",
        "from_output": "X_train",
        "to_input": "default",
    },
    {
        "source": "partition_1",
        "target": "preprocess_test",
        "from_output": "X_test",
        "to_input": "default",
    },
    {
        "source": "partition_1",
        "target": "preprocess_test",
        "from_output": "X_train",
        "to_input": "reference",
    },
    {"source": "preprocess_train", "target": "model_1", "to_input": "X"},
    {"source": "preprocess_test", "target": "predict_1", "to_input": "default"},
    {
        "source": "model_1",
        "target": "predict_1",
        "from_output": "fitted_state",
        "to_input": "fitted_state",
    },
    {
        "source": "predict_1",
        "target": "eval_1",
        "from_output": "y_pred",
        "to_input": "default",
    },
    {
        "source": "partition_1",
        "target": "eval_1",
        "from_output": "y_test",
        "to_input": "y_true",
    },
]


def test_ai_fork_layout_matches_vertical_classification_template_lanes() -> None:
    """Fallback positions should follow the train/test template layout convention."""
    nodes = [
        WorkflowDagSpecNode(id="data_1", type="data.file_load"),
        WorkflowDagSpecNode(id="partition_1", type="data.train_test_split"),
        WorkflowDagSpecNode(id="preprocess_train", type="preprocess.scale"),
        WorkflowDagSpecNode(id="preprocess_test", type="preprocess.scale"),
        WorkflowDagSpecNode(id="model_1", type="classification.plsda"),
        WorkflowDagSpecNode(id="predict_1", type="classification.apply_plsda"),
        WorkflowDagSpecNode(id="eval_1", type="diagnostics.classification_evaluator"),
        WorkflowDagSpecNode(id="table_1", type="output.data_table"),
        WorkflowDagSpecNode(id="viz_1", type="output.plot"),
    ]
    edges = [
        WorkflowDagSpecEdge(source="data_1", target="partition_1", to_input="X"),
        WorkflowDagSpecEdge(
            source="partition_1",
            target="preprocess_train",
            from_output="X_train",
            to_input="default",
        ),
        WorkflowDagSpecEdge(
            source="partition_1",
            target="preprocess_test",
            from_output="X_test",
            to_input="default",
        ),
        WorkflowDagSpecEdge(
            source="partition_1",
            target="preprocess_test",
            from_output="X_train",
            to_input="reference",
        ),
        WorkflowDagSpecEdge(source="preprocess_train", target="model_1", to_input="X"),
        WorkflowDagSpecEdge(source="preprocess_test", target="predict_1", to_input="default"),
        WorkflowDagSpecEdge(
            source="model_1",
            target="predict_1",
            from_output="fitted_state",
            to_input="fitted_state",
        ),
        WorkflowDagSpecEdge(
            source="predict_1",
            target="eval_1",
            from_output="y_pred",
            to_input="y_pred",
        ),
        WorkflowDagSpecEdge(
            source="partition_1",
            target="eval_1",
            from_output="y_test",
            to_input="y_true",
        ),
        WorkflowDagSpecEdge(
            source="eval_1",
            target="table_1",
            from_output="metrics",
        ),
        WorkflowDagSpecEdge(
            source="eval_1",
            target="viz_1",
            from_output="visualization",
        ),
    ]

    assert _layout_dag_spec_nodes(nodes, edges) == {
        "data_1": (175.0, 50.0),
        "partition_1": (175.0, 250.0),
        "preprocess_train": (175.0, 450.0),
        "preprocess_test": (500.0, 450.0),
        "model_1": (175.0, 650.0),
        "predict_1": (500.0, 650.0),
        "eval_1": (500.0, 850.0),
        "table_1": (175.0, 1050.0),
        "viz_1": (500.0, 1050.0),
    }


def test_validate_workflow_accepts_template_style_plsda_holdout_topology() -> None:
    result = validate_workflow(_PLSDA_HOLDOUT_NODES, _PLSDA_HOLDOUT_EDGES)

    assert result["valid"] is True
    assert [issue for issue in result["issues"] if issue["severity"] == "error"] == []


def test_validate_workflow_rejects_collapsed_classification_test_branch() -> None:
    collapsed_nodes = [node for node in _PLSDA_HOLDOUT_NODES if node["id"] != "preprocess_test"]
    collapsed_edges = [
        edge
        for edge in _PLSDA_HOLDOUT_EDGES
        if edge.get("target") != "preprocess_test" and edge.get("target") != "predict_1"
    ]
    collapsed_edges.extend(
        [
            {
                "source": "preprocess_train",
                "target": "predict_1",
                "to_input": "default",
            },
            {
                "source": "model_1",
                "target": "predict_1",
                "from_output": "fitted_state",
                "to_input": "fitted_state",
            },
        ]
    )

    result = validate_workflow(collapsed_nodes, collapsed_edges)
    codes = {issue.get("code") for issue in result["issues"]}

    assert result["valid"] is False
    assert "population_authority" in codes


def test_validate_workflow_requires_training_reference_for_scaled_test_branch() -> None:
    missing_reference_edges = [
        edge
        for edge in _PLSDA_HOLDOUT_EDGES
        if not (
            edge.get("target") == "preprocess_test"
            and edge.get("from_output") == "X_train"
            and edge.get("to_input") == "reference"
        )
    ]

    result = validate_workflow(_PLSDA_HOLDOUT_NODES, missing_reference_edges)
    codes = {issue.get("code") for issue in result["issues"]}

    assert result["valid"] is False
    assert "population_authority" in codes


def test_validate_workflow_requires_holdout_eval_to_use_y_test() -> None:
    wrong_eval_edges = [
        edge
        for edge in _PLSDA_HOLDOUT_EDGES
        if not (edge.get("target") == "eval_1" and edge.get("to_input") == "y_true")
    ]
    wrong_eval_edges.append(
        {
            "source": "partition_1",
            "target": "eval_1",
            "from_output": "y_train",
            "to_input": "y_true",
        }
    )

    result = validate_workflow(_PLSDA_HOLDOUT_NODES, wrong_eval_edges)
    codes = {issue.get("code") for issue in result["issues"]}

    assert result["valid"] is False
    assert "population_authority" in codes


@pytest.mark.asyncio
async def test_no_advisor_fork_route(auth_client):
    response = await auth_client.post("/api/v1/workflows/1/ai-fork", json={})
    assert response.status_code in (404, 405)
