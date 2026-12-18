"""diagnostics.calibration_cv: fold designs, fold-local preprocessing, LV selection."""

from __future__ import annotations

import asyncio

import numpy as np
import pytest
from sklearn.cross_decomposition import PLSRegression

import spectra_sherpa.app.services.dag.nodes  # noqa: F401
import spectra_sherpa.sdk.data as sd
from spectra_sherpa.app.lib.axes import SpectralAxis
from spectra_sherpa.app.services.dag.nodes.modeling.calibration_cv_node import (
    calibration_cv,
    canonical_calibration_cv_parameters,
    fold_plan,
)
from spectra_sherpa.app.types import type_registry


@pytest.fixture(autouse=True)
def loaded_types():
    from pathlib import Path

    if not type_registry.is_loaded:
        type_registry.load(Path(__file__).resolve().parents[1] / "src" / "spectra_sherpa" / "app" / "types")


def _dataset(n=40, p=30, seed=0):
    rng = np.random.default_rng(seed)
    concentration = rng.uniform(0, 10, n)
    pure = np.exp(-((np.arange(p) - 12) ** 2) / 8.0)
    scatter = rng.uniform(0.8, 1.2, n)[:, None]
    offset = rng.uniform(-0.2, 0.2, n)[:, None]
    X = scatter * (1.0 + concentration[:, None] * pure) + offset + rng.normal(0, 0.01, (n, p))
    axis = SpectralAxis(values=np.arange(p, dtype=float) + 1000.0, units="nm", title="Wavelength", source_set_index=1)
    return (
        sd.from_array(X, feature_axis=axis, samples=[f"s{i}" for i in range(n)], y=concentration, y_name="c"),
        X,
        concentration,
    )


def _run(dataset, **parameters):
    return asyncio.run(calibration_cv(dataset, **parameters))


def test_contiguous_curve_matches_independent_sklearn_pls():
    dataset, X, y = _dataset()
    result = _run(dataset, cv_method="contiguous", folds=5, max_components=4, selection_rule="minimum")
    expected = []
    for lv in range(1, 5):
        predictions = np.zeros_like(y)
        for train, test in fold_plan(len(y), method="contiguous", folds=5):
            model = PLSRegression(n_components=lv, scale=False).fit(X[train], y[train])
            predictions[test] = model.predict(X[test]).ravel()
        expected.append(np.sqrt(np.mean((predictions - y) ** 2)))
    np.testing.assert_allclose([row["rmsecv"] for row in result["curve"]], expected, rtol=1e-8)


def test_actual_held_out_folds_follow_prediction_order(monkeypatch):
    from spectra_sherpa.app.services.dag.nodes.modeling import calibration_cv_node as module

    dataset, _, _ = _dataset(n=11)
    original = module.iter_fold_plan
    # Nonstandard iteration order distinguishes execution evidence from a later reconstruction.
    monkeypatch.setattr(module, "iter_fold_plan", lambda *a, **kw: reversed(list(original(*a, **kw))))
    result = _run(dataset, cv_method="venetian", folds=3, max_components=2)
    assert result["held_out_fold"] == [3, 2, 1, 3, 2, 1, 3, 2, 1, 3, 2]
    repeated = _run(dataset, cv_method="random", folds=3, repeats=2, max_components=2)
    assert "held_out_fold" not in repeated


def test_fold_designs():
    venetian = fold_plan(10, method="venetian", folds=3)
    assert [test.tolist() for _, test in venetian] == [[0, 3, 6, 9], [1, 4, 7], [2, 5, 8]]
    contiguous = fold_plan(10, method="contiguous", folds=2)
    assert [test.tolist() for _, test in contiguous] == [[0, 1, 2, 3, 4], [5, 6, 7, 8, 9]]
    assert len(fold_plan(7, method="leave_one_out", folds=2)) == 7
    groups = np.array(list("aabbccdd"))
    for train, test in fold_plan(8, method="group", folds=4, groups=groups):
        assert set(groups[train]).isdisjoint(set(groups[test]))
    first = fold_plan(20, method="random", folds=4, repeat=0, random_seed=1)
    second = fold_plan(20, method="random", folds=4, repeat=1, random_seed=1)
    assert [t.tolist() for _, t in first] != [t.tolist() for _, t in second]


