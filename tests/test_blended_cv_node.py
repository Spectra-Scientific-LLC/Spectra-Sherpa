"""diagnostics.blended_cv: an independent nested loop, leakage checks and refusals."""

from __future__ import annotations

import numpy as np
import pytest
from sklearn.cross_decomposition import PLSRegression
from sklearn.model_selection import StratifiedKFold

import spectra_sherpa.app.services.dag.nodes  # noqa: F401
from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis, SherpaDataset, SpectralAxis, TargetContext
from spectra_sherpa.app.services.dag.node_base import node_registry
from spectra_sherpa.app.services.dag.nodes.data.feature_engineering import merge_features
from spectra_sherpa.app.services.dag.nodes.modeling import blended_cv_node as module

PLS2 = {"family": "pls", "n_components": 2}
PLS1 = {"family": "pls", "n_components": 1}


def _member(model, **changes):
    return {"input": "default", "row_norm": "none", "bin_channels": 1, "band_channels": 0, "model": model, **changes}


def _dataset(X, y=None, *, prefix="s"):
    context = TargetContext(target_name="y", target_names=["y"], target_type="continuous", target_units="g/L")
    return SherpaDataset(
        X=np.asarray(X, dtype=float),
        feature_axis=SpectralAxis(values=np.arange(X.shape[1]) + 1000.0, units="cm-1", quantity="wavenumber"),
        sample_axis=SampleAxis(labels=[f"{prefix}{i}" for i in range(len(X))]),
        units="absorbance",
        **({} if y is None else {"target": y, "target_context": context}),
    )


def _data(n=45, channels=14, seed=5):
    rng = np.random.default_rng(seed)
    scores = rng.normal(size=(n, 3))
    X = scores @ rng.normal(size=(3, channels)) + rng.normal(scale=0.3, size=(n, channels))
    return X, scores @ [1.0, -0.5, 0.3] + rng.normal(scale=0.2, size=n) + 10.0


def _run(X, y, members, **changes):
    parameters = {"members": members, "random_seed": 7, "weight_step": 0.1, **changes}
    return module.blended_cv({"default": _dataset(X, y)}, parameters)


def test_equals_an_independent_nested_loop():
    X, y = _data()
    result = _run(X, y, [_member(PLS1), _member(PLS2)])
    strata = lambda v: np.array([np.sum(v < value) for value in v]) * 5 // len(v)  # noqa: E731

    def predict(train, new, k):
        mean, spread = X[train].mean(0), X[train].std(0)
        model = PLSRegression(k, scale=False).fit((X[train] - mean) / spread, y[train])
        return np.ravel(model.predict((X[new] - mean) / spread))

    expected = np.zeros(len(y))
    outer = StratifiedKFold(5, shuffle=True, random_state=7).split(X, strata(y))
    for fold, (train, test) in enumerate(outer, start=1):
        inner = np.zeros((len(train), 2))
        for a, b in StratifiedKFold(5, shuffle=True, random_state=1007 + fold).split(train, strata(y[train])):
            for k in (1, 2):
                inner[b, k - 1] = predict(train[a], train[b], k)
        errors = [np.sum((y[train] - inner @ [i / 10, 1 - i / 10]) ** 2) for i in range(11)]
        weight = int(np.argmin(errors)) / 10
        assert result["fold_results"][fold - 1]["weights"] == pytest.approx([weight, 1 - weight])
        expected[test] = weight * predict(train, test, 1) + (1 - weight) * predict(train, test, 2)
    np.testing.assert_allclose(result["out_of_fold_predictions"], expected, atol=1e-8)
    assert result["rmse"] == pytest.approx(np.sqrt(np.mean((y - expected) ** 2)))
    assert result["units"] == result["target_units"] == "g/L"
    assert result["evaluation_role"] == "cross_validation"


