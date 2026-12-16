"""Replay the Anton 532 single-instrument PLS benchmark using local source files."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from spectra_sherpa.app.lib.anton_publisher_replay import evaluate, verify_local_receipt
from spectra_sherpa.app.lib.local_example_pack import (
    prepared_example_view,
    verified_example_bytes,
)

DATASET = "prepared-bioprocess-analytes-anton-532"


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


def verified_cohort(publisher_csv: Path, well_directory: Path, expected: dict):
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
    return prepared, actual, specimens, wells


def replay(publisher_csv: Path, well_directory: Path, expected: dict) -> tuple[dict, dict]:
    cohort = verified_cohort(publisher_csv, well_directory, expected)
    from sklearn.cross_decomposition import PLSRegression

    def solver_control(x, y, validation, components, scale):
        return PLSRegression(n_components=components, scale=scale).fit(x, y).predict(validation)

    return evaluate(*cohort, expected, solver_control=solver_control)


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
