"""Replay the Anton 532 single-instrument PLS benchmark using local source files."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import scipy
import sklearn
from scipy.optimize import minimize
from scipy.signal import savgol_filter
from sklearn.cross_decomposition import PLSRegression
from sklearn.metrics import r2_score

from spectra_sherpa.app.lib.axes import SampleAxis, SpectralAxis
from spectra_sherpa.app.lib.local_example_pack import (
    prepared_example_view,
    verified_example_bytes,
)
from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset, TargetContext
from spectra_sherpa.app.services.dag.nodes.data.split_planner import (
    plan_train_test_split,
)
from spectra_sherpa.core.specimen_independence import independence_violations
from spectra_sherpa.sdk.deployment import DEPLOYMENT_INPUT_SCHEMA
from spectra_sherpa.sdk.runtime import execute_workflow
from spectra_sherpa.sdk.workflow import workflow_spec

DATASET = "prepared-bioprocess-analytes-anton-532"


def publisher_msc(signals: np.ndarray, reference: np.ndarray) -> np.ndarray:
    """Apply the author's negative-intensity penalty against a training-only mean."""

    def correct(spectrum: np.ndarray) -> np.ndarray:
        def objective(parameters: np.ndarray) -> float:
            offset, slope = parameters
            residual = spectrum - (offset + slope * reference)
            corrected = (spectrum - offset) / slope
            return float(np.mean(residual**2) + 1e6 * np.count_nonzero(corrected < 0))

        offset, slope = minimize(objective, [0.0, 1.0], method="Nelder-Mead").x
        return (spectrum - offset) / slope

    return np.stack([correct(spectrum) for spectrum in signals])


def publisher_specimens(well_directory: Path, spectra: np.ndarray, axis: np.ndarray) -> tuple[list[str], dict]:
    """Match scans to pinned original plate/well acquisitions without using fold labels."""
    source_ids = {}
    wells = {}
    for path in sorted(well_directory.glob("plate*.csv")):
        payload = path.read_bytes()
        lines = payload.decode("utf-8-sig").splitlines()
        if "Wavelength;532" not in lines[:22]:
            continue
        (specimen,) = re.findall(r"^(plate\d+_[A-Z]_\d+)-", path.name)
        if specimen in wells:
            raise ValueError(f"More than one 532 nm acquisition for {specimen}")
        original_axis = np.array([float(value.split(",")[0]) for value in lines[22].split(";")[2:]])
        columns = np.flatnonzero((original_axis >= axis[0]) & (original_axis <= axis[-1]))
        if not np.array_equal(original_axis[columns], axis):
            raise ValueError(f"Unexpected spectral grid for {specimen}")
        for line in lines[23:]:
            if not line.strip():
                continue
            row = np.asarray(
                [float(value.replace(",", ".")) for value in line.split(";")[2:]],
                np.float32,
            )
            key = row[columns].tobytes()
            if key in source_ids:
                raise ValueError("Repeated acquisition spectrum prevents an exact specimen join")
            source_ids[key] = specimen
        wells[specimen] = {
            "file": path.name,
            "sha256": hashlib.sha256(payload).hexdigest(),
        }
    specimen_ids = [source_ids[row.tobytes()] for row in spectra]
    if len(source_ids) != len(spectra) or len(wells) != 54 or len(set(specimen_ids)) != 54:
        raise ValueError("Anton 532 must match 270 spectra from exactly 54 original wells")
    _, replicates = np.unique(specimen_ids, return_counts=True)
    if not np.all(replicates == 5):
        raise ValueError("Each Anton 532 well must match five replicate spectra")
    return specimen_ids, wells


def publisher_split(table: dict, signals: np.ndarray, actual: np.ndarray, fold: int):
    folds = table["source_fold"]
    issues = independence_violations(
        table,
        n_samples=len(folds),
        target_type="continuous",
        groups=folds,
        split_method="group_holdout",
    )
    if issues:
        raise ValueError(issues[0].message)
    return plan_train_test_split(signals, actual, method="group_holdout", groups=folds, held_out_groups=[fold])


def sherpa_pls_workflow(components: int, scale: bool):
    sources = [
        {
            "node_id": name,
            "node_type": "deploy.input",
            "parameters": {
                "stream_name": name,
                "schema_version": DEPLOYMENT_INPUT_SCHEMA,
            },
        }
        for name in ("calibration", "validation")
    ]
    return workflow_spec(
        nodes=[
            *sources,
            {
                "node_id": "fit",
                "node_type": "model.fitted_pls",
                "parameters": {"n_components": components, "scale": scale},
            },
            {"node_id": "apply", "node_type": "model.apply_fitted_pls"},
        ],
        edges=[
            {"from_node_id": "calibration", "to_node_id": "fit"},
            {"from_node_id": "validation", "to_node_id": "apply"},
            {
                "from_node_id": "fit",
                "to_node_id": "apply",
                "from_output": "fitted_state",
                "to_input": "fitted_state",
            },
        ],
    )


