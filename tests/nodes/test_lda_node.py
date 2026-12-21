"""classification.lda and classification.apply_lda, including independent decision and artifact checks."""

import asyncio
import json

import numpy as np
import pytest
from scipy.special import softmax
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis

from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset, SpectralAxis
from spectra_sherpa.app.services.dag import node_registry
from spectra_sherpa.app.services.dag.nodes.classification.lda_node import LDANode, apply_lda_fitted_state


def data(p=3, count=3):
    rng = np.random.default_rng(1729)
    y = np.repeat(["alpha", "beta", "gamma"][:count], [8, 9, 11][:count])
    x = rng.normal(size=(len(y), p))
    x[:, 0] += np.unique(y, return_inverse=True)[1]
    return x, y, rng.normal(size=(7, p))


def run(x, y, **params):
    return asyncio.run(LDANode("train", params).execute(x, y))


@pytest.mark.parametrize("count", [2, 3])
@pytest.mark.parametrize("priors", ["empirical", "equal"])
def test_pooled_gaussian_oracle_and_export(count, priors):
    x, y, new = data(count=count)
    classes, counts = np.unique(y, return_counts=True)
    means = np.array([x[y == c].mean(0) for c in classes])
    residual = np.vstack([x[y == c] - mu for c, mu in zip(classes, means)])
    covariance = residual.T @ residual / (len(x) - count)
    weights = np.linalg.solve(covariance, means.T)
    prior = counts / len(y) if priors == "empirical" else np.full(count, 1 / count)
    logits = new @ weights - 0.5 * np.sum(means * weights.T, axis=1) + np.log(prior)
    train = node_registry.create_node("classification.lda", "train", {"priors": priors})
    apply = node_registry.create_node("classification.apply_lda", "apply", {})
    out = asyncio.run(train.execute(x, y))
    state = json.loads(json.dumps(out.outputs["fitted_state"], allow_nan=False))
    result = asyncio.run(apply.execute(default=new, fitted_state=state))
    np.testing.assert_allclose(result.outputs["y_prob"], softmax(logits, axis=1), atol=1e-12)
    assert result.outputs["y_pred"] == classes[logits.argmax(1)].tolist()
    assert result.diagnostics["classes"] == classes.tolist()
    assert out.outputs["default"].shape == (len(y), count - 1)
    assert out.diagnostics["scope"] == "Training results only"
    assert out.diagnostics["evidence_scope"] == "calibration_fit_diagnostics_not_validation_evidence"
    assert out.outputs["fitted_state"]["score_basis"] is None
    assert out.outputs["_model_artifact"]["metadata"]["model_type"] == "lda"
    code = train.generate_python({"X": "X", "y": "y"}, indent="")
    code += apply.generate_python({"default": "new", "fitted_state": "results['train']['fitted_state']"}, indent="")
    ns = {"X": x, "y": y, "new": new, "results": {}}
    exec("\n".join(code), ns)
    assert ns["results"]["apply"] == result.outputs


def test_wide_spectra_fold_state_without_refitting(monkeypatch):
    x, y, new = data(70)
    expected = LinearDiscriminantAnalysis().fit(x, y).predict_proba(new)
    out = run(x, y)
    assert out.diagnostics["within_class_rank"] == len(x) - 3 and out.diagnostics["warning"]
    node = LDANode("fit")
    state = node.fit_fitted_state(x, y)
    monkeypatch.setattr(LinearDiscriminantAnalysis, "fit", lambda *args: pytest.fail("refit"))
    np.testing.assert_allclose(node.apply_fitted_state(new, state), expected, atol=1e-12)
    assert list(node.predict_fitted_labels(new, state)) == np.unique(y)[expected.argmax(1)].tolist()


def test_axis_and_signal_identity_are_enforced():
    x, y, new = data()

    def dataset(values, shift=0, units="absorbance"):
        return SherpaDataset(
            X=values, feature_axis=SpectralAxis(values=np.arange(3.0) + 400 + shift, units="nm"), units=units
        )

    state = run(dataset(x), y).outputs["fitted_state"]
    apply_lda_fitted_state(dataset(new), state)
    for bad in (dataset(new, 1), dataset(new, units="counts"), new):
        with pytest.raises(ValueError):
            apply_lda_fitted_state(bad, state)


@pytest.mark.parametrize("case", ["serializer", "extra", "class", "prior", "nonfinite", "size", "wrong_type"])
def test_malformed_state(case):
    x, y, new = data()
    state = run(x, y).outputs["fitted_state"]
    if case == "serializer":
        state["serializer"] = "foreign"
    if case == "extra":
        state["arrays"]["unexpected"] = []
    if case == "class":
        state["metadata"]["classes"].reverse()
    if case == "prior":
        state["arrays"]["priors"][0] = 0
    if case == "nonfinite":
        state["arrays"]["coefficients"][0][0] = np.inf
    if case == "size":
        state["arrays"]["intercepts"].pop()
    if case == "wrong_type":
        state["arrays"]["coefficients"] = [["bad"]]
    with pytest.raises(ValueError):
        apply_lda_fitted_state(new, state)


