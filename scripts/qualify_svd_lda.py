"""Run with PYTHONPATH=src python scripts/qualify_svd_lda.py RAW_DIRECTORY.

Local original files only. No downloads or redistribution.
Goto v2 https://data.mendeley.com/datasets/jp2j9hz6v9/2 (extract workbooks)
Tanaka et al. 10.1016/j.saa.2026.128908 supplement S1–5, S7–8.
Quadram https://csr.quadram.ac.uk/example-datasets-for-download/ (keep ZIPs)
UCR 2015 Coffee and OliveOil archives (TRAIN/TEST text files inside ZIPs).
These FTIR benchmarks are exploratory. See verify_tapp.py for the eight-factor study.
"""

import asyncio
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis

from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset, SpectralAxis
from spectra_sherpa.app.services.dag import node_registry

# First worksheet, zero-based data row, first measured column, count, retained rank
DYES = {
    "CR": ("CRspectrum", 1, 1, 20, 3),
    "MO": ("20160621MO-pH", 1, 2, 12, 2),
    "MR": ("20150702MR-pH", 2, 2, 10, 3),
    "BPB": ("20160106BPB-pH", 2, 1, 10, 2),
    "TB": ("20170123TB-pH", 1, 1, 20, 3),
    "MG": ("20150630MalachiteGreen2", 1, 1, 17, 3),
    "MR-BPB": ("20160114MR-BPB-pH", 1, 1, 11, 3),
}
SHA256 = {
    "CRspectrum.xlsx": "dbc4399a93abf020b1b90b938f3a7f3bfd9032904ad1bee35996ac8ae5b3b74a",
    "20160621MO-pH.xlsx": "4d6d12e5b246582d6ca7ceacb091a13747119d0b0d82326af7d3005564b700a0",
    "20150702MR-pH.xlsx": "37df79fe4fd27baf033411a96a6d0d21e3178137a81179b07f7cc228b856605a",
    "20160106BPB-pH.xlsx": "9f9645b52fe76737e50235167cd992c2757448d35d36013842267fe5082e91b8",
    "20170123TB-pH.xlsx": "3877c011d5ba8cd13400e423467c495061f1e2f1650904028c3106519a623d2b",
    "20150630MalachiteGreen2.xlsx": "523fba0f62500ad170c6dd2cd0eecf5c1bb44da9f9b6150b6fb1be123fa5774d",
    "20160114MR-BPB-pH.xlsx": "2807d93e5230d46d548471d26213785b5ff4d5ec8e682a80efdc07b6ca71d853",
    "Coffee.zip": "bfba9d67f4a0f2041cb8ba88b60b11f10dab60b670e40b904ac47bd7dfdf4749",
    "OliveOil.zip": "eb25894f92858611b641c77f3ce8e1cfca6312dd3945d07b96c392e5dc6b24c6",
    "FTIRSpectraInstantCoffee.zip": "29a66e411b65780efe089b83c7d2bc07a731a649da92eece154c329a639e0b7d",
    "FTIRSpectraOliveOils.zip": "e79e7195eec76ce1067d8fce230fb33a8409a7ef85980920ca2277815f68f35e",
}


def node(kind, **params):
    return node_registry.create_node(kind, kind, params)


async def dye(root, name):
    stem, row, col, count, k = DYES[name]
    table = pd.read_excel(root / (stem + ".xlsx"), header=None)
    axis = table.iloc[row:, col - 1].to_numpy(float)
    mask = (axis >= (230 if name == "MG" else 250)) & (axis <= 800)
    x = table.iloc[row:, col : col + count].to_numpy(float).T[:, mask]
    data = SherpaDataset(X=x, feature_axis=SpectralAxis(values=axis[mask], units="nm", title="Wavelength"))
    out = (await node("model.svd", n_components=k, center=False, relative_threshold=0.01).execute(data)).outputs
    gram = np.linalg.eigvalsh(x @ x.T)[::-1]
    np.testing.assert_allclose(out["singular_values"][:6], np.sqrt(gram[:6]), rtol=1e-7)
    np.testing.assert_allclose(
        out["residual_fraction"][k - 1], np.linalg.norm(x - out["default"].X) / np.linalg.norm(x), atol=1e-12
    )
    return dict(
        rank=out["metrics"]["threshold_rank"],
        ratios=out["relative_values"][:5],
        residual_percent=[100 * r for r in out["residual_fraction"][1:3]],
    )


