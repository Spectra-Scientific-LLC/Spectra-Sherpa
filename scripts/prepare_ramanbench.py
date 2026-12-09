"""Prepare the pinned RamanBench pilot as offline SpectraSherpa imports."""

import argparse
import csv
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np
import pyarrow.parquet as parquet
from spectra_sherpa.app.lib.export_artifact import build_export_artifact
from spectra_sherpa.app.lib.sherpa_dataset import (
    DomainContext,
    SampleAxis,
    SherpaDataset,
    SpectralAxis,
    TargetContext,
)
from spectra_sherpa.io import ingest

SOURCE_DIGESTS = {
    "rod.zip": "adc56ad40b9eefffb437c3ea3e79c9068276bafa75b682e962a578d44d4c8e48",
    "raspi.parquet": "9b89b6d4a66206950d5e069a6fab7350e9243d7354716404b776bd5f85ba512a",
    "RaSPI_metadata.tab": "c5a8bbb9d646403f09204cb8ffb86f45b9fc6b998c564901b0045b17f0d99444",
    "RaSPI_processed.tab": "fa7886b3f872a7f4822208028f8b6b84035d0c6986cfa2defb9827a8c9c6d449",
    "publisher-oil.csv": "c426967faac3005b1145385d5f8da5bfa85078084f7c5931b30a9bf9fcb11758",
    "ramanbench-oil.parquet": "49ab3cb74ab7bcb1f74891043ad8ce91b182a2d08716ded2b63cf94e70d4ab4e",
}
PLASTIC_CLASSES = (
    "acrylonitrile butadiene styrene",
    "nylon",
    "poly (methyl methacrylate)",
    "polycarbonate",
    "polyester",
    "polyethylene",
    "polyethylene terephthalate",
    "polyoxymethylene",
    "polypropylene",
    "polystyrene",
    "polytetrafluoroethylene",
    "polyurethane",
    "polyvinyl chloride",
    "silicone",
)
MEASURED_LOOP = re.compile(
    r"^loop_\s*\n_raman_spectrum\.raman_shift[ \t]*\n_raman_spectrum\.intensity[ \t]*\n" r"((?:(?!loop_|_)[^\n]+\n)+)",
    re.MULTILINE,
)


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def table(path, delimiter):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.reader(stream, delimiter=delimiter, strict=True))


def mirror_table(path):
    source = parquet.read_table(path)
    columns = source.column_names
    require(columns[-2:] == ["_group_id", "target"], f"Unexpected RamanBench columns in {path.name}")
    axis = np.array([float(name) for name in columns[:-2]])
    values = np.column_stack([source[name].to_numpy() for name in columns[:-2]])
    return axis, values, source["_group_id"].to_pylist(), source["target"].to_pylist()


def save_view(output, name, matrix, axis, labels, fields, target, context):
    require(len(labels) == len(set(labels)), f"Duplicate observation IDs in {name}")
    data = SherpaDataset(
        X=matrix,
        feature_axis=SpectralAxis(values=axis, quantity="raman_shift", title="Raman shift", units="cm-1"),
        sample_axis=SampleAxis(labels=labels, sample_table={"sample_id": labels, **fields}),
        domain=DomainContext(technique="Raman"),
        data_role="X_spectra",
        title=name,
        target=np.asarray(target) if target is not None else None,
        target_context=context,
    )
    output_file = output / f"{name}.csv"
    artifact = build_export_artifact(data, filename=output_file.name, format="portable_csv")
    output_file.write_bytes(str(artifact["content"]).encode("utf-8"))
    reread = ingest(output_file).assets[0].dataset
    np.testing.assert_array_equal(reread.X, matrix)
    np.testing.assert_array_equal(reread.feature_axis.values, axis)
    np.testing.assert_array_equal(reread.target, data.target)
    require(reread.feature_axis.units == data.feature_axis.units, f"Changed axis units in {name}")
    require(reread.feature_axis.quantity == "raman_shift", f"Changed axis quantity in {name}")
    require(reread.domain.technique == "Raman", f"Changed technique in {name}")
    require(reread.sample_axis.sample_table == data.sample_axis.sample_table, f"Changed metadata in {name}")
    return {
        "filename": output_file.name,
        "sha256": sha256(output_file),
        "shape": list(data.shape),
        "raman_shift_cm-1": [float(axis[0]), float(axis[-1])],
    }


def rod_value(text, tag):
    match = re.search(rf"^{re.escape(tag)}[ \t]+([^\r\n]+)", text, re.MULTILINE)
    return match[1].strip().strip("'\"") if match else None