@pytest.mark.parametrize(
    "model",
    [
        PLS2,
        {"family": "kernel_ridge", "alpha": 0.1, "gamma": 0.05},
        {"family": "linear_svr", "C": 1.0, "epsilon": 0.1},
        {
            "family": "extra_trees",
            "n_estimators": 10,
            "max_depth": None,
            "min_samples_leaf": 2,
            "max_features": 0.6,
        },
        {"family": "random_forest", "n_estimators": 10, "max_depth": 4, "min_samples_leaf": 2, "max_features": 0.5},
    ],
    ids=lambda value: value["family"],
)
def test_held_out_response_never_reaches_its_own_prediction(model):
    X, y = _data()
    members = [_member(model, band_channels=5), _member(PLS1)]
    before = _run(X, y, members, strata=1)
    fold = np.asarray(before["held_out_fold"])
    changed = y.copy()
    changed[fold == 1] += np.linspace(-50.0, 50.0, int((fold == 1).sum()))
    after = _run(X, changed, members, strata=1)
    assert after["held_out_fold"] == before["held_out_fold"]
    same, other = (np.asarray(r["out_of_fold_predictions"]) for r in (before, after))
    np.testing.assert_array_equal(same[fold == 1], other[fold == 1])
    assert not np.allclose(same[fold == 2], other[fold == 2])


def test_row_scaling_binning_and_gaps_by_hand():
    left, right = np.array([[3.0, 4.0, 0.0]]), np.array([[0.0, 12.0]])
    joined = merge_features(_dataset(left), _dataset(right), "sample_labels")
    # Bins of two stay inside each block. The odd third channel is dropped.
    member = _member(PLS1, bin_channels=2, row_norm="l2")
    np.testing.assert_allclose(module._member_matrix(joined, member), [[3.5 / 13, 6.0 / 13]])
    member = _member(PLS1, row_norm="snv")
    np.testing.assert_allclose(module._member_matrix(_dataset(np.array([[1.0, 2.0, 3.0]])), member), [[-1, 0, 1]])


def test_band_is_centred_on_the_strongest_channel_and_stays_inside():
    y = np.arange(20.0)
    X = np.random.default_rng(1).normal(size=(20, 9))
    X[:, 4] = y
    assert module._band(X, y, 3) == (3, 6)
    X[:, 4], X[:, 8] = X[:, 0], y
    assert module._band(X, y, 4) == (5, 9)
    assert module._band(X, y, 0) == (0, 9)


def test_weight_grid():
    np.testing.assert_allclose(module.blend_weights(2, step=0.1, minimum=0.4), [[0.4, 0.6], [0.5, 0.5], [0.6, 0.4]])
    grid = module.blend_weights(3, step=0.5, minimum=0.0)
    assert grid.tolist() == [[0, 0, 1], [0, 0.5, 0.5], [0, 1, 0], [0.5, 0, 0.5], [0.5, 0.5, 0], [1, 0, 0]]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"members": [_member(PLS1)]}, "two or three"),
        ({"members": [_member(PLS1), _member({"family": "pls"})]}, "exactly"),
        ({"members": [_member(PLS1), _member({"family": "lasso"})]}, "family"),
        ({"members": [_member(PLS1), _member(PLS1, input="fourth")]}, "input"),
        ({"members": [_member(PLS1), _member(PLS1, row_norm="max")]}, "row_norm"),
        ({"weight_step": 0.3}, "divide 1"),
        ({"minimum_weight": 0.35}, "multiple"),
        ({"folds": True}, "whole number"),
        ({"repeats": 3}, "does not accept"),
    ],
)
def test_parameters_refuse(changes, message):
    with pytest.raises(ValueError, match=message):
        module.canonical_blended_cv_parameters(
            {"members": [_member(PLS1), _member(PLS2)], "weight_step": 0.1, **changes}
        )


