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
    out = asyncio.run(train.execute(_spectra(x), y))
    state = json.loads(json.dumps(out.outputs["fitted_state"], allow_nan=False))
    result = asyncio.run(apply.execute(default=_spectra(new), fitted_state=state))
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
    ns = {"X": _spectra(x), "y": y, "new": _spectra(new), "results": {}}
    exec("\n".join(code), ns)
    assert ns["results"]["apply"] == result.outputs


def test_wide_spectra_fold_state_without_refitting(monkeypatch):
    x, y, new = data(70)
    # Independent pooled Gaussian calculation on the resolved within-class subspace.
    classes, counts = np.unique(y, return_counts=True)
    means = np.array([x[y == c].mean(0) for c in classes])
    residual = np.vstack([x[y == c] - mu for c, mu in zip(classes, means)])
    std = residual.std(0)
    standardized = residual / std
    covariance = standardized.T @ standardized / (len(y) - len(classes))
    weights = np.linalg.pinv(covariance) @ (means / std).T
    logits = (new / std) @ weights - 0.5 * np.sum((means / std) * weights.T, axis=1) + np.log(counts / len(y))
    expected = np.exp(logits - logits.max(axis=1, keepdims=True))
    expected /= expected.sum(axis=1, keepdims=True)
    out = run(_spectra(x), y)
    assert out.diagnostics["within_class_rank"] == len(x) - 3 and out.diagnostics["warning"]
    node = LDANode("fit")
    state = node.fit_fitted_state(_spectra(x), y)
    monkeypatch.setattr(LinearDiscriminantAnalysis, "fit", lambda *args: pytest.fail("refit"))
    np.testing.assert_allclose(node.apply_fitted_state(_spectra(new), state), expected, atol=1e-12)
    assert list(node.predict_fitted_labels(_spectra(new), state)) == np.unique(y)[expected.argmax(1)].tolist()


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
    fit = run(_spectra(x[~test]), y[~test])
    state = json.loads(json.dumps(fit.outputs["fitted_state"]))
    apply = node_registry.create_node("classification.apply_lda", "apply", {})
    preds = asyncio.run(apply.execute(default=_spectra(x[test]), fitted_state=state)).outputs["y_pred"]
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
    from spectra_sherpa.app.services.dag.nodes.modeling import score_basis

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
        with pytest.raises(ValueError, match="different PLS projection"):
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
    from spectra_sherpa.app.services.dag.nodes.modeling import score_basis

    digest = "a" * 64
    score_basis.require_matching_basis(None, None)
    score_basis.require_matching_basis(digest, digest)
    with pytest.raises(ValueError, match="not trained on PLS scores"):
        score_basis.require_matching_basis(None, digest)
    with pytest.raises(ValueError, match="different PLS projection"):
        score_basis.require_matching_basis(digest, None)
    with pytest.raises(ValueError, match="do not identify"):
        score_basis.require_matching_basis(score_basis.UNVERIFIED, score_basis.UNVERIFIED)


def test_lda_trained_without_a_feature_axis_fits_but_is_never_applied():
    x, y, new = data()
    trained = run(x, y)
    assert "cannot be applied" in trained.diagnostics["warning"]
    with pytest.raises(ValueError, match="without a feature axis"):
        apply_lda_fitted_state(new, trained.outputs["fitted_state"])


def test_lda_on_pls_regression_scores_is_bound_to_the_exact_projection():
    from spectra_sherpa.app.services.dag.nodes.modeling.apply_fitted_pls_node import ApplyFittedPLSV2Node
    from spectra_sherpa.app.services.dag.nodes.modeling.fitted_pls_node import FittedPLSV2Node

    x, y, new = data(p=40)
    response = np.unique(y, return_inverse=True)[1] + np.random.default_rng(3).normal(0, 0.1, len(y))

    def pls(rows, **settings):
        training = _spectra(x[rows])
        training.target = response[rows]
        node = FittedPLSV2Node("pls", {"n_components": 3, "scale": False, **settings})
        return json.loads(json.dumps(asyncio.run(node.execute(training)).outputs["fitted_state"]))

    def project(state, values):
        return asyncio.run(ApplyFittedPLSV2Node("project", {}).execute(_spectra(values), state)).outputs["x_scores"]

    every = np.ones(len(y), dtype=bool)
    state = pls(every)
    trained = run(project(state, x), y)
    lda_state = _saved(trained)
    assert len(lda_state["score_basis"]) == 64
    apply_lda_fitted_state(project(state, np.vstack([new, new])), lda_state)
    fewer = every.copy()
    fewer[0] = False
    for other in (pls(every, scale=True), pls(fewer)):
        with pytest.raises(ValueError, match="different PLS projection"):
            apply_lda_fitted_state(project(other, np.vstack([new, new])), lda_state)


def test_saved_lda_on_pls_scores_applies_through_apply_saved_model(tmp_path):
    from spectra_sherpa.app.services.dag.executor import DAGExecutor
    from spectra_sherpa.app.services.dag.nodes.modeling.load_apply_node import _apply_model_artifact
    from spectra_sherpa.app.services.execution_runtime import ApplicationModelArtifactReplay, ExecutionRuntime
    from spectra_sherpa.app.services.model_store import ModelStore

    def saved(trained):
        store = ModelStore(tmp_path)
        executor = DAGExecutor(runtime=ExecutionRuntime(model_artifact_writer=store))
        executor.results["fit"] = trained.outputs
        asyncio.run(executor._process_model_artifact("fit"))
        uid = executor.saved_artifacts[-1]["artifact_uid"]
        return (uid, *ModelStore(tmp_path).load(uid))

    def apply(artifact, data):
        uid, manifest, arrays = artifact
        return _apply_model_artifact(manifest, arrays, data, model_id=uid, replay=ApplicationModelArtifactReplay())

    x, y, new = data(p=40)
    new = np.vstack([new, new])
    fit = _plsda(x, y)
    trained = run(_project(fit, x), y)
    artifact = saved(trained)
    assert (
        "preprocessing_chain" not in artifact[1]
        and artifact[1]["score_basis"] == trained.outputs["fitted_state"]["score_basis"]
    )
    applied = apply(artifact, _project(fit, new))
    labels, probabilities = apply_lda_fitted_state(_project(fit, new), _saved(trained))
    assert applied["labels"] == labels.tolist()
    np.testing.assert_allclose(np.asarray(applied["result"]), probabilities, atol=1e-12)
    with pytest.raises(ValueError, match="different PLS projection"):
        apply(artifact, _project(_plsda(x, y, scale=True), new))
    # Trained on unidentified scores or a bare matrix: refused with the reason, before any replay.
    with pytest.raises(ValueError, match="do not identify their projection"):
        apply(saved(run(fit.outputs["X_scores"], y)), _project(fit, new))
    with pytest.raises(ValueError, match="without a feature axis"):
        apply(saved(run(x, y)), new)