def test_msc_is_fitted_on_training_rows_only():
    dataset, X, y = _dataset()
    msc = [{"node_type": "preprocess.msc", "parameters": {"reference_method": "mean"}}]
    base = _run(
        dataset,
        preprocessing=msc,
        cv_method="contiguous",
        folds=4,
        max_components=3,
        selection_rule="fixed",
        n_components=2,
    )
    # Make the held-out block of fold 1 wildly different: if its spectra leaked into the
    # MSC reference, the predictions for every other fold would change.
    perturbed_X = X.copy()
    perturbed_X[:10] *= 50.0
    perturbed = sd.from_array(
        perturbed_X, feature_axis=dataset.feature_axis, samples=[f"s{i}" for i in range(len(y))], y=y, y_name="c"
    )
    other = _run(
        perturbed,
        preprocessing=msc,
        cv_method="contiguous",
        folds=4,
        max_components=3,
        selection_rule="fixed",
        n_components=2,
    )
    first = np.asarray(base["out_of_fold_predictions"])
    second = np.asarray(other["out_of_fold_predictions"])
    # MSC removes a per-spectrum multiplicative factor, so rows 0..9 scaled by 50 are corrected back
    # to the same spectra -- provided the MSC reference comes only from the training rows 10..39.
    # If the held-out rows leaked into the reference, these predictions would move.
    np.testing.assert_allclose(first[:10], second[:10], rtol=1e-6, atol=1e-8)
    # Without fold-local refitting (whole-population MSC upstream), the same perturbation does move them.
    leaky_base = _run(
        _msc_upstream(dataset),
        cv_method="contiguous",
        folds=4,
        max_components=3,
        selection_rule="fixed",
        n_components=2,
    )
    leaky_other = _run(
        _msc_upstream(perturbed),
        cv_method="contiguous",
        folds=4,
        max_components=3,
        selection_rule="fixed",
        n_components=2,
    )
    assert not np.allclose(leaky_base["out_of_fold_predictions"][:10], leaky_other["out_of_fold_predictions"][:10])
    assert base["preprocessing_scope"] == "every step refitted on the training rows of each fold"


def _msc_upstream(dataset):
    from spectra_sherpa.sdk.runtime import execute_operation

    return execute_operation(
        "preprocess.msc", parameters={"reference_method": "mean"}, inputs={"default": dataset}
    ).output()


def test_selection_rules_and_repeats():
    dataset, _, _ = _dataset()
    fixed = _run(dataset, max_components=5, selection_rule="fixed", n_components=3)
    assert fixed["selected_components"] == 3
    repeated = _run(
        dataset, cv_method="random", folds=5, repeats=4, random_seed=3, max_components=4, selection_rule="minimum"
    )
    assert repeated["repeats"] == 4
    assert all(row["rmsecv_repeat_sd"] is not None for row in repeated["curve"])
    loo = _run(dataset, cv_method="leave_one_out", max_components=3, selection_rule="one_standard_error")
    assert loo["folds"] == 40


@pytest.mark.parametrize(
    "parameters, message",
    [
        ({"cv_method": "bootstrap"}, "cv_method"),
        ({"repeats": 3}, "repeats"),
        ({"cv_method": "group"}, "group_column"),
        ({"preprocessing": [{"node_type": "model.fitted_pls", "parameters": {}}]}, "not admitted"),
        ({"selection_rule": "fixed", "n_components": 12, "max_components": 5}, "exceed"),
        ({"unknown": 1}, "does not accept"),
    ],
)
def test_parameter_refusals(parameters, message):
    with pytest.raises(ValueError, match=message):
        canonical_calibration_cv_parameters(parameters)


def test_work_limit_is_explicit():
    dataset, _, _ = _dataset()
    with pytest.raises(ValueError, match="work_limit"):
        _run(dataset, max_components=5, work_limit=10)


def test_group_column_is_optional_unless_group_cv_is_chosen():
    """Editors validate declared-required parameters even when hidden; only group CV needs a column."""
    from spectra_sherpa.app.services.dag.nodes.modeling import calibration_cv_node as module

    spec = next(
        parameter for parameter in module.CalibrationCVNode.metadata.parameters if parameter.name == "group_column"
    )
    assert spec.required is False
    assert spec.visible_when == {"cv_method": ["group"]}


