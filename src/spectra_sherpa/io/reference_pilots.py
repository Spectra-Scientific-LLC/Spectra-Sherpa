"""Decode the qualified native layouts used by exact registered provider files."""

from __future__ import annotations

import csv
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from spectra_sherpa.app.lib.axes import FeatureAxis, SampleAxis, SpectralAxis
from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset, TargetContext

CONGO_RED_CONTRACT = "spectrasherpa.congo-red-uvvis-xlsx/1"
HOWE_CSV_CONTRACT = "spectrasherpa.howe-uvvis-csv/1"
DRYAD_CONTRACT = "spectrasherpa.dryad-avocado-xlsx/1"
JPL_CONTRACT = "spectrasherpa.jpl-spectral-text/1"
ROD_CONTRACT = "spectrasherpa.rod-native/1"
TS_CONTRACT = "spectrasherpa.ethanollevel-ts/1"
TS_CLASSIFICATION_CONTRACT = "spectrasherpa.uea-ts-classification/1"
OPUS_CONTRACT = "spectrasherpa.opus-reference/1"


def _source(
    matrix: Any,
    axis: FeatureAxis,
    ids: list[str],
    fields: dict[str, list[Any]],
    *,
    units: str | None = None,
    target_name: str | None = None,
) -> SherpaDataset:
    data = np.asarray(matrix, dtype=np.float64)
    if not ids or len(ids) != len(set(ids)) or any(not value.strip() for value in ids):
        raise ValueError("Publisher observation identifiers must be nonempty and unique")
    target = None
    target_context = None
    if target_name is not None:
        target = np.asarray(fields[target_name], dtype=str)
        class_names = sorted(set(target.tolist()))
        target_context = TargetContext(
            target_name=target_name,
            target_names=[target_name],
            selected_target=target_name,
            target_type="categorical",
            class_names=class_names,
            n_classes=len(class_names),
        )
    return SherpaDataset(
        X=data,
        feature_axis=axis,
        sample_axis=SampleAxis(labels=ids, sample_table={"sample_id": ids, **fields}),
        units=units,
        target=target,
        target_context=target_context,
    )


def read_dryad_bench(path: Path, sheet: str, shape: tuple[int, int]) -> SherpaDataset:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        ws = workbook[sheet]
        if (ws.max_row, ws.max_column) != (shape[0] + 1, shape[1] + 2):
            raise ValueError("Unexpected avocado worksheet shape")
        headers, *rows = ws.values
    finally:
        workbook.close()
    if headers[:2] != ("Variety", "Sample ID") or any(
        type(row[1]) is not int or not isinstance(row[0], str) or not row[0].strip() for row in rows
    ):
        raise ValueError("Unexpected cultivar or fruit ID fields")
    ids = [str(row[1]) for row in rows]
    wavelengths = np.asarray(headers[2:], dtype=np.float64)
    if not np.isfinite(wavelengths).all() or not np.all(np.diff(wavelengths) > 0):
        raise ValueError("Avocado wavelengths must be contiguous worksheet columns in ascending order")
    return _source(
        [row[2:] for row in rows],
        SpectralAxis(values=wavelengths, quantity="wavelength", units="nm"),
        ids,
        {"specimen_id": ids, "Variety": [row[0] for row in rows]},
        units="SNV-transformed signal",
        target_name="Variety",
    )


def read_jpl_xy(path: Path, object_name: str, shape: tuple[int, int]) -> SherpaDataset:
    header, body = path.read_text(encoding="utf-8").split("\n\n", maxsplit=1)
    fields = {key: value.strip() for key, value in (line.split(":", 1) for line in header.splitlines())}
    lines = body.splitlines()
    if (
        fields["Sample No."] != object_name
        or fields["X Units"] != "Wavelength (micrometers)"
        or fields["Y Units"] != "Reflectance (percent)"
        or int(fields["Number of X Values"]) != shape[1]
        or len(lines) != shape[1]
    ):
        raise ValueError("Unexpected ECOSTRESS source header")
    pairs = np.loadtxt(lines, ndmin=2)
    if pairs.shape != (shape[1], 2) or not np.all(np.diff(pairs[:, 0]) < 0):
        raise ValueError("Expected two columns on a descending ECOSTRESS wavelength axis")
    return _source(
        pairs[:, 1].reshape(1, -1),
        SpectralAxis(values=pairs[:, 0], quantity="wavelength", units="µm"),
        [object_name],
        {"specimen_id": [object_name], "sample_class": [fields["Class"]], "measurement": [fields["Measurement"]]},
        units="percent reflectance",
    )