def test_inputs_refuse():
    X, y = _data()
    second = [_member(PLS1), _member(PLS2, input="second")]
    parameters = {"members": second, "weight_step": 0.1}
    good = _dataset(X, y)
    for inputs, message in (
        ({"default": good}, "unconnected"),
        ({"default": good, "second": _dataset(X, prefix="t")}, "same labelled samples"),
        ({"default": good, "second": _dataset(X, y + 1.0)}, "different response"),
        ({"default": _dataset(X), "second": good}, "finite continuous response"),
        ({"default": _dataset(X[:20], y[:20]), "second": _dataset(X[:20])}, "too few"),
    ):
        with pytest.raises(ValueError, match=message):
            module.blended_cv(inputs, parameters)
    with pytest.raises(ValueError, match="not used"):
        module.blended_cv({"default": good, "second": good}, {"members": [_member(PLS1), _member(PLS2)]})


@pytest.mark.asyncio
async def test_node_and_generated_python_agree():
    X, y = _data()
    parameters = {"members": [_member(PLS1), _member(PLS2, input="second")], "weight_step": 0.1}
    node = node_registry.create_node("diagnostics.blended_cv", "blend", parameters)
    data = {"first": _dataset(X, y), "other": _dataset(X**2)}
    direct = (await node.execute(default=data["first"], second=data["other"])).outputs
    scope = {"results": {}, **data}
    exec("\n".join(node.generate_python({"default": "first", "second": "other"}, indent="")), scope)  # noqa: S102
    assert scope["results"]["blend"]["default"] == direct["default"]
    np.testing.assert_array_equal(scope["results"]["blend"]["predictions"], direct["predictions"])
    assert direct["predictions"].shape == (45, 1)


def test_repeated_specimens_and_attached_groups_refuse():
    X, y = _data()
    members = {"members": [_member(PLS1), _member(PLS2)]}
    repeated = _dataset(X, y)
    repeated.sample_axis = SampleAxis(
        labels=[f"s{i}" for i in range(len(y))],
        sample_table={"specimen_id": [f"m{i // 3}" for i in range(len(y))]},
    )
    with pytest.raises(ValueError, match="'specimen_id' together"):
        module.blended_cv({"default": repeated}, members)
    grouped = _dataset(X, y)
    grouped.meta["supervision_binding"] = {"group_column": "batch"}
    with pytest.raises(ValueError, match="'batch' together"):
        module.blended_cv({"default": grouped}, members)


@pytest.mark.asyncio
async def test_preprocessing_fitted_on_every_row_refuses_also_inside_a_merge():
    X, y = _data()
    members = {"members": [_member(PLS1), _member(PLS2)]}
    source = _dataset(X, y)

    async def through(node_type, parameters):
        node = node_registry.create_node(node_type, "step", parameters)
        return (await node.execute(input_data=source)).outputs["default"]

    scaled, normalized = await through("preprocess.scale", {}), await through("preprocess.normalize", {"method": "snv"})
    assert module.blended_cv({"default": normalized}, members)["n_samples"] == len(y)
    assert module.blended_cv({"default": merge_features(source, normalized, "sample_labels")}, members)["rmse"] > 0
    merged = merge_features(source, scaled, "sample_labels")
    for dataset in (scaled, merged):
        with pytest.raises(ValueError, match="preprocess.scale"):
            module.blended_cv({"default": dataset}, members)
    with pytest.raises(ValueError, match="at most two inputs"):
        module.blended_cv({"default": merge_features(source, merged, "sample_labels")}, members)


def test_constant_training_response_refuses():
    X, _ = _data(n=30)
    y = np.zeros(30)
    y[3] = 1.0
    with pytest.raises(ValueError, match="one response value only"):
        _run(X, y, [_member(PLS1), _member(PLS2)], strata=1)


def test_unit_of_one_response_among_several_is_reported():
    X, y = _data()
    data = _dataset(X, y)
    data.target_context = TargetContext(
        target_name="y", target_names=["y", "z"], target_type="continuous", target_units_by_name={"y": "°C"}
    )
    result = module.blended_cv({"default": data}, {"members": [_member(PLS1), _member(PLS2)]})
    assert result["units"] == result["target_units"] == "°C"