def test_runs_in_a_fresh_worker_process_without_a_preloaded_type_registry():
    """Execution workers are spawned without the server's type registry; fold-local steps must still run."""
    import os
    import subprocess
    import sys
    import textwrap
    from pathlib import Path

    script = textwrap.dedent("""
        import asyncio
        import numpy as np
        import spectra_sherpa.app.services.dag.nodes  # noqa: F401
        import spectra_sherpa.sdk.data as sd
        from spectra_sherpa.app.lib.axes import SpectralAxis
        from spectra_sherpa.app.types import type_registry
        from spectra_sherpa.app.services.dag.nodes.modeling.calibration_cv_node import calibration_cv

        assert not type_registry.is_loaded
        rng = np.random.default_rng(0)
        c = rng.uniform(0, 10, 30)
        X = 1.0 + c[:, None] * np.exp(-((np.arange(20) - 8) ** 2) / 6.0) + rng.normal(0, 0.01, (30, 20))
        axis = SpectralAxis(
            values=np.arange(20, dtype=float) + 1000.0, units="nm", title="Wavelength", source_set_index=1
        )
        data = sd.from_array(X, feature_axis=axis, samples=[f"s{i}" for i in range(30)], y=c, y_name="c")
        result = asyncio.run(calibration_cv(
            data, preprocessing=[{"node_type": "preprocess.msc", "parameters": {}}],
            cv_method="venetian", folds=5, max_components=3, selection_rule="fixed", n_components=1,
        ))
        print(result["selected"]["components"])
        """)
    src = Path(__file__).resolve().parents[1] / "src"
    # Winsock needs SystemRoot to load its providers when asyncio starts.
    env = {"PYTHONPATH": str(src), "PATH": ""}
    if sys.platform == "win32":
        env["SystemRoot"] = os.environ["SystemRoot"]
    completed = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        env=env,
        timeout=300,
    )
    assert completed.returncode == 0, completed.stderr[-2000:]
    assert completed.stdout.strip().splitlines()[-1] == "1"


def test_leave_one_out_work_is_bounded_by_its_real_fold_count_before_any_fold_is_built(monkeypatch):
    from spectra_sherpa.app.services.dag.nodes.modeling import calibration_cv_node as module

    dataset, _, _ = _dataset(n=40, p=30)
    built = []
    real = module.iter_fold_plan
    monkeypatch.setattr(module, "iter_fold_plan", lambda *a, **k: built.append(1) or real(*a, **k))
    # 40 samples x 30 features x 5 LVs x 5 folds = 30,000 would pass; leave-one-out is 40 folds = 240,000.
    with pytest.raises(ValueError, match="work estimate 240,000 exceeds work_limit 100,000"):
        _run(dataset, cv_method="leave_one_out", folds=5, max_components=5, work_limit=100_000)
    assert built == []
    assert module.effective_fold_count(40, method="leave_one_out", folds=5) == 40
    assert module.effective_fold_count(40, method="venetian", folds=5) == 5


def test_leave_one_out_partitions_are_yielded_one_at_a_time():
    from spectra_sherpa.app.services.dag.nodes.modeling.calibration_cv_node import iter_fold_plan

    plan = iter_fold_plan(5, method="leave_one_out", folds=2)
    train, test = next(plan)
    assert test.tolist() == [0] and train.tolist() == [1, 2, 3, 4]
    assert [held.tolist() for _, held in plan] == [[1], [2], [3], [4]]


def test_fixed_selection_refuses_more_components_than_a_training_fold_supports():
    dataset, _, _ = _dataset(n=8, p=30)
    # Contiguous 4-fold CV on 8 rows trains on 6 rows: at most 5 latent variables.
    with pytest.raises(ValueError, match="requests 6 latent variables.*supports at most 5"):
        _run(dataset, cv_method="contiguous", folds=4, max_components=6, selection_rule="fixed", n_components=6)
    result = _run(dataset, cv_method="contiguous", folds=4, max_components=6, selection_rule="fixed", n_components=5)
    assert result["selected_components"] == 5


def test_a_q2_of_exactly_zero_is_reported_not_dropped(monkeypatch):
    from spectra_sherpa.app.services.dag.nodes.modeling import calibration_cv_node as module

    reference = np.array([1.0, 2.0, 3.0, 4.0])
    assert module._q2(reference, np.full(4, reference.mean())) == 0.0
    assert module._q2(np.full(4, 2.0), np.full(4, 2.0)) is None
    dataset, _, _ = _dataset()
    monkeypatch.setattr(module, "_q2", lambda reference, predicted: 0.0)
    zero = _run(dataset, max_components=3, repeats=2, cv_method="random")
    assert [row["q2"] for row in zero["curve"]] == [0.0, 0.0, 0.0]
    monkeypatch.setattr(module, "_q2", lambda reference, predicted: None)
    undefined = _run(dataset, max_components=3)
    assert [row["q2"] for row in undefined["curve"]] == [None, None, None]


