"""Run against the installed wheel or source distribution."""

import sys
import unittest
from importlib.metadata import distribution

import numpy as np
import spectra_sherpa_sdk as ss


class TestSDK(unittest.TestCase):
    def test_distribution_is_independent(self):
        sdk = distribution("spectra-sherpa-sdk")
        self.assertTrue(all(str(f).startswith(("spectra_sherpa_sdk/", "spectra_sherpa_sdk-")) for f in sdk.files))
        for name in ("spectra_sherpa", "fastapi", "sqlalchemy", "uvicorn", "webview"):
            self.assertNotIn(name, sys.modules)

    def test_row_preprocessing(self):
        X = np.array([[1, 3, 1], [5, 5, 5]])
        result = ss.rubberband_correct(X, np.array([970, 960, 950]))
        np.testing.assert_allclose(result.corrected, [[0, 2, 0], [0, 0, 0]])
        np.testing.assert_allclose(ss.normalize(X, std_ddof=1)[0], [-1, 2, -1] / np.sqrt(3))
        np.testing.assert_allclose(ss.normalize(X)[1], 0)
        np.testing.assert_allclose(ss.normalize(X, method="scale", scale_method="area")[0], [0.2, 0.6, 0.2])
        with self.assertRaises(ValueError):
            ss.normalize([[1, np.nan]])

    def test_fit_and_apply(self):
        X = np.array([[0, 0], [0, 1], [1, 0], [1, 1], [2, 1]], dtype=float)
        y = 1 + X @ [2, 3]
        pca = ss.fit_pca(X, n_components=2, standardized=False, scaled=False)
        np.testing.assert_allclose(pca.transform(X), pca.scores, atol=1e-12)
        model = ss.fit_pls(X, y, n_components=2)
        np.testing.assert_allclose(model.predict([[2, 2], [4, 1]]), [[11], [12]])
        with self.assertRaises(ValueError):
            model.predict([[1]])
        with self.assertRaises(ValueError):
            ss.fit_pls(X, y, n_components=3)

    def test_validation(self):
        self.assertEqual(ss.validate.metrics([0, 2], [1, 1]).rmse, 1.0)
        groups = np.repeat([1, 2, 3], 2)
        plan = ss.validate.make_split_plan(6, n_splits=3, groups=groups)
        for fold in plan.folds:
            self.assertFalse(set(groups[fold.train]) & set(groups[fold.test]))
