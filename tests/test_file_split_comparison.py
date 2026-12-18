"""Retained single-file population proofs for cross-sheet model comparisons."""

import asyncio
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from spectra_sherpa.app.lib.axes import SampleAxis
from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset, SpectralAxis, TargetContext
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

    def save(identifier, change=None, *, transform=False):
        x = np.arange(144, dtype=float).reshape(12, 12) ** 2 if transform else np.arange(36, dtype=float).reshape(12, 3)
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
            feature_axis=(
                SpectralAxis(values=np.arange(1000.0, 1012.0), units="nm", title="Wavelength") if transform else None
            ),
            sample_axis=SampleAxis(sample_table={"sample_id": [f"id-{i}" for i in range(12)]}),
            extra={"ingestion.authority": {"source_members": [{"sha256": authority.source_digest}]}},
        )
        if transform:
            add_processing_step(source, "data.file_load", {}, node_id="source")
        loaded = source_population_outputs(source, node_id="source")
        outputs = {}
        parent = "source"
        current = loaded["default"]
        steps = []
        edges = []
        if transform:
            from spectra_sherpa.app.services.dag.nodes.preprocessing.clip_range_node import ClipRangeNode
            from spectra_sherpa.app.services.dag.nodes.preprocessing.derivative_node import DerivativeNode
            from spectra_sherpa.app.services.dag.nodes.preprocessing.normalize_node import NormalizeNode

            for key, cls, params in [
                ("clip", ClipRangeNode, dict(minimum=1001.0, maximum=1010.0)),
                ("snv", NormalizeNode, dict(method="snv")),
                ("derivative", DerivativeNode, dict(method="savitzky_golay", size=5, order=2, deriv="1")),
            ]:
                current = asyncio.run(cls(key, params).execute(input_data=current)).outputs["default"]
                outputs[key] = {"default": current}
                steps.append(dict(node_id=key, node_type=cls.metadata.node_type, parameters=params))
                edges.append(dict(from_node_id=parent, from_output="default", to_node_id=key, to_input="default"))
                parent = key
            x = current.data
        plan = plan_train_test_split(x, y, method="random", random_seed=42)
        split = materialize_split_outputs(current, x, y, plan, node_id="split", target_context=context)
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
                *steps,
                {"node_id": "split", "node_type": "data.train_test_split"},
            ],
            "edges": [
                *edges,
                {"from_node_id": parent, "from_output": "default", "to_node_id": "split", "to_input": "X"},
            ],
        }
        if change:
            change(loaded["exclusions"], split, definition)
        evidence = retention.retain_run_outputs(
            1,
            {
                **outputs,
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


def test_retained_row_local_preprocessing_preserves_comparison(run):
    result = compare_saved_run_evidence([run(1, transform=True), run(2, transform=True)])
    held = next(s for s in result.pairs[0].sections if s.role == "held_out")
    assert held.state == "comparable", result.items[0].population.limitations
    assert held.metric_values["rmse"] == pytest.approx({"left": 0.1, "right": 0.2})


@pytest.mark.parametrize(
    "change",
    [
        lambda r, s, g: g["nodes"][2]["parameters"].update(method="scale"),
        lambda r, s, g: g["nodes"][3]["parameters"].update(size=7),
        lambda r, s, g: g["nodes"][1]["parameters"].update(minimum=1002.0),
        lambda r, s, g: g["nodes"][1].update(node_type="preprocess.msc"),
        lambda r, s, g: g["edges"].append(g["edges"][1].copy()),
        lambda r, s, g: g["edges"][0].update(from_node_id="derivative"),
        lambda r, s, g: g["edges"][1].update(to_input="reference"),
        lambda r, s, g: r["rows"].reverse(),
        lambda r, s, g: s["X_test"].target.__setitem__(0, -1),
    ],
)
def test_preprocessed_file_requires_unbroken_custody(run, change):
    result = compare_saved_run_evidence([run(1, transform=True), run(2, change, transform=True)])
    held = next(s for s in result.pairs[0].sections if s.role == "held_out")
    assert held.state == "unavailable"
    assert not held.metric_values
