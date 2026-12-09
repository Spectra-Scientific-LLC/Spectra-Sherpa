import csv
from pathlib import Path

import numpy as np
import pytest
from openpyxl import Workbook

from spectra_sherpa.io.reference_pilots import (
    read_congo_red,
    read_ethanol_ts,
    read_howe_uvvis,
    read_uea_classification_ts,
)


def _partition(path: Path, problem: str, codes: str, body: str) -> Path:
    path.write_text(
        f"@problemName {problem}\n"
        "@timeStamps false\n@missing false\n@univariate true\n"
        "@equalLength true\n@seriesLength 3\n"
        f"@classLabel true {codes}\n@data\n{body}\n",
        encoding="utf-8",
    )
    return path


def test_registered_ts_preserves_archive_codes_and_partition_identity(tmp_path):
    path = _partition(tmp_path / "example.ts", "Example", "1 Red", "1,2,3:1\n3,2,1:Red")
    train = read_uea_classification_ts(path, "Example:TRAIN", (2, 3))
    test = read_uea_classification_ts(path, "Example:TEST", (2, 3))

    np.testing.assert_array_equal(train.X, [[1, 2, 3], [3, 2, 1]])
    assert train.target.tolist() == ["1", "Red"]
    assert train.sample_axis.sample_table["source_partition"] == ["TRAIN", "TRAIN"]
    assert set(train.sample_axis.labels).isdisjoint(test.sample_axis.labels)
    assert train.feature_axis.quantity == "index"
    assert train.feature_axis.units is None


@pytest.mark.parametrize("body", ["1,2,inf:1", "1,2:1", "1,2,3:C", "1,2,3:1\n1,2,3:1"])
def test_registered_ts_rejects_invalid_rows(tmp_path, body):
    path = _partition(tmp_path / "example.ts", "Example", "1 2", body)
    with pytest.raises(ValueError):
        read_uea_classification_ts(path, "Example:TRAIN", (1, 3))


def test_registered_ethanol_ts_preserves_legacy_labels_and_ids(tmp_path):
    path = _partition(tmp_path / "example.ts", "EthanolLevel", "1 2 3 4", "1,2,3:4")
    dataset = read_ethanol_ts(path, "TEST", (1, 3))
    assert dataset.target.tolist() == ["E45"]
    assert dataset.sample_axis.labels == ["TEST:1"]


def test_howe_uvvis_keeps_rows_and_aligned_properties_on_complete_axis(tmp_path):
    path = tmp_path / "mixtures.csv"
    properties = ["Volume", "Bromide", "Fluopyram", "Diflufenican", "Mesosulfuron", "Port", "Season", "Soil", "Storm"]
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow([*properties, *np.arange(200, 752.5, 2.5)])
        writer.writerow([4, 2, 1, 0, 0, "5", "Summer", "Loam", "s1", "NaN", *range(215), *(["NaN"] * 5)])
        writer.writerow([6, 3, 1, 0, 0, "7", "Winter", "Sand", "s2", 20, *range(1, 216), *(["NaN"] * 5)])

    result = read_howe_uvvis(path, "complete-channels", (2, 215))

    assert result.shape == (2, 215)
    assert result.feature_axis.quantity == "wavelength"
    assert result.feature_axis.units == "nm"
    assert result.units == "absorbance"
    np.testing.assert_array_equal(result.feature_axis.values, np.arange(202.5, 740, 2.5))
    np.testing.assert_array_equal(result.X[1], np.arange(1, 216))
    assert result.sample_axis.sample_table["Bromide"] == [2.0, 3.0]
    assert result.sample_axis.sample_table["Storm"] == ["s1", "s2"]
    assert result.target is None


def test_congo_red_reads_only_the_measured_spectra_block(tmp_path):
    path = tmp_path / "indicator.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "spectrum"
    sheet.append([None, "pH=1.89", "pH=12.21", None])
    for wavelength in range(250, 801):
        sheet.append([wavelength, wavelength / 1000, wavelength / 2000, 999])
    workbook.create_sheet("Other calculation")
    workbook.save(path)
    workbook.close()

    result = read_congo_red(path, "spectrum", (2, 551))

    assert result.shape == (2, 551)
    assert result.feature_axis.units == "nm"
    assert result.units == "absorbance"
    assert result.sample_axis.sample_table["pH"] == [1.89, 12.21]
    np.testing.assert_array_equal(result.X[1], np.arange(250, 801) / 2000)