def replay(publisher_csv: Path, well_directory: Path, expected: dict) -> tuple[dict, dict]:
    prepared = prepared_example_view(DATASET)
    provenance = prepared.get_extra("reference.publisher_fold_source")
    for key, expected_key in (
        ("source_sha256", "publisher_sha256"),
        ("bundled_sha256", "member_sha256"),
    ):
        if provenance[key] != expected[expected_key]:
            raise ValueError(f"Unexpected Anton 532 provenance for {key}")
    table = prepared.sample_axis.sample_table
    ids = table["sample_id"]
    folds = np.asarray(table["source_fold"])
    if len(set(ids)) != sum(expected["fold_sizes"]) or np.bincount(folds).tolist() != expected["fold_sizes"]:
        raise ValueError("The imported sample identities or fold sizes differ from the published cohort")

    publisher = pd.read_csv(io.BytesIO(verified_example_bytes(publisher_csv, expected["publisher_sha256"])))
    targets = list(expected["r_squared"])
    feature_columns = publisher.columns[: -len(targets) - 2]
    full_axis = feature_columns.astype(float).to_numpy()
    lower, upper = expected["wavenumber_bounds_cm_inverse"]
    crop = (full_axis >= lower) & (full_axis <= upper)
    axis = full_axis[crop]
    signals = publisher.loc[:, feature_columns[crop]].to_numpy(dtype=np.float32)
    if not np.array_equal(axis, prepared.get_feature_axis().values):
        raise ValueError("The bundled and publisher spectral axes differ")
    author_rows = {row.tobytes(): index for index, row in enumerate(signals)}
    if len(author_rows) != len(ids):
        raise ValueError("The publisher spectra do not uniquely identify all observations")
    alignment = [author_rows[row.tobytes()] for row in prepared.X.astype(np.float32)]
    if len(set(alignment)) != len(author_rows):
        raise ValueError("The sample join is not one-to-one")
    actual = publisher[targets].to_numpy(dtype=np.float32)[alignment]
    if not np.array_equal(actual[:, 0], np.asarray(prepared.target, dtype=np.float32).reshape(-1)):
        raise ValueError("Bundled glucose references differ from the original source")
    if not np.array_equal(publisher["fold_idx"].to_numpy()[alignment], folds):
        raise ValueError("The imported fold labels differ from the publisher's assignments")

    signals = signals[alignment]
    specimens, wells = publisher_specimens(well_directory, signals, axis)
    manifest = json.dumps(wells, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(manifest).hexdigest() != expected["wells_manifest_sha256"]:
        raise ValueError("The original acquisition manifest differs from its pinned digest")
    table = {**table, "specimen_id": specimens}
    sherpa_predictions = np.full(actual.shape, np.nan)
    author_solver_predictions = np.full(actual.shape, np.nan)
    components, scale = expected["pls_components"], expected["pls_scale"]
    workflow = sherpa_pls_workflow(components, scale)
    spec_axis = SpectralAxis(values=axis, units="cm⁻¹")
    fold_receipts = []
    for fold in range(len(expected["fold_sizes"])):
        partition = publisher_split(table, signals, actual, fold)
        train, validate = partition.train_indices, partition.test_indices
        if not np.array_equal(validate, np.flatnonzero(folds == fold)) or not np.array_equal(
            train, np.flatnonzero(folds != fold)
        ):
            raise ValueError("Sherpa's partition does not match the exact publisher fold")
        corrected = publisher_msc(signals, signals[train].mean(axis=0))
        spectral_input = savgol_filter(corrected, axis=1, **expected["savgol"])
        # Bind the verified observation IDs to the model inputs. Fold and
        # specimen authority stays in the split proof and the retained receipt.
        axes = {
            label: SampleAxis(sample_table={"sample_id": [ids[i] for i in indices]})
            for label, indices in (("calibration", train), ("validation", validate))
        }
        calibration = SherpaDataset(
            X=spectral_input[train],
            feature_axis=spec_axis,
            sample_axis=axes["calibration"],
            target=actual[train],
            target_context=TargetContext(target_type="continuous", target_names=targets, target_units="g/L"),
        )
        validation = SherpaDataset(
            X=spectral_input[validate],
            feature_axis=spec_axis,
            sample_axis=axes["validation"],
        )
        execution = execute_workflow(
            workflow,
            deployment_inputs={"calibration": calibration, "validation": validation},
        )
        sherpa_predictions[validate] = execution.output("apply")
        author_solver_predictions[validate] = (
            PLSRegression(n_components=components, scale=scale)
            .fit(spectral_input[train], actual[train])
            .predict(spectral_input[validate])
        )
        identity = execution.output("apply", "prediction_identity")
        if identity["sample_ids"] != [ids[i] for i in validate]:
            raise ValueError("Sherpa prediction custody differs from the held-out sample IDs")
        fold_receipts.append(
            {
                "fold": fold,
                "partition": partition.as_dict(),
                "calibration_ids": [ids[i] for i in train],
                "validation_identity": identity,
                "dataset_content_digests": dict(execution.dataset_content_digests),
                "validation_predictions": sherpa_predictions[validate].tolist(),
            }
        )
    if not np.isfinite(sherpa_predictions).all() or not np.isfinite(author_solver_predictions).all():
        raise ValueError("A publisher observation is missing a finite out-of-fold prediction")

    tolerance = Decimal(expected["absolute_tolerance"])
    sherpa_r2 = r2_score(actual, sherpa_predictions, multioutput="raw_values")
    control_r2 = r2_score(actual, author_solver_predictions, multioutput="raw_values")
    metrics = []
    for i, name in enumerate(targets):
        published = expected["r_squared"][name]
        delta = Decimal(str(sherpa_r2[i])) - Decimal(published)
        metrics.append(
            {
                "target": name,
                "published_r2": published,
                "sherpa_r2": float(sherpa_r2[i]),
                "author_solver_control_r2": float(control_r2[i]),
                "delta": float(delta),
                "within_tolerance": abs(delta) <= tolerance,
            }
        )
    return {
        "publication": expected["doi"],
        "role": "pooled out-of-fold comparison across all 270 spectra; no independent holdout",
        "fold_sizes": expected["fold_sizes"],
        "bands": int(len(axis)),
        "metrics": metrics,
        "environment": {
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "scikit_learn": sklearn.__version__,
        },
        "provenance": provenance,
        "status": "Fold replay only",
        "specimens": len(wells),
    }, {
        "workflow": workflow.as_dict(),
        "wells": wells,
        "sample_folds": [
            {"sample_id": sid, "specimen_id": specimen, "source_fold": int(fold)}
            for sid, specimen, fold in zip(ids, specimens, folds, strict=True)
        ],
        "runs": fold_receipts,
    }


def verify_local_receipt(reopened: dict, expected: dict) -> None:
    if reopened != expected:
        raise ValueError("The saved prediction and fold receipt could not be reopened exactly")
    assignments = {row["sample_id"]: row["source_fold"] for row in reopened["sample_folds"]}
    verified = set()
    for run in reopened["runs"]:
        identity = run["validation_identity"]
        ids = identity["sample_ids"]
        expected_ids = {sid for sid, fold in assignments.items() if fold == run["fold"]}
        if set(ids) != expected_ids or set(run["calibration_ids"]) != assignments.keys() - expected_ids:
            raise ValueError("The retained partition differs from the publisher fold labels")
        numeric = np.asarray(run["validation_predictions"], dtype="<f8")
        if (
            numeric.shape != tuple(identity["shape"])
            or hashlib.sha256(numeric.tobytes()).hexdigest() != identity["prediction_sha256"]
        ):
            raise ValueError("The retained predictions differ from Sherpa's output receipt")
        verified.update(ids)
    if verified != assignments.keys():
        raise ValueError("The retained predictions do not cover the original cohort")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "publisher_csv",
        type=Path,
        help="Local publisher anton_532.csv at the pinned revision",
    )
    parser.add_argument(
        "well_directory",
        type=Path,
        help="Local original well CSVs at the pinned revision",
    )
    parser.add_argument(
        "--local-receipt",
        type=Path,
        required=True,
        help="Local path for run membership and predictions",
    )
    args = parser.parse_args()
    expected = json.loads(Path(__file__).with_name("expected.json").read_text(encoding="utf-8"))
    report, receipt = replay(args.publisher_csv, args.well_directory, expected)
    args.local_receipt.write_text(json.dumps(receipt, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    reopened = json.loads(args.local_receipt.read_text(encoding="utf-8"))
    verify_local_receipt(reopened, receipt)
    print(json.dumps(report, indent=2, allow_nan=False))
