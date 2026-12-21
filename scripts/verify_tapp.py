"""Verify Tapp decisions and the 1–30 factor sweeps from Quadram's original ZIP.

Run PYTHONPATH=src python scripts/verify_tapp.py /path/to/FTIRSpectraOliveOils.zip.
The digitized Figure 3 column is a visual reference, never an input to fitting.
"""

import asyncio
import hashlib
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from qualify_svd_lda import SHA256, food_data, oil_folds
from sklearn.cross_decomposition import PLSRegression

from spectra_sherpa.app.lib.io import load_csv_as_sherpa
from spectra_sherpa.app.services.dag.nodes.modeling.pls_core import fit_simpls

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/workflow-templates"


def verify(archive: Path) -> None:
    if (
        archive.name != "FTIRSpectraOliveOils.zip"
        or hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256[archive.name]
    ):
        raise ValueError("Quadram archive identity mismatch")
    x, w, ids, y = food_data(archive.parent, "OliveOils")
    (csv,) = (ROOT / "src/spectra_sherpa/data/release_reference_datasets").glob("prepared-tapp-olive-oils-*.csv")
    data = load_csv_as_sherpa(csv)
    np.testing.assert_array_equal(x, data.X)
    np.testing.assert_array_equal(w, data.feature_axis.values)
    np.testing.assert_array_equal(y, data.target)
    np.testing.assert_array_equal(data.sample_axis.sample_table["oil_id"], [f"oil-{i:02d}" for i in ids])
    decisions = pd.read_csv(EVIDENCE / "tapp-decisions.csv")
    curve = pd.read_csv(EVIDENCE / "tapp-factors.csv")
    np.testing.assert_array_equal(decisions.country, y)
    np.testing.assert_array_equal(decisions.oil, ids)
    np.testing.assert_array_equal(decisions.source_column, np.arange(2, 122))
    np.testing.assert_array_equal(curve.factors, np.arange(1, 31))
    # Compare all held-out decisions from the registered fit/apply operations
    # before checking the complete curves by direct pooled distances.
    report = asyncio.run(oil_folds(archive.parent, components=8, include_knn=False))
    np.testing.assert_array_equal(report["lda"]["predictions"], decisions.lda)
    np.testing.assert_equal(report["lda"]["correct"], 113)
    np.testing.assert_equal(report["lda"]["both_correct"], 56)
    print("Sherpa PLS → LDA: 60 disjoint oil folds, 113/120 spectra, 56/60 pairs fully correct")
    labels, truth = np.unique(y, return_inverse=True)
    for kind in ("simpls", "nipals"):
        predictions = np.full((30, len(y)), -1)
        for oil in np.unique(ids):
            train = ids != oil
            dummy = (y[train, None] == labels).astype(float)
            if kind == "simpls":
                fit = fit_simpls(x[train], dummy, n_components=30, scale=False)
                z = (x - fit.x_offset) @ fit.x_weights
            else:
                model = PLSRegression(n_components=30, scale=False, tol=1e-14, max_iter=3000).fit(x[train], dummy)
                z = model.transform(x)
            # Direct pooled distances independently check Sherpa's classifier.
            means = np.stack([z[train & (y == c)].mean(0) for c in labels])
            delta = z[~train, None, :] - means
            res = z[train] - means[truth[train]]
            scatter = res.T @ res
            for k in range(1, 31):
                diff = delta[:, :, :k]
                distances = np.einsum("ijk,kl,ijl->ij", diff, np.linalg.inv(scatter[:k, :k]), diff)
                predictions[k - 1, ~train] = distances.argmin(1)
        np.testing.assert_array_equal(labels[predictions[7]], decisions.lda)
        correct = (predictions == truth).sum(1)
        np.testing.assert_array_equal(correct, curve[kind])
        print(kind, "8-factor correct", correct[7], "first peak", correct.argmax() + 1)


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