def food_data(root, source):
    with ZipFile(root / ("FTIRSpectra" + source + ".zip")) as archive:
        table = pd.read_csv(archive.open(next(f for f in archive.namelist() if f.endswith(".csv"))), header=None)
    x = table.iloc[3:, 1:].to_numpy(float).T
    w = table.iloc[3:, 0].to_numpy(float)
    ids = table.iloc[0, 1:].to_numpy(int)
    labels = table.iloc[2, 1:].to_numpy(str)
    return x, w, ids, labels


async def food(root, name, source, n, expected):
    x, w, ids, labels = food_data(root, source)
    with ZipFile(root / (name + ".zip")) as archive:
        train, test = [np.loadtxt(archive.open(name + "_" + k + ".txt")) for k in ("TRAIN", "TEST")]
    # Reconcile by spectrum alone, before reading labels. SNV is row-local.
    z = (x - x.mean(1, keepdims=True)) / x.std(1, ddof=1, keepdims=True)
    distances = np.array([abs(z - v).max(1) for v in np.vstack((train, test))[:, 1:]])
    match = distances.argmin(1)
    if (
        len(train) != n
        or len(test) != n
        or not ((distances < 1e-5).sum(1) == 1).all()
        or len(set(ids[match])) != 2 * n
        or len(set(ids)) != 2 * n
    ):
        raise ValueError("Unresolved split or specimen overlap")

    async def snv(rows):
        data = SherpaDataset(X=x[rows], feature_axis=SpectralAxis(values=w, units="cm^-1", title="Wavenumber"))
        return (await node("preprocess.normalize", method="snv", std_ddof=1).execute(data)).outputs["default"]

    calibration = await snv(match[:n])
    held = await snv(match[n:])
    y = labels[match]
    fit = await node("classification.lda").execute(calibration, y[:n])
    state = json.loads(json.dumps(fit.outputs["fitted_state"], allow_nan=False))
    pred = (await node("classification.apply_lda").execute(default=held, fitted_state=state)).outputs
    ref = LinearDiscriminantAnalysis(solver="svd", tol=1e-4).fit(z[match[:n]], y[:n])
    np.testing.assert_array_equal(pred["y_pred"], ref.predict(z[match[n:]]))
    np.testing.assert_allclose(pred["y_prob"], ref.predict_proba(z[match[n:]]), atol=1e-10)
    metrics = (
        await node("diagnostics.classification_evaluator").execute(input_data=pred["y_pred"], y_true=y[n:])
    ).outputs["default"]
    np.testing.assert_allclose(metrics["accuracy"], expected / n)
    return {key: metrics[key] for key in ("accuracy", "balanced_accuracy", "confusion_matrix")}


def reference_scores(train, y, test, components):
    """Independent SIMPLS check via SVD and full QR of the loadings at each step."""
    x = train - train.mean(0)
    dummy = (y[:, None] == np.unique(y)).astype(float)
    cross = x.T @ (dummy - dummy.mean(0))
    residual = cross
    loadings = []
    basis = []
    for _ in range(components):
        direction = np.linalg.svd(residual, full_matrices=False)[0][:, 0]
        direction /= np.linalg.norm(x @ direction)
        basis.append(direction)
        loadings.append(x.T @ (x @ direction))
        q = np.linalg.qr(np.column_stack(loadings))[0]
        residual = cross - q @ (q.T @ cross)
    rotation = np.column_stack(basis)
    return x @ rotation, (test - train.mean(0)) @ rotation