def read_rod(path: Path, object_name: str, shape: tuple[int, int]) -> SherpaDataset:
    content = path.read_text(encoding="utf-8")
    record = re.search(r"(?m)^_rod_database\.code\s+(\d+)\s*$", content)
    laser = re.search(r"(?m)^_raman_measurement_device\.excitation_laser_wavelength\s+(\d+)\s*$", content)
    _, separator, body = content.partition("loop_\n_raman_spectrum.raman_shift\n_raman_spectrum.intensity\n")
    lines = body.splitlines()
    if record is None or record[1] != object_name or laser is None or not separator or len(lines) != shape[1]:
        raise ValueError("Unexpected ROD identity, laser metadata or spectrum loop")
    pairs = np.loadtxt(lines, ndmin=2)
    if pairs.shape != (shape[1], 2) or not np.all(np.diff(pairs[:, 0]) > 0):
        raise ValueError("Expected one intensity column on an ascending Raman shift axis")
    return _source(
        pairs[:, 1].reshape(1, -1),
        SpectralAxis(values=pairs[:, 0], quantity="raman_shift", units="cm⁻¹"),
        [f"rod:{object_name}"],
        {"excitation_nm": [int(laser[1])]},
        units="arbitrary units",
    )


def read_congo_red(path: Path, sheet: str, shape: tuple[int, int]) -> SherpaDataset:
    """Select the publisher's measured, pH-labeled spectrum block."""
    from openpyxl import load_workbook

    n_spectra, n_wavelengths = shape
    workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        ws = workbook[sheet]
        if ws.max_row != n_wavelengths + 1 or ws.max_column < n_spectra + 1:
            raise ValueError("Unexpected Congo Red wavelength table shape")
        headers, *rows = ws.iter_rows(max_col=n_spectra + 1, values_only=True)
    finally:
        workbook.close()
    labels = list(headers[1:])
    if any(not isinstance(label, str) or not re.fullmatch(r"pH=[0-9]+\.[0-9]+", label) for label in labels):
        raise ValueError("Congo Red spectra require the publisher's pH headings")
    ph = [float(label.removeprefix("pH=")) for label in labels]
    matrix = np.asarray(rows, dtype=np.float64)
    wavelengths = matrix[:, 0]
    if not np.array_equal(wavelengths, np.arange(250, 801)) or not np.isfinite(matrix).all():
        raise ValueError("Expected complete Congo Red spectra on 250–800 nm")
    return _source(
        matrix[:, 1:].T,
        SpectralAxis(values=wavelengths, title="Wavelength", quantity="wavelength", units="nm"),
        labels,
        {"pH": ph},
        units="absorbance",
    )


def read_howe_uvvis(path: Path, object_name: str, shape: tuple[int, int]) -> SherpaDataset:
    """Read the documented complete-channel view with all source observations."""
    properties = ("Volume", "Bromide", "Fluopyram", "Diflufenican", "Mesosulfuron", "Port", "Season", "Soil", "Storm")
    full_axis = np.arange(200.0, 752.5, 2.5)
    if object_name != "complete-channels" or shape[1] != len(full_axis) - 6:
        raise ValueError("Unexpected Howe UV/Vis projection")
    # Five final channels are entirely missing; 200 nm is missing for one row.
    # Keeping the shared complete range avoids imputation and retains every row.
    axis = full_axis[1:-5]
    fields: dict[str, list[Any]] = {name: [] for name in properties}
    matrix = np.empty(shape, dtype=np.float64)
    row_count = 0
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader, [])
        if tuple(header[: len(properties)]) != properties or not np.array_equal(
            np.asarray(header[len(properties) :], dtype=np.float64), full_axis
        ):
            raise ValueError("Unexpected Howe UV/Vis source columns")
        for row in reader:
            if row_count >= shape[0] or len(row) != len(header):
                raise ValueError("Unexpected Howe UV/Vis table shape")
            for name, value in zip(properties, row[: len(properties)], strict=True):
                fields[name].append(float(value) if name in properties[:5] else value)
            matrix[row_count] = [float(cell) for cell in row[len(properties) + 1 : -5]]
            row_count += 1
    if row_count != shape[0] or not np.isfinite(matrix).all():
        raise ValueError("Incomplete Howe UV/Vis spectra in the declared complete range")
    return _source(
        matrix,
        SpectralAxis(values=axis, title="Wavelength", quantity="wavelength", units="nm"),
        [f"howe-uvvis:{i + 1}" for i in range(shape[0])],
        fields,
        units="absorbance",
    )


