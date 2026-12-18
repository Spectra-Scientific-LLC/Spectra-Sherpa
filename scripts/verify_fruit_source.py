"""Compare the pinned Mendeley v1 download with a Fruit PCR full-evidence JSON export.

Run with the ZIP from https://data.mendeley.com/datasets/k55b8mvs84/1 and the
single-run export. No vendor executable or network access is needed.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import statistics
import struct
import xml.etree.ElementTree as ET
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

PACK = Path(__file__).resolve().parents[1] / "src/spectra_sherpa/data/release_reference_datasets"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def member(archive, suffix, digest):
    (name,) = [item for item in archive.namelist() if item.endswith(suffix)]
    require(archive.getinfo(name).file_size < 20_000_000, "Unexpected provider file size")
    data = archive.read(name)
    require(hashlib.sha256(data).hexdigest() == digest, "Provider checksum mismatch")
    return ZipFile(BytesIO(data))


def verify_workbook(book, rows, wavelengths):
    strings = ["".join(item.itertext()) for item in ET.fromstring(book.read("xl/sharedStrings.xml"))]
    sheets = ET.fromstring(book.read("xl/workbook.xml")).findall(".//{*}sheet")
    require([s.get("name") for s in sheets] == ["Calibration Set", "Prediction Set"], "Workbook layout changed")
    for index, (part, group) in enumerate([("train", rows[:200]), ("test", rows[200:])], 1):
        xml = ET.fromstring(book.read(f"xl/worksheets/sheet{index}.xml"))
        cells = []
        for row in xml.findall(".//{*}row"):
            cells.append(
                [
                    strings[int(c.findtext("{*}v"))] if c.get("t") == "s" else c.findtext("{*}v")
                    for c in row.findall("{*}c")
                ]
            )
        header, *values = cells
        require(header[1] == "Water Content (%)" and header[3:] == wavelengths, "Target or wavelength mismatch")
        for raw, bundled in zip(values, group, strict=True):
            require(
                raw[0] == bundled["sample_meta.sample_id"] and bundled["sample_meta.source_partition"] == part,
                "Specimen or assignment mismatch",
            )
            require(float(raw[1]) == float(bundled["Water content"]), "Water response mismatch")
            require(
                all(float(v) == float(bundled[k]) for k, v in zip(wavelengths, raw[3:], strict=True)),
                "Absorbance mismatch",
            )


def project_predictions(project, source, ids):
    calibration = ET.fromstring(project.read(source["calibration"]))
    prediction = ET.fromstring(project.read(source["prediction"]))
    meta = {v.get("key"): v.text for v in prediction.findall("metadata/v")}
    require(calibration.get("name") == "RAW_CAL_WC" and prediction.get("name") == "RAW_PRED_WC", "Wrong model")
    require(
        meta["usedmodel"] == Path(source["calibration"]).stem and meta["usedmodeltype"] == "pcr", "Model link mismatch"
    )
    require(meta["components"] == "5" and meta["center"] == "1", "Component or centering mismatch")

    def matrix(name, shape):
        node = prediction.find(f".//matrix[@name='{name}']")
        require(node.get("size") == shape, "Matrix layout changed")
        data = node.find("data")
        content = project.read(data.get("path").replace(chr(92), "/"))
        count = math.prod(int(x) for x in shape.split(","))
        return [v.text.split("\t") for v in node.find("headers")], struct.unpack_from(
            f"<{count}f", content, int(data.get("offset"))
        )

    # Only the project collapses the double space in the 17 Bitter Gourd labels.
    project_ids = [name.replace("Bitter Gourd  ", "Bitter Gourd ") for name in ids]
    require(len(set(project_ids)) == 100, "Ambiguous project IDs")
    headers, values = matrix("Y Predicted", "100,1,5")
    require(
        headers[0] == project_ids and headers[1] == ["Water Content (%)"] and headers[2][-1] == "PC-5",
        "Prediction axis mismatch",
    )
    predicted = values[4::5]
    require(
        hashlib.sha256(struct.pack("<100f", *predicted)).hexdigest() == source["predictions_float32_le_sha256"],
        "Prediction vector changed",
    )
    labels, diagnostics = matrix("Prediction diagnostics", "5,9,1")
    require(
        labels[0][-1] == "PC-5" and labels[1][5] == "Correlation" and diagnostics[41] == source["correlation"],
        "Correlation mismatch",
    )
    return predicted


def verify(archive, export):
    expected = (PACK / "expected-results.json").read_bytes()
    require(
        hashlib.sha256(expected).hexdigest()
        == json.loads((PACK / "examples.json").read_bytes())["expected_results_sha256"],
        "Claim checksum mismatch",
    )
    (claim,) = [
        c for d in json.loads(expected)["datasets"] for c in d["claims"] if c["id"] == "kusumiyati-2021-raw-water-pcr"
    ]
    source = claim["source"]
    bundle = PACK / source["bundled_file"]
    require(hashlib.sha256(bundle.read_bytes()).hexdigest() == source["sha256"], "Bundle checksum mismatch")
    with bundle.open(encoding="utf8") as stream:
        next(stream)
        reader = csv.DictReader(stream)
        rows = list(reader)
    require(len(rows) == 300 and len({r["sample_meta.sample_id"] for r in rows}) == 300, "Expected 300 unique fruits")
    with ZipFile(archive) as outer:
        with member(outer, ".xlsx", source["workbook_sha256"]) as book:
            verify_workbook(book, rows, reader.fieldnames[1:230])
        ids = [r["sample_meta.sample_id"] for r in rows[200:]]
        with member(outer, ".unsb", source["project_sha256"]) as project:
            reference = project_predictions(project, source, ids)
    (run,) = json.loads(export.read_bytes())["runs"]
    receipt = run["validation_summary"]["fruit_comparison"]
    require(receipt["claim_id"] == claim["id"] and receipt["claim_revision"] == claim["revision"], "Different claim")
    comparison = run["results_summary"]["eval_1"]["comparison"]
    require(
        comparison["metadata"]["sample_ids"] == ids == [row["sample"] for row in comparison["data"]],
        "Prediction identity mismatch",
    )
    y = [float(row["Water content"]) for row in rows[200:]]
    require([row["reference"] for row in comparison["data"]] == y, "Prediction response mismatch")
    delta = max(abs(v - row["predicted"]) for v, row in zip(reference, comparison["data"], strict=True))
    stats = comparison["statistics"]["targets"][0]["metrics"]
    return {
        "workbook_rows": len(rows),
        "matched_absorbances": len(rows) * 229,
        "prediction_count": len(ids),
        "max_absolute_prediction_difference_pp": delta,
        "provider_r": source["correlation"],
        "sample_sd_over_rmsep": statistics.stdev(y) / stats["rmse"],
        "sample_sd_over_sep": statistics.stdev(y) / stats["sep"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("export", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.archive, args.export), indent=2))