def test_excluded_samples_and_non_finite_spectra_are_refused():
    dataset, _, _ = _dataset()
    axis = dataset.sample_axis.model_copy(deep=True)
    axis.include_mask = np.array([i != 3 for i in range(dataset.n_samples)])
    dataset.sample_axis = axis
    with pytest.raises(ValueError, match="excluded samples"):
        _run(dataset, max_components=3)
    dataset, X, y = _dataset()
    X = X.copy()
    X[2, 5] = np.nan
    axis = SpectralAxis(
        values=np.arange(X.shape[1], dtype=float) + 1000.0, units="nm", title="Wavelength", source_set_index=1
    )
    broken = sd.from_array(X, feature_axis=axis, samples=[f"s{i}" for i in range(len(y))], y=y, y_name="c")
    with pytest.raises(ValueError, match="spectra must be finite"):
        _run(broken, max_components=3)


def test_work_bound_counts_the_resampled_width_before_any_fold(monkeypatch):
    from spectra_sherpa.app.services.dag.nodes.modeling import calibration_cv_node as module

    dataset, _, _ = _dataset(n=40, p=30)
    monkeypatch.setattr(module, "iter_fold_plan", lambda *a, **k: pytest.fail("no fold may be built"))
    resample = {
        "node_type": "preprocess.resample_grid",
        "parameters": {"start": 1000.0, "stop": 1029.0, "step": 0.01, "method": "linear"},
    }
    # 30 input features, but the grid has 2,901 points: 40 x 2901 x 3 LVs x 5 folds = 1,740,600.
    with pytest.raises(ValueError, match="work estimate 1,740,600 exceeds"):
        _run(dataset, preprocessing=[resample], max_components=3, work_limit=1_000_000)
    assert module._feature_bound(30, [resample]) == 2901
    assert module._feature_bound(30, [{"node_type": "preprocess.normalize", "parameters": {}}]) == 30


def test_random_repeats_stay_inside_the_numpy_seed_range():
    from spectra_sherpa.app.services.dag.nodes.modeling.calibration_cv_node import _repeat_seed

    assert _repeat_seed(4_294_967_295, 0) == 4_294_967_295
    assert _repeat_seed(4_294_967_295, 1) == 0
    dataset, _, _ = _dataset()
    result = _run(dataset, cv_method="random", repeats=2, random_seed=4_294_967_295, folds=4, max_components=3)
    assert result["repeats"] == 2


@pytest.mark.parametrize("missing", [None, "", "  ", np.nan, np.inf, -np.inf, "NaN", "None"])
def test_group_cv_rejects_missing_id_before_coercion(missing):
    data, _, _ = _dataset()
    data.sample_axis = data.sample_axis.model_copy(
        update={"sample_table": {"batch": [missing] + [i // 4 for i in range(39)]}}
    )
    with pytest.raises(ValueError, match="group identity"):
        _run(data, cv_method="group", group_column="batch", folds=4, max_components=2)


def test_group_cv_accepts_valid_numeric_groups_including_zero():
    data, _, _ = _dataset()
    data.sample_axis = data.sample_axis.model_copy(update={"sample_table": {"batch": [i // 4 for i in range(40)]}})
    result = _run(data, cv_method="group", group_column="batch", folds=4, max_components=2)
    assert len(result["curve"]) == 2


@pytest.mark.parametrize("ids", [[1, 1.0, 2, 2.0], [0.0, -0.0, 1.0, 1.0]])
def test_group_cv_preserves_numeric_equality(ids):
    groups = np.array(ids, dtype=object)
    with pytest.raises(ValueError, match="distinct groups"):
        fold_plan(4, method="group", folds=4, groups=groups)
    for train, test in fold_plan(4, method="group", folds=2, groups=groups):
        assert set(groups[train]).isdisjoint(groups[test])
    data, _, _ = _dataset()
    data.sample_axis = data.sample_axis.model_copy(update={"sample_table": {"batch": ids * 10}})
    with pytest.raises(ValueError, match="distinct groups"):
        _run(data, cv_method="group", group_column="batch", folds=4, max_components=2)


def test_group_cv_refuses_mixed_text_and_numeric_identity():
    with pytest.raises(ValueError, match="text and numeric"):
        fold_plan(4, method="group", folds=2, groups=np.array(["1", 1, "2", 2], dtype=object))


def test_large_group_ids_keep_distinct_integer_precision():
    ids = np.array([2**53, 2**53 + 1, 2**53, 2**53 + 1], dtype=object)
    for train, test in fold_plan(4, method="group", folds=2, groups=ids):
        assert set(ids[train]).isdisjoint(ids[test])
