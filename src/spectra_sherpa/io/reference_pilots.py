"""Decode the qualified native layouts used by exact registered provider files."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from spectra_sherpa.app.lib.axes import FeatureAxis, SampleAxis, SpectralAxis
from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset, TargetContext

DRYAD_CONTRACT = "spectrasherpa.dryad-avocado-xlsx/1"
JPL_CONTRACT = "spectrasherpa.jpl-spectral-text/1"
ROD_CONTRACT = "spectrasherpa.rod-native/1"
TS_CONTRACT = "spectrasherpa.ethanollevel-ts/1"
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


def read_ethanol_ts(path: Path, partition: str, shape: tuple[int, int]) -> SherpaDataset:
    labels = {"1": "E35", "2": "E38", "3": "E40", "4": "E45"}
    expected = {"@timestamps": "false", "@univariate": "true", "@equallength": "true", "@missing": "false"}
    if partition not in {"TRAIN", "TEST"}:
        raise ValueError("Expected a publisher TRAIN or TEST partition")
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
            header[key] = parts[1].casefold()
        else:
            raise ValueError("Missing .ts data marker")
        flags = header.get("@classlabel", "").split()
        if (
            any(header.get(key) != value for key, value in expected.items())
            or header.get("@serieslength") != str(shape[1])
            or flags[:1] != ["true"]
            or sorted(flags[1:]) != sorted(labels)
        ):
            raise ValueError("Unexpected univariate EthanolLevel header or classes")
        for raw in stream:
            line = raw.strip()
            if not line:
                continue
            values, separator, label = line.rpartition(":")
            if not separator or label not in labels or len(classes) >= shape[0] or values.count(",") != shape[1] - 1:
                raise ValueError("Unexpected .ts row count, width or class")
            matrix[len(classes)] = [float(value) for value in values.split(",")]
            classes.append(labels[label])
    if len(classes) != shape[0]:
        raise ValueError("Incomplete .ts partition")
    return _source(
        matrix,
        FeatureAxis(values=np.arange(shape[1]), quantity="index", title="Channel index"),
        [f"{partition}:{i + 1}" for i in range(shape[0])],
        {"source_partition": [partition] * shape[0], "Ethanol level": classes},
        target_name="Ethanol level",
    )


PILOT_READERS: dict[str, Callable[[Path, str, tuple[int, int]], SherpaDataset]] = {
    DRYAD_CONTRACT: read_dryad_bench,
    JPL_CONTRACT: read_jpl_xy,
    ROD_CONTRACT: read_rod,
    TS_CONTRACT: read_ethanol_ts,
}
