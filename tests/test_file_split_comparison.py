"""Retained single-file population proofs for cross-sheet model comparisons."""

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from spectra_sherpa.app.lib.axes import SampleAxis
from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset, TargetContext
from spectra_sherpa.app.lib.workflow_population import source_population_outputs
from spectra_sherpa.app.services import run_output_retention as retention
from spectra_sherpa.app.services.dag.meta_helpers import add_processing_step
from spectra_sherpa.app.services.dag.nodes.data.split_planner import materialize_split_outputs, plan_train_test_split
from spectra_sherpa.app.services.dag.regression_comparison import build_regression_comparison
from spectra_sherpa.app.services.scientific_comparison import compare_saved_run_evidence
from spectra_sherpa.core.target_authority import TargetAuthority


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setattr(retention, "settings", replace(retention.settings, data_dir=tmp_path))

    def save(identifier, change=None):
        x = np.arange(36, dtype=float).reshape(12, 3)
        y = np.arange(12, dtype=float)
        authority = TargetAuthority(column="Water", units="%", target_type="continuous", source_digest="a" * 64)
        context = TargetContext(
            selected_target="Water",
            target_names=["Water"],
            target_units="%",
            target_type="continuous",
            selected_authority=authority,
        )
        source = SherpaDataset(
            X=x,
            target=y,
            target_context=context,
            sample_axis=SampleAxis(sample_table={"sample_id": [f"id-{i}" for i in range(12)]}),
            extra={"ingestion.authority": {"source_members": [{"sha256": authority.source_digest}]}},
        )
        loaded = source_population_outputs(source, node_id="source")
        plan = plan_train_test_split(x, y, method="random", random_seed=42)
        split = materialize_split_outputs(loaded["default"], x, y, plan, node_id="split", target_context=context)
        target = y[plan.test_indices]
        comparison = build_regression_comparison(
            target,
            target + identifier / 10,
            role="held_out_test",
            target_names=["Water"],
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
                {
                    "node_id": "source",
                    "node_type": "data.file_load",
                    "parameters": {"target_authority": authority.model_dump()},
                },
                {"node_id": "split", "node_type": "data.train_test_split"},
            ],
            "edges": [{"from_node_id": "source", "from_output": "default", "to_node_id": "split", "to_input": "X"}],
        }
        if change:
            change(loaded["exclusions"], split, definition)
        evidence = retention.retain_run_outputs(
            1,
            {
                "source": loaded,
                "split": split,
                "eval": {"comparison": comparison},
                "__workflow__": {"definition": definition},
            },
            {},
        )
        return SimpleNamespace(
            id=identifier, user_id=1, name="Model", diagnostics={}, source_metadata={}, evidence_completeness=evidence
        )

    return save


def test_two_sheets_share_exact_population(run):
    result = compare_saved_run_evidence([run(1), run(2)])
    sections = {section.role: section for section in result.pairs[0].sections}
    assert sections["held_out"].state == "comparable"
    assert sections["held_out"].metric_values["rmse"] == pytest.approx({"left": 0.1, "right": 0.2})
    assert sections["training_cv"].state == "unavailable"
    assert result.items[0].population.source_count == 12


@pytest.mark.parametrize(
    "change",
    [
        lambda receipt, split, graph: receipt["rows"][0].update(sample_id="different"),
        lambda receipt, split, graph: receipt.update(identity_basis="labels"),
        lambda receipt, split, graph: receipt["rows"][1].update(observation_ref="unbound"),
        lambda receipt, split, graph: graph["nodes"][0]["parameters"]["target_authority"].update(
            source_digest="b" * 64
        ),
        lambda receipt, split, graph: graph["edges"].append(graph["edges"][0].copy()),
        lambda receipt, split, graph: split["X_train"].data.__setitem__((0, 0), -10),
        lambda receipt, split, graph: split["X_train"].target.__setitem__(0, -10),
        lambda receipt, split, graph: split["X_train"].meta.update(source_collection={}),
        lambda receipt, split, graph: split["X_test"].meta.update(
            {"ingestion.authority": {"source_members": [{"sha256": "b" * 64}]}}
        ),
        lambda receipt, split, graph: add_processing_step(
            split["X_train"], "data.train_test_split", {"split": "test"}, node_id="split"
        ),
    ],
)
def test_contradictory_receipts_never_qualify(run, change):
    result = compare_saved_run_evidence([run(1), run(2, change)])
    held = next(section for section in result.pairs[0].sections if section.role == "held_out")
    assert held.state != "comparable"
    assert not held.metric_values