async def oil_folds(root, *, components=5, include_knn=True):
    """Leave one oil out. The default five-factor benchmark is exploratory."""
    x, w, ids, y = food_data(root, "OliveOils")
    oils, counts = np.unique(ids, return_counts=True)
    if x.shape != (120, 570) or len(oils) != 60 or not np.all(counts == 2):
        raise ValueError("Expected duplicate spectra of 60 oils")

    def spectra(mask):
        return SherpaDataset(X=x[mask], feature_axis=SpectralAxis(values=w, units="cm^-1", title="Wavenumber"))

    def saved(result):
        return json.loads(json.dumps(result.outputs["fitted_state"], allow_nan=False))

    settings = {
        "lda": {"priors": "equal"},
        "knn": {"n_neighbors": 5, "scale": False, "weights": "uniform", "metric": "euclidean"},
    }
    if not include_knn:
        del settings["knn"]
    predictions = {k: np.full(len(y), None, dtype=object) for k in settings}
    for oil in oils:
        held = ids == oil
        train = ~held
        if train.sum() != 118 or np.intersect1d(ids[train], ids[held]).size:
            raise ValueError("Oil folds must have 118 training spectra and no oil overlap")
        if len(set(y[held])) != 1:
            raise ValueError("Contradictory labels for replicate measurements")
        fit = await node("classification.plsda", n_components=components, scale=False).execute(spectra(train), y[train])
        app = await node("classification.apply_plsda").execute(default=spectra(held), fitted_state=saved(fit))
        # Train on the fitted projection's own scores so the model records which projection it needs.
        projected = await node("classification.apply_plsda").execute(default=spectra(train), fitted_state=saved(fit))
        a, b = projected.outputs["X_scores"], app.outputs["X_scores"]
        np.testing.assert_allclose(a.X, fit.outputs["X_scores"].X, atol=1e-10, rtol=1e-9)
        u, v = reference_scores(x[train], y[train], x[held], components)
        signs = np.sign((u * a.X).sum(0))
        np.testing.assert_allclose(u * signs, a.X, atol=1e-10, rtol=1e-9)
        np.testing.assert_allclose(v * signs, b.X, atol=1e-10, rtol=1e-9)
        classes, indices = np.unique(y[train], return_inverse=True)
        means = np.stack([u[indices == i].mean(0) for i in range(len(classes))])
        diff = u - means[indices]
        delta = v[:, None, :] - means
        distances = np.einsum("ijk,kl,ijl->ij", delta, np.linalg.inv(diff.T @ diff), delta)
        nearest = np.linalg.norm(v[:, None, :] - u, axis=2).argsort(axis=1)[:, :5]
        refs = {
            "lda": classes[distances.argmin(1)],
            "knn": [classes[np.bincount(indices[row]).argmax()] for row in nearest],
        }
        for name, params in settings.items():
            model = await node("classification." + name, **params).execute(a, y[train])
            result = await node("classification.apply_" + name).execute(default=b, fitted_state=saved(model))
            np.testing.assert_array_equal(result.outputs["y_pred"], refs[name])
            predictions[name][held] = result.outputs["y_pred"]
    report = {"folds": len(oils), "classes": classes.tolist(), "unit": "spectrum"}
    for name, pred in predictions.items():
        metrics = (
            await node("diagnostics.classification_evaluator").execute(input_data=pred.tolist(), y_true=y)
        ).outputs["default"]
        report[name] = dict(
            correct=int((pred == y).sum()),
            total=len(y),
            balanced_accuracy=metrics["balanced_accuracy"],
            confusion_matrix=metrics["confusion_matrix"],
            both_correct=sum(bool((pred[ids == i] == y[ids == i]).all()) for i in oils),
            disagreements=sum(len(set(pred[ids == i])) > 1 for i in oils),
        )
    report["lda"]["predictions"] = predictions["lda"].tolist()
    return report


async def main(root):
    for filename, digest in SHA256.items():
        if hashlib.sha256((root / filename).read_bytes()).hexdigest() != digest:
            raise ValueError("Input mismatch " + filename)
    result = {name: await dye(root, name) for name in DYES}
    result["Coffee"] = await food(root, "Coffee", "InstantCoffee", 28, 28)
    result["OliveOil"] = await food(root, "OliveOil", "OliveOils", 30, 27)
    result["WholeSpectrumOil"] = await oil_folds(root)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1])))
