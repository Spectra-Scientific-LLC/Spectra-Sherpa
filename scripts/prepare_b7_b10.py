#!/usr/bin/env python3
"""Prepare modeling tables from an already acquired Mendeley B7/B10 archive."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from spectra_sherpa.app.lib.export_artifact import build_export_artifact
from spectra_sherpa.app.lib.reference_artifacts import load_reference_artifact_registry
from spectra_sherpa.app.lib.reference_dataset_packages import package_import_projection
from spectra_sherpa.app.lib.sherpa_dataset import (
    DomainContext,
    SampleAxis,
    SherpaDataset,
    SpectralAxis,
    TargetContext,
)

MANIFEST = Path(__file__).with_name("b7_b10_sources.json")
READER = "brukeropus==1.4.3"


def source_manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def expected_files(manifest: dict) -> dict[str, tuple[int, str]]:
    """Reuse the native catalog's exact bytes and add the one extra source."""
    registry = load_reference_artifact_registry()
    package = package_import_projection(manifest["native_package_id"])
    files = {}
    for artifact_id in package["artifact_ids"]:
        artifact = registry.artifact(artifact_id).as_dict()
        (member,) = artifact["members"]
        files[member["path"]] = (artifact["expected_size_bytes"], artifact["sha256"])
    extra = manifest["additional_source"]
    if extra["filename"] in files:
        raise ValueError("The additional source now belongs to the native registry")
    files[extra["filename"]] = (extra["size_bytes"], extra["sha256"])
    return files


def read_transmittance(path: Path) -> tuple[np.ndarray, np.ndarray]:
    try:
        from brukeropus import OPUSFile
    except ImportError as exc:
        raise ValueError(f"Install {READER} in the environment used to run this script") from exc

    opus = OPUSFile(str(path))
    if opus.params.ins != "INVENIO-R" or opus.params.nss != 64 or opus.params.res != 4:
        raise ValueError(f"{path.name}: unexpected acquisition metadata")
    if opus.data_keys.count("t") != 1 or opus.t.label != "Transmittance":
        raise ValueError(f"{path.name}: expected one processed transmittance spectrum")
    spectrum = opus.t
    axis = np.asarray(spectrum.x, dtype=np.float64)
    values = np.asarray(spectrum.y, dtype=np.float64)
    if (
        spectrum.params.dxu != "WN"
        or axis.shape != (3069,)
        or values.shape != axis.shape
        or not np.all(np.isfinite(axis))
        or not np.all(np.diff(axis) < 0)
        or not np.all(np.isfinite(values) & (values > 0))
    ):
        raise ValueError(f"{path.name}: unexpected transmittance matrix or wavenumber axis")
    return axis, values


