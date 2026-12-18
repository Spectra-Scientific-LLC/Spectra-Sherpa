"""Endpoint anchors are measured coordinates, independent for each spectrum."""

import numpy as np
import pytest

from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset, SpectralAxis
from spectra_sherpa.app.services.dag.node_base import node_registry


@pytest.mark.asyncio
@pytest.mark.parametrize("direction", [1, -1])
async def test_endpoint_irregular_axis_and_export(direction):
    x = np.array([200.0, 201.0, 204.0, 210.0])[::direction]
    peaks = np.array([[0.0, -1.0, 2.0, 0.0], [0.0, 3.0, 1.0, 0.0]])[:, ::direction]
    raw = peaks + np.stack([2 * x + 3, 1 - x])
    source = SherpaDataset(X=raw.copy(), feature_axis=SpectralAxis(values=x), target=np.array([2.0, 4.0]))
    node = node_registry.create_node("baseline.endpoint", "line", {})
    live = await node.run(source)
    assert live.diagnostics["first_coordinate"] == x[0]
    assert live.diagnostics["last_coordinate"] == x[-1]
    results = {}
    exec("\n".join(node.generate_python({"default": "source"}, indent="")), {"results": results, "source": source})
    for corrected in (live.outputs["default"], results["line"]):
        np.testing.assert_allclose(corrected.X, peaks, atol=1e-12)
        np.testing.assert_array_equal(corrected.feature_axis.values, x)
        np.testing.assert_array_equal(corrected.target, source.target)
    np.testing.assert_array_equal(source.X, raw)


@pytest.mark.asyncio
@pytest.mark.parametrize("axis", [[1, 2], [1, 2, 2], [1, 3, 2]])
async def test_refuse_ambiguous_axis(axis):
    node = node_registry.create_node("baseline.endpoint", "line", {})
    with pytest.raises(ValueError, match="spectral coordinates"):
        await node.run(SherpaDataset(X=np.ones((2, len(axis))), feature_axis=SpectralAxis(values=np.array(axis))))
