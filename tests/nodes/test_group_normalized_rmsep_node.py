"""The cells have equal weight even when calibration ranges differ."""

import numpy as np
import pytest

from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis, SherpaDataset
from spectra_sherpa.app.services.dag.nodes.modeling.group_normalized_rmsep_node import (
    GroupNormalizedRmsepNode,
    normalized_rmsep,
)


def panel():
    ids = [str(i) for i in range(75)]
    labs = list("ABCDE")
    table = {
        "sample_id": ids,
        "laboratory": np.repeat(labs, 15).tolist(),
        "source_sample": [f"X{i}" for i in range(1, 6) for _ in range(3)] * 5,
    }
    context = SherpaDataset(
        X=np.ones((75, 2)), sample_axis=SampleAxis(values=np.arange(75), sample_table=table), target=np.zeros(75)
    )
    fits = {
        "group_column": "laboratory",
        "application_sample_ids": ids,
        "groups": {lab: {"calibration_range": [0.0, i]} for i, lab in enumerate(labs, 1)},
    }
    return context, fits


def test_average_before_normalizing():
    context, fits = panel()
    predictions = np.zeros(75)
    predictions[:3] = [-1, 0, 1]
    predictions[-3:] = [4, 5, 6]
    result = normalized_rmsep(predictions, context, fits, replicates=3)
    assert len(result["cells"]) == 25
    assert result["normalized_rmsep_percent"] == pytest.approx(20)


@pytest.mark.parametrize("issue", ["reordered", "zero_range", "missing_group", "replicates", "nonfinite"])
def test_incomplete_panel(issue):
    context, fits = panel()
    predictions = np.zeros(75)
    if issue == "reordered":
        fits["application_sample_ids"] = list(reversed(fits["application_sample_ids"]))
    if issue == "zero_range":
        fits["groups"]["B"]["calibration_range"] = [2.0, 2.0]
    if issue == "missing_group":
        del fits["groups"]["E"]
    if issue == "nonfinite":
        predictions[-1] = np.nan
    with pytest.raises(ValueError):
        normalized_rmsep(predictions, context, fits, replicates=9 if issue == "replicates" else 3)


def test_export_matches_operation():
    from spectra_sherpa.app.services.dag.node_base import node_registry

    context, fits = panel()
    predictions = np.ones(75)
    results = {}
    node = node_registry.create_node("diagnostics.group_normalized_rmsep", "metric", {"replicates": 3})
    code = node.generate_python({"default": "predictions", "application": "context", "fits": "fits"}, indent="")
    exec("\n".join(code), dict(predictions=predictions, context=context, fits=fits, results=results))
    assert results["metric"] == normalized_rmsep(predictions, context, fits, replicates=3)


def test_replicate_options_preserve_saved_integer_protocols():
    metadata = GroupNormalizedRmsepNode.metadata
    parameter = next(p for p in metadata.parameters if p.name == "replicates")
    assert parameter.param_type == "select"
    assert [option["value"] for option in parameter.options] == [3, 9]
    for count in (3, 9):
        assert metadata.canonicalize_parameters({"replicates": count})["replicates"] == count
    with pytest.raises(ValueError, match="admitted option"):
        metadata.canonicalize_parameters({"replicates": 5})