def _read_ts_partition(
    path: Path,
    shape: tuple[int, int],
    *,
    problem: str,
    expected_codes: set[str] | None = None,
) -> tuple[np.ndarray, list[str]]:
    """Read a finite, equal-length univariate classification partition."""
    expected = {"@timestamps": "false", "@univariate": "true", "@equallength": "true", "@missing": "false"}
    header: dict[str, str] = {}
    matrix = np.empty(shape, dtype=np.float64)
    classes: list[str] = []
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            parts = line.strip().split(maxsplit=1)
            if not parts or parts[0].startswith("#"):
                continue
            key = parts[0].casefold()
            if key == "@data" and len(parts) == 1:
                break
            if key in header or len(parts) != 2:
                raise ValueError("Malformed or duplicate .ts field")
            header[key] = parts[1]
        else:
            raise ValueError("Missing .ts data marker")
        flags = header.get("@classlabel", "").split()
        if (
            any(header.get(key, "").casefold() != value for key, value in expected.items())
            or header.get("@serieslength") != str(shape[1])
            or not flags
            or flags[0].casefold() != "true"
            or len(flags) < 3
            or len(set(flags[1:])) != len(flags) - 1
            or header.get("@problemname", "").casefold() != problem.casefold()
        ):
            raise ValueError("Unexpected univariate .ts header or classes")
        labels = set(flags[1:])
        if expected_codes is not None and labels != expected_codes:
            raise ValueError("Unexpected .ts class codes")
        for raw in stream:
            line = raw.strip()
            if not line:
                continue
            values, separator, label = line.rpartition(":")
            if not separator or label not in labels or len(classes) >= shape[0] or values.count(",") != shape[1] - 1:
                raise ValueError("Unexpected .ts row count, width or class")
            matrix[len(classes)] = [float(value) for value in values.split(",")]
            classes.append(label)
    if len(classes) != shape[0] or not np.isfinite(matrix).all():
        raise ValueError("Incomplete .ts partition or nonfinite spectral values")
    return matrix, classes


def read_ethanol_ts(path: Path, partition: str, shape: tuple[int, int]) -> SherpaDataset:
    if partition not in {"TRAIN", "TEST"}:
        raise ValueError("Expected a publisher TRAIN or TEST partition")
    labels = {"1": "E35", "2": "E38", "3": "E40", "4": "E45"}
    matrix, codes = _read_ts_partition(path, shape, problem="EthanolLevel", expected_codes=set(labels))
    return _ts_dataset(matrix, [labels[code] for code in codes], partition, partition, "Ethanol level")


def read_uea_classification_ts(path: Path, object_name: str, shape: tuple[int, int]) -> SherpaDataset:
    problem, separator, partition = object_name.partition(":")
    if not problem or not separator or partition not in {"TRAIN", "TEST"}:
        raise ValueError("Expected a problem name and publisher TRAIN or TEST partition")
    matrix, labels = _read_ts_partition(path, shape, problem=problem)
    return _ts_dataset(matrix, labels, partition, object_name, "Class label")


def _ts_dataset(
    matrix: np.ndarray, classes: list[str], partition: str, sample_prefix: str, target_name: str
) -> SherpaDataset:
    shape = matrix.shape
    return _source(
        matrix,
        FeatureAxis(values=np.arange(shape[1]), quantity="index", title="Channel index"),
        [f"{sample_prefix}:{i + 1}" for i in range(shape[0])],
        {"source_partition": [partition] * shape[0], target_name: classes},
        target_name=target_name,
    )


PILOT_READERS: dict[str, Callable[[Path, str, tuple[int, int]], SherpaDataset]] = {
    CONGO_RED_CONTRACT: read_congo_red,
    HOWE_CSV_CONTRACT: read_howe_uvvis,
    DRYAD_CONTRACT: read_dryad_bench,
    JPL_CONTRACT: read_jpl_xy,
    ROD_CONTRACT: read_rod,
    TS_CONTRACT: read_ethanol_ts,
    TS_CLASSIFICATION_CONTRACT: read_uea_classification_ts,
}