def prepare_rod(inputs, output):
    grids = defaultdict(list)
    with ZipFile(inputs / "rod.zip") as archive:
        for member in sorted(archive.namelist()):
            if not re.fullmatch(r"[0-9]{7}\.rod", member):
                continue
            text = archive.read(member).decode("utf-8")
            measured = MEASURED_LOOP.search(text)
            if measured is None:
                continue
            pairs = []
            for line in measured[1].splitlines():
                if not line.strip() or line.startswith(("#", ";")):
                    break
                pairs.append(tuple(float(part) for part in line.split()))
            axis, values = zip(*pairs, strict=True)
            require(all(np.isfinite(axis)) and all(np.isfinite(values)), f"Nonfinite Raman data in {member}")
            native_axis = np.array(axis)
            require(
                len(axis) > 1 and (np.all(np.diff(native_axis) > 0) or np.all(np.diff(native_axis) < 0)),
                f"Non-monotonic Raman shift in {member}",
            )
            code = Path(member).stem
            require(rod_value(text, "_rod_database.code") == code, f"ROD filename/code mismatch in {member}")
            grids[axis].append(
                {
                    "code": code,
                    "values": values,
                    "mineral": rod_value(text, "_chemical_name_mineral"),
                    "formula": rod_value(text, "_chemical_formula_sum"),
                    "laser": rod_value(text, "_raman_measurement_device.excitation_laser_wavelength"),
                    "source": rod_value(text, "_chemical_compound_source"),
                }
            )
    require(sum(map(len, grids.values())) == 1115, "Unexpected number of measured ROD records")
    selected = sorted(grids.items(), key=lambda item: (-len(item[1]), item[1][0]["code"]))[:10]
    require(sum(len(rows) for _, rows in selected) == 219, "Unexpected ROD pilot population")
    results = []
    for axis, rows in selected:
        codes = [row["code"] for row in rows]
        fields = {
            "ROD record": codes,
            "Mineral name": [row["mineral"] for row in rows],
            "Chemical formula": [row["formula"] for row in rows],
            "Reported laser (nm)": [row["laser"] for row in rows],
            "Compound source": [row["source"] for row in rows],
        }
        receipt = save_view(
            output, f"rod-{len(axis)}-{codes[0]}", [row["values"] for row in rows], axis, codes, fields, None, None
        )
        receipt["rod_ids"] = codes
        results.append(receipt)
    return results


def prepare_raspi(inputs, output):
    axis, matrix, groups, targets = mirror_table(inputs / "raspi.parquet")
    header, *rows = table(inputs / "RaSPI_processed.tab", "\t")
    fields, *metadata = table(inputs / "RaSPI_metadata.tab", "\t")
    by_spectrum = {row[0]: dict(zip(fields, row, strict=True)) for row in metadata}
    require(len(by_spectrum) == len(rows) == 402, "Unexpected RaSPI source population")
    np.testing.assert_array_equal(axis, [float(value) for value in header[1:]])
    candidates = defaultdict(list)
    for label, *spectrum in rows:
        specimen = re.sub(r"[a-z]+$", "", label)
        values = np.array(spectrum, dtype=np.float32)
        candidates[specimen, values.tobytes()].append(label)
    ids = []
    for values, specimen, target in zip(matrix, groups, targets, strict=True):
        labels = candidates[specimen, values.astype(np.float32).tobytes()]
        require(len(labels) == 1, f"RaSPI spectrum could not be matched uniquely for {specimen}")
        label = labels.pop()
        require(
            by_spectrum[label]["Plastic Type"] == PLASTIC_CLASSES[int(target)],
            f"RaSPI class differs from publisher metadata for {label}",
        )
        ids.append(label)
    require(matrix.shape == (396, 3725) and len(set(ids)) == 396, "Unexpected RamanBench RaSPI population")
    results = []
    for laser in sorted({by_spectrum[label]["Laser (nm)"] for label in ids}):
        positions = [i for i, label in enumerate(ids) if by_spectrum[label]["Laser (nm)"] == laser]
        labels = [ids[i] for i in positions]
        sample_fields = {key: [by_spectrum[label][key] or None for label in labels] for key in fields[1:]}
        sample_fields["group_id"] = [groups[i] for i in positions]
        target_values = sample_fields.pop("Plastic Type")
        context = TargetContext(target_name="Plastic Type", target_type="categorical")
        results.append(
            save_view(
                output,
                f"raspi-reported-laser-{laser}",
                matrix[positions],
                axis,
                labels,
                sample_fields,
                target_values,
                context,
            )
        )
    return {"views": results, "excluded_publisher_ids": sorted(set(by_spectrum) - set(ids))}


def european_number(text):
    return float(text.strip().removesuffix("%").replace(",", "."))


def prepare_oil(inputs, output):
    axis, matrix, groups, targets = mirror_table(inputs / "ramanbench-oil.parquet")
    header, *rows = table(inputs / "publisher-oil.csv", ";")
    require(matrix.shape == (605, 710), "Unexpected RamanBench oil shape")
    np.testing.assert_array_equal(axis, [european_number(value) for value in header[9:]])
    np.testing.assert_array_equal(matrix, [[european_number(value) for value in row[9:]] for row in rows])
    np.testing.assert_array_equal(targets, [european_number(row[3]) for row in rows])
    require(groups == [f"{row[0]}_{row[3]}" for row in rows], "RamanBench oil group identity mismatch")
    labels = [f"Oil {row[0]}-{row[1]}-{row[2]}" for row in rows]
    fields = {name: [row[i] for row in rows] for i, name in enumerate(header[:9]) if i != 3}
    for key in ("Sunflower (%)", "Tps(ms)", "Scans", "P(mW)"):
        fields[key] = [european_number(value) for value in fields[key]]
    fields["group_id"] = groups
    context = TargetContext(target_name="EVOO (%)", target_type="continuous", target_units="%")
    return save_view(output, "olive-sunflower-oil", matrix, axis, labels, fields, targets, context)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, help="Directory containing the six pinned source files")
    parser.add_argument("output", type=Path, help="New directory for portable CSV files and their derivation receipt")
    args = parser.parse_args()
    for name, digest in SOURCE_DIGESTS.items():
        require(sha256(args.inputs / name) == digest, f"Unexpected source bytes for {name}")
    require(not args.output.exists(), "Output directory already exists")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as temporary:
        output = Path(temporary) / "batch"
        output.mkdir()
        receipt = {
            "source_sha256": SOURCE_DIGESTS,
            "rod": prepare_rod(args.inputs, output),
            "raspi": prepare_raspi(args.inputs, output),
            "oil": prepare_oil(args.inputs, output),
        }
        (output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        output.rename(args.output)


if __name__ == "__main__":
    main()
