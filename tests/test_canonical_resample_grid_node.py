"""preprocess.resample_grid: exact even-grid interpolation with refusal of extrapolation."""

from __future__ import annotations

import numpy as np
import pytest
from scipy.interpolate import PchipInterpolator

import spectra_sherpa.app.services.dag.nodes  # noqa: F401  (registers nodes)
from spectra_sherpa.app.services.dag.nodes.preprocessing.resample_grid_node import (
    _canonical_resample_grid_parameters,
    _resample_grid_dispatch,
    resample_grid_coordinates,
)

UNEVEN = np.array([900.0, 902.9, 906.1, 910.0, 913.2, 918.0])


def test_grid_is_exact_and_inclusive_when_reachable():
    np.testing.assert_allclose(resample_grid_coordinates(1.0, 2.0, 0.25), [1.0, 1.25, 1.5, 1.75, 2.0])
    np.testing.assert_allclose(resample_grid_coordinates(1.0, 2.1, 0.5), [1.0, 1.5, 2.0])


def test_linear_resampling_matches_numpy_interp_on_uneven_axis():
    spectra = np.vstack([2.0 * UNEVEN + 1.0, np.sin(UNEVEN / 50.0)])
    resampled, grid, diagnostics = _resample_grid_dispatch(
        spectra, UNEVEN, start=901.0, stop=918.0, step=2.0, method="linear"
    )
    np.testing.assert_allclose(grid, np.arange(901.0, 918.0 + 1e-9, 2.0))
    np.testing.assert_allclose(resampled[0], 2.0 * grid + 1.0, atol=1e-12)
    np.testing.assert_allclose(resampled[1], np.interp(grid, UNEVEN, spectra[1]))
    assert diagnostics["source_was_uniform"] is False
    assert diagnostics["adds_measured_resolution"] is False


def test_pchip_matches_scipy_and_decreasing_axis_is_handled():
    spectra = np.cos(UNEVEN / 30.0).reshape(1, -1)
    expected_grid = np.arange(902.0, 916.0 + 1e-9, 1.0)
    expected = PchipInterpolator(UNEVEN, spectra[0])(expected_grid)
    resampled, _, _ = _resample_grid_dispatch(spectra, UNEVEN, start=902, stop=916, step=1, method="pchip")
    np.testing.assert_allclose(resampled[0], expected)
    reversed_resampled, _, diagnostics = _resample_grid_dispatch(
        spectra[:, ::-1], UNEVEN[::-1], start=902, stop=916, step=1, method="pchip"
    )
    np.testing.assert_allclose(reversed_resampled[0], expected)
    assert diagnostics["source_direction"] == "decreasing"
    assert diagnostics["output_direction"] == "increasing"


@pytest.mark.parametrize(
    "parameters, message",
    [
        ({"start": 899.0, "stop": 910.0, "step": 1.0, "method": "linear"}, "extrapolation"),
        ({"start": 905.0, "stop": 919.0, "step": 1.0, "method": "linear"}, "extrapolation"),
    ],
)
def test_out_of_range_grid_is_refused(parameters, message):
    with pytest.raises(ValueError, match=message):
        _resample_grid_dispatch(np.ones((1, UNEVEN.size)), UNEVEN, **parameters)


@pytest.mark.parametrize(
    "parameters",
    [
        {"start": 1.0, "stop": 2.0, "step": 0.0, "method": "linear"},
        {"start": 2.0, "stop": 1.0, "step": 0.1, "method": "linear"},
        {"start": 1.0, "stop": 2.0, "step": 0.1, "method": "cubic"},
        {"start": True, "stop": 2.0, "step": 0.1, "method": "linear"},
        {"start": 1.0, "stop": 2.0, "step": float("nan"), "method": "linear"},
        {"start": 1.0, "stop": 2.0, "step": 0.1},
        {"start": 0.0, "stop": 1e9, "step": 1.0, "method": "linear"},
    ],
)
def test_invalid_parameters_are_refused(parameters):
    with pytest.raises(ValueError):
        _canonical_resample_grid_parameters(parameters)


def test_non_finite_and_non_monotonic_inputs_are_refused():
    bad = np.ones((1, UNEVEN.size))
    bad[0, 2] = np.nan
    with pytest.raises(ValueError, match="finite"):
        _resample_grid_dispatch(bad, UNEVEN, start=901, stop=917, step=1, method="linear")
    with pytest.raises(ValueError, match="monotonic"):
        _resample_grid_dispatch(
            np.ones((1, 4)), np.array([1.0, 3.0, 2.0, 4.0]), start=1, stop=4, step=1, method="linear"
        )


def test_dag_resample_then_derivative_runs_on_an_uneven_nm_axis():
    import spectra_sherpa.sdk.data as sd
    from spectra_sherpa.app.lib.axes import SpectralAxis
    from spectra_sherpa.sdk.runtime import execute_operation

    axis = SpectralAxis(values=UNEVEN, units="nm", title="Wavelength", source_set_index=1)
    dataset = sd.from_array(np.vstack([UNEVEN**2, UNEVEN]), feature_axis=axis)
    with pytest.raises(Exception, match="evenly spaced feature axis"):
        execute_operation(
            "preprocess.derivative",
            parameters={"method": "savitzky_golay", "size": 3, "order": 1, "deriv": "1"},
            inputs={"default": dataset},
        )
    resampled = execute_operation(
        "preprocess.resample_grid",
        parameters={"start": 900.0, "stop": 918.0, "step": 1.0, "method": "linear"},
        inputs={"default": dataset},
    ).output()
    assert resampled.feature_axis.units == "nm"
    np.testing.assert_allclose(resampled.feature_axis.values, np.arange(900.0, 918.0 + 1e-9, 1.0))
    derivative = execute_operation(
        "preprocess.derivative",
        parameters={"method": "savitzky_golay", "size": 3, "order": 1, "deriv": "1"},
        inputs={"default": resampled},
    ).output()
    assert derivative.X.shape == (2, 19)