@pytest.mark.parametrize("params", [{"tol": 0}, {"tol": True}, {"tol": float("nan")}, {"priors": "auto"}, {"other": 1}])
def test_bad_parameters(params):
    x, y, _ = data()
    with pytest.raises(ValueError):
        run(x, y, **params)


def test_invalid_training_data():
    x, y, _ = data()
    for a, b in [(x, y[:-1]), (x, np.repeat("A", len(x))), (x[:9], y[:9]), (x * 0, y), (np.full_like(x, np.nan), y)]:
        with pytest.raises(ValueError):
            run(a, b)


def test_disjoint_held_out_classification():
    x, y, _ = data(p=70)
    test = np.arange(len(y)) % 3 == 0
    fit = run(x[~test], y[~test])
    state = json.loads(json.dumps(fit.outputs["fitted_state"]))
    apply = node_registry.create_node("classification.apply_lda", "apply", {})
    preds = asyncio.run(apply.execute(default=x[test], fitted_state=state)).outputs["y_pred"]
    evaluator = node_registry.create_node("diagnostics.classification_evaluator", "evaluate", {})
    metrics = asyncio.run(evaluator.execute(input_data=preds, y_true=y[test])).outputs["default"]
    expected = LinearDiscriminantAnalysis().fit(x[~test], y[~test]).predict(x[test])
    np.testing.assert_array_equal(preds, expected)
    assert metrics["accuracy"] == pytest.approx(np.mean(expected == y[test]))
    assert np.sum(metrics["confusion_matrix"]) == test.sum()


def _spectra(x):
    return SherpaDataset(
        X=x, feature_axis=SpectralAxis(values=np.arange(x.shape[1]) + 1000.0, units="cm^-1"), units="absorbance"
    )


def _saved(result):
    return json.loads(json.dumps(result.outputs["fitted_state"], allow_nan=False))


def _plsda(x, y, *, scale=False):
    node = node_registry.create_node("classification.plsda", "pls", {"n_components": 3, "scale": scale})
    return asyncio.run(node.execute(_spectra(x), y))


def _project(fit, x):
    node = node_registry.create_node("classification.apply_plsda", "project", {})
    return asyncio.run(node.execute(default=_spectra(x), fitted_state=_saved(fit))).outputs["X_scores"]


def test_lda_on_pls_scores_is_bound_to_the_exact_projection():
    from spectra_sherpa.app.services.dag.nodes.classification import score_basis

    x, y, new = data(p=40)
    new = np.vstack([new, new])
    fit = _plsda(x, y)
    training = _project(fit, x)
    # Applying the fitted projection to its own training spectra reproduces the training scores.
    np.testing.assert_allclose(training.X, fit.outputs["X_scores"].X, atol=1e-10)
    trained = run(training, y)
    state = _saved(trained)
    recorded = state["score_basis"]
    assert isinstance(recorded, str) and len(recorded) == 64
    assert trained.outputs["_model_artifact"]["metadata"]["score_basis"] == recorded
    labels, probabilities = apply_lda_fitted_state(_project(fit, x), state)
    assert labels.tolist() == trained.outputs["predictions"]
    np.testing.assert_allclose(probabilities, trained.outputs["class_probabilities"], atol=1e-12)
    apply_lda_fitted_state(_project(fit, new), state)

    # Same LV names and units, different coordinate systems: refused, not silently re-predicted.
    scaled = _plsda(x, y, scale=True)
    retrained = _plsda(x[1:], y[1:])
    for other in (scaled, retrained):
        with pytest.raises(ValueError, match="different PLS-DA projection"):
            apply_lda_fitted_state(_project(other, new), state)
    # Spectra-trained models already refuse score axes before the projection check.
    with pytest.raises(ValueError, match="differs from fitted input authority"):
        apply_lda_fitted_state(_project(fit, new), _saved(run(_spectra(x[:, :3]), y)))
    tampered = {**state, "score_basis": "0" * 63}
    with pytest.raises(ValueError, match="malformed"):
        apply_lda_fitted_state(_project(fit, new), tampered)
    assert score_basis.score_basis(_project(fit, new)) == recorded != score_basis.score_basis(_project(scaled, new))


def test_lda_on_unidentified_training_scores_fits_but_cannot_be_applied():
    x, y, new = data(p=40)
    fit = _plsda(x, y)
    trained = run(fit.outputs["X_scores"], y)
    assert trained.outputs["fitted_state"]["score_basis"] == "unverified_training_scores"
    assert "cannot be applied" in trained.diagnostics["warning"]
    with pytest.raises(ValueError, match="do not identify their projection"):
        apply_lda_fitted_state(_project(fit, np.vstack([new, new])), _saved(trained))


def test_projection_identity_rules():
    from spectra_sherpa.app.services.dag.nodes.classification import score_basis

    digest = "a" * 64
    score_basis.require_matching_basis(None, None)
    score_basis.require_matching_basis(digest, digest)
    with pytest.raises(ValueError, match="not trained on PLS-DA scores"):
        score_basis.require_matching_basis(None, digest)
    with pytest.raises(ValueError, match="different PLS-DA projection"):
        score_basis.require_matching_basis(digest, None)
    with pytest.raises(ValueError, match="do not identify"):
        score_basis.require_matching_basis(score_basis.UNVERIFIED, score_basis.UNVERIFIED)