def assemble(source_dir: Path, manifest: dict) -> tuple[SherpaDataset, SherpaDataset, dict[str, str]]:
    expected = expected_files(manifest)
    rows = manifest["rows"]
    lots = [row["lot"] for row in rows]
    targets = [row["fuel_blend"] for row in rows]
    if (
        len(set(lots)) != len(rows)
        or Counter(targets) != {"B7": 10, "B10": 20}
        or Counter(row["source"] for row in rows) != Counter(expected.keys())
    ):
        raise ValueError("The publisher lot manifest does not match the 30 exact source files")

    paths: dict[str, Path] = {}
    for path in source_dir.rglob("*.0"):
        if path.name in expected and path.is_file():
            if path.name in paths:
                raise ValueError(f"More than one copy of {path.name}")
            paths[path.name] = path
    if missing := sorted(expected.keys() - paths.keys()):
        raise ValueError(f"Missing required source files: {', '.join(missing)}")

    digests = {}
    spectra = []
    axis = None
    # The reader requires paths. Give it only private copies of the verified bytes.
    with TemporaryDirectory(prefix="sherpa-b7-b10-") as temporary_dir:
        for name, (size, digest) in expected.items():
            with paths[name].open("rb") as source:
                payload = source.read(size + 1)
            if len(payload) != size:
                raise ValueError(f"{name}: size differs from the Mendeley V1 source")
            actual = hashlib.sha256(payload).hexdigest()
            if actual != digest:
                raise ValueError(f"{name}: SHA-256 differs from the Mendeley V1 source")
            digests[name] = actual
            (Path(temporary_dir) / name).write_bytes(payload)

        for row in rows:
            candidate_axis, values = read_transmittance(Path(temporary_dir) / row["source"])
            if axis is None:
                axis = candidate_axis
            elif not np.array_equal(candidate_axis, axis):
                raise ValueError(f"{row['source']}: wavenumber grid differs from the first spectrum")
            spectra.append(values)

    dataset = SherpaDataset(
        X=np.stack(spectra),
        feature_axis=SpectralAxis(values=axis, title="Wavenumber", units="cm^-1", quantity="wavenumber"),
        sample_axis=SampleAxis(
            labels=lots,
            sample_table={
                "sample_id": lots,
                "specimen_id": lots,
                "fuel_blend": targets,
                "brand": [row["brand"] for row in rows],
            },
        ),
        target=np.asarray(targets),
        target_context=TargetContext(
            target_name="fuel_blend",
            target_names=["fuel_blend"],
            target_type="categorical",
            n_classes=2,
            class_names=["B7", "B10"],
        ),
        title="B7/B10 processed transmittance",
        units="transmittance fraction",
        data_role="X_spectra",
        domain=DomainContext(
            technique="FTIR", measurement_mode="ATR", data_quantity="transmittance", instrument="Bruker Invenio-R"
        ),
    )
    ward_lots = manifest["ward_lots"]
    if (
        len(set(ward_lots)) != 9
        or set(ward_lots) - set(lots)
        or manifest["missing_ward_lot"] in ward_lots
        or Counter(targets[lots.index(lot)] for lot in ward_lots) != {"B7": 3, "B10": 6}
    ):
        raise ValueError("The partial-replication lot list must identify the nine shared lots")
    ward = dataset[[lots.index(lot) for lot in ward_lots], :]
    ward.title = "B7/B10 Ward partial replication · nine Invenio-R lots"
    return dataset, ward, digests


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_dir", type=Path, help="Folder containing the extracted Mendeley V1 originals")
    parser.add_argument("output_dir", type=Path, help="Directory in which to save the generated tables")
    args = parser.parse_args(argv)
    try:
        manifest = source_manifest()
        full, ward, digests = assemble(args.source_dir, manifest)
        tables = {
            "b7-b10-processed-transmittance.csv": full,
            "b7-b10-ward-partial-nine-lots.csv": ward,
        }
        outputs = {}
        for filename, dataset in tables.items():
            artifact = build_export_artifact(dataset, filename=filename, format="portable_csv")
            outputs[filename] = artifact["content"].encode("utf-8")
        receipt = {
            "source_doi": manifest["source_doi"],
            "source_url": manifest["source_url"],
            "source_license": manifest["license"],
            "label_authority": manifest["label_authority"],
            "reader": READER,
            "signal": "stored OPUS result transmittance, fraction",
            "instrument": "Bruker Invenio-R",
            "source_sha256": digests,
            "replication_paper": manifest["replication_paper"],
            "replication_scope": "partial",
            "ward_lots": manifest["ward_lots"],
            "missing_ward_lot": manifest["missing_ward_lot"],
            "output_sha256": {name: hashlib.sha256(content).hexdigest() for name, content in outputs.items()},
        }
        outputs["b7-b10-provenance.json"] = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode("utf-8")
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for name, content in outputs.items():
            path = args.output_dir / name
            if path.exists() and path.read_bytes() != content:
                raise ValueError(f"Refusing to overwrite {path}; choose an empty output directory")
        for name, content in outputs.items():
            (args.output_dir / name).write_bytes(content)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Saved the 30-lot table, nine-lot Ward subset and provenance in {args.output_dir}")


if __name__ == "__main__":
    main()
