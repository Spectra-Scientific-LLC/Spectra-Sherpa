#!/usr/bin/env python3
"""Prepare publication reference tables from already downloaded source files.

Where a study publishes a split, rows are written training first, then test.
"""

from __future__ import annotations

import argparse
import hashlib
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from spectra_sherpa.app.lib.export_artifact import build_export_artifact
from spectra_sherpa.app.lib.sherpa_dataset import (
    DomainContext,
    FeatureAxis,
    SampleAxis,
    SherpaDataset,
    SpectralAxis,
    TargetContext,
)

# Exact files reviewed for this preparation. Names are relative to the source folder.
SOURCES = {
    "PHBV_Fermentation_ATR-FTIR_and_HPLC_Dataset.xlsx": (
        "a115502d85d28d9cb5ac59a7571a3de0043f397a84305e5131d4bd045f283e00"
    ),
    "RC01_nearest_matched.csv": "a65680d19c931cae0e99dc8e2c93d7fd892adaf9ad5091331a99bae8a7f7b59b",
    "RC02_nearest_matched.csv": "704f20e0996de9f8152bcdba1f0db0af8ec03865032e278c0608e7221563c5f4",
    "sugar.xlsx": "838d5f495dd83c54573858fbc46992a035352a9a1e5ab55bf9d2f17960ae21dc",
    "data_combinations_1_to_7.mat": "006680564ec3f738bc597e92119fc6e15d746d7f2517f4d8d46b76794c290b6e",
    "ftir_spectra.csv": "1f056bd16590365e177596973dd03701f021151440e7dc178c00b819fa611370",
    "reference_properties.csv": "acb21fd3e60c0b974dfa8d7c1ea497f6c2a477d349b2c1e4d414e58d9322601b",
    "legacy_cv_sample_order.csv": "e2fb03ecf5adcc97c1e8b679b9e7ce52b1ebefe40c7c2ea32c47c9d18e2ee99b",
    "PLS_PublicationData.xlsx": "7af642e483e939fa2f96745233d402c08d87ce3e93dfe6f1a1d44eade343313d",
    "chemistry.csv": "93a76fb8dc222c040a5c8485c05e0f54f562c0a487945f23b15a8f9307f9db9d",
    "mir.csv": "0e48eb6dce30e30ace9dd329541e1c222fe587efb8a9b329b649e783596ac8c3",
    "nir.csv": "f3dfd263c714842a828c52a347796422141f64091657d67f6041ca1ff96061c5",
}


def source(folder: Path, name: str) -> Path:
    path = folder / name
    if hashlib.sha256(path.read_bytes()).hexdigest() != SOURCES[name]:
        raise ValueError(f"{name}: SHA-256 differs from the reviewed source")
    return path


def _dataset(x, axis, table, target, context, *, title, technique, optical, units="absorbance") -> SherpaDataset:
    roles = table.get("source_partition") or ["train"] * len(target)
    order = sorted(range(len(roles)), key=lambda i: ("train", "validation", "test").index(roles[i]))
    x, target = np.asarray(x, dtype=np.float64)[order], np.asarray(target)[order]
    table = {name: [values[i] for i in order] for name, values in table.items()}
    return SherpaDataset(
        X=x,
        feature_axis=optical(np.asarray(axis, dtype=np.float64)),
        sample_axis=SampleAxis(labels=list(table["sample_id"]), sample_table=table),
        target=target,
        target_context=context,
        title=title,
        units=units,
        data_role="X_spectra",
        domain=DomainContext(technique=technique),
    )


def _wavenumber(values):
    return SpectralAxis(values=values, title="Wavenumber", units="cm^-1")


def _wavelength(values):
    return SpectralAxis(values=values, title="Wavelength", units="nm")


def phbv(folder: Path) -> SherpaDataset:
    """Three fed-batch fermentations. The batch is the published training, validation or test assignment."""
    path = source(folder, "PHBV_Fermentation_ATR-FTIR_and_HPLC_Dataset.xlsx")
    spectra, fructose, batches, roles, names = [], [], [], [], []
    axis = None
    for batch, role in (("DB", "train"), ("DC", "validation"), ("DD", "test")):
        sheet = pd.read_excel(path, sheet_name=batch, header=None)
        candidate = sheet.iloc[1, 6:].to_numpy(dtype=float)
        if axis is not None and not np.array_equal(axis, candidate):
            raise ValueError(f"{batch}: wavenumber grid differs")
        axis = candidate
        values = sheet.iloc[2:].to_numpy(dtype=float)
        spectra.append(values[:, 6:])
        fructose.extend(values[:, 0])
        batches += [batch] * len(values)
        roles += [role] * len(values)
        names += [f"{batch}-{i:02d}" for i in range(1, len(values) + 1)]
    if (roles.count("train"), roles.count("validation"), roles.count("test")) != (72, 19, 72):
        raise ValueError("PHBV batches no longer hold 72, 19 and 72 spectra")
    return _dataset(
        np.vstack(spectra),
        axis,
        {"sample_id": names, "batch": batches, "source_partition": roles},
        np.asarray(fructose),
        TargetContext(target_name="Fructose", target_names=["Fructose"], target_type="continuous", target_units="g/L"),
        title="PHBV fermentation · ATR-FTIR",
        technique="FTIR",
        optical=_wavenumber,
    )


def _classes(name: str, labels: Sequence[str]) -> TargetContext:
    names = sorted(set(labels))
    return TargetContext(
        target_name=name, target_names=[name], target_type="categorical", n_classes=len(names), class_names=names
    )


def _require_whole_specimens(specimens: list[str], roles: list[str], expected: int) -> None:
    members = {part: {s for s, r in zip(specimens, roles, strict=True) if r == part} for part in ("train", "test")}
    if len(set(specimens)) != expected or members["train"] & members["test"]:
        raise ValueError(f"Expected {expected} specimens, each wholly in training or test")


def sugar(folder: Path) -> SherpaDataset:
    """The authors' ClassTrain and ClassTest sheets: 124 spectra of 12 sugars."""
    book = pd.ExcelFile(source(folder, "sugar.xlsx"))
    sheets = [book.parse(name) for name in ("ClassTrain", "ClassTest")]
    if [len(sheet) for sheet in sheets] != [85, 39] or list(sheets[0].columns) != list(sheets[1].columns):
        raise ValueError("Expected 85 training and 39 test spectra on one wavelength grid")
    data = pd.concat(sheets, ignore_index=True)
    axis = data.columns[1:-1].astype(float).to_numpy()
    order = np.argsort(axis)
    names = data["Sample"].str.upper().tolist()
    roles = ["train"] * 85 + ["test"] * 39
    specimens = [name.split("_")[0] for name in names]
    _require_whole_specimens(specimens, roles, 12)
    origin = data.iloc[:, -1].str.strip().str.capitalize().tolist()
    return _dataset(
        data.iloc[:, 1:-1].to_numpy(dtype=float)[:, order],
        axis[order],
        {"sample_id": names, "specimen_id": specimens, "source_partition": roles},
        origin,
        _classes("Sugar source", origin),
        title="Beet and cane sugar · UV-Vis-NIR",
        technique="UV-Vis",
        optical=_wavelength,
    )


def river(folder: Path) -> SherpaDataset:
    """Total nitrogen for both sensors, 200-349 nm, with the authors' seeded 70/30 split and five time blocks."""
    from sklearn.model_selection import train_test_split

    every = [str(w) for w in range(200, 800)]
    bands = [str(w) for w in range(200, 350)]  # the range the authors use for total nitrogen
    frames = []
    for site in ("RC01", "RC02"):
        frame = pd.read_csv(source(folder, f"{site}_nearest_matched.csv"))
        frame["site"] = site
        frame[every] = frame[every].apply(pd.to_numeric, errors="coerce")
        frames.append(frame)
    data = pd.concat(frames, ignore_index=True).dropna(subset=[*every, "TN (mg/L)"]).reset_index(drop=True)
    if len(data) != 2978:
        raise ValueError("Expected 2,978 spectra with a total nitrogen value")
    train, _test = train_test_split(np.arange(len(data)), test_size=0.3, random_state=42)
    roles = np.full(len(data), "test", dtype=object)
    roles[train] = "train"
    time = pd.to_datetime(data["Station_time"])
    seconds = time.to_numpy().astype("datetime64[s]").astype(np.int64)
    edges = np.quantile(seconds, np.linspace(0, 1, 6))
    block = np.clip(np.searchsorted(edges, seconds, side="right") - 1, 0, 4) + 1
    stamp = time.dt.strftime("%Y-%m-%dT%H:%M")
    return _dataset(
        data[bands].to_numpy(dtype=float),
        [float(b) for b in bands],
        {
            "sample_id": [f"{s}-{i:04d}" for i, s in enumerate(data["site"], start=1)],
            "station_time": stamp.tolist(),
            "site": data["site"].tolist(),
            "time_block": [f"block-{b}" for b in block],
            "source_partition": roles.tolist(),
        },
        data["TN (mg/L)"].to_numpy(dtype=float),
        TargetContext(
            target_name="Total nitrogen",
            target_names=["Total nitrogen"],
            target_type="continuous",
            target_units="mg/L",
        ),
        title="River water total nitrogen · UV-Vis",
        technique="UV-Vis",
        optical=_wavelength,
    )


def _continuous(names: list[str], units: Sequence[str | None]) -> TargetContext:
    single = units[0] if len(set(units)) == 1 else None
    return TargetContext(
        target_name=names[0] if len(names) == 1 else None,
        target_names=names,
        target_type="continuous",
        target_units=single,
        target_units_by_name=(
            None if single else {name: unit for name, unit in zip(names, units, strict=True) if unit} or None
        ),
    )


def probe(folder: Path) -> SherpaDataset:
    """Sixteen solvent mixtures measured on seven spectrometer and probe combinations."""
    from scipy.io import loadmat

    data = loadmat(source(folder, "data_combinations_1_to_7.mat"), squeeze_me=True)

    def matrix(prefix: str) -> np.ndarray:
        (name,) = [key for key in data if key.startswith(prefix)]
        return np.asarray(data[name], dtype=float)

    axis = matrix("A_xdata")
    solvents = ("acetone", "ethanol", "ethyl_acetate")
    spectra, target = [], []
    table: dict[str, list[str]] = {
        name: [] for name in ("sample_id", "specimen_id", "combination", "transfer_standard", "source_partition")
    }
    standards = {1, 2, 3, 7}  # the four mixtures the paper uses to link two instruments
    for combination, letter in enumerate("ABCDEFG", start=1):
        # Three files store the same grid rounded to 7 digits.
        if not np.allclose(matrix(f"{letter}_xdata"), axis, rtol=0.0, atol=1e-4):
            raise ValueError(f"Combination {combination}: wavenumber grid differs")
        offset = 0
        for role, key in (("train", "calib"), ("test", "test")):
            block = matrix(f"{letter}_{key}_data")
            values = np.column_stack([np.asarray(data[f"{key}_{solvent}"], dtype=float) for solvent in solvents])
            if len(block) != len(values):
                raise ValueError(f"Combination {combination}: spectra and reference values differ in number")
            spectra.append(block)
            target.append(values)
            for i in range(1, len(block) + 1):
                mixture = offset + i
                table["sample_id"].append(f"C{combination}-M{mixture:02d}")
                table["specimen_id"].append(f"M{mixture:02d}")
                table["combination"].append(f"combination-{combination}")
                table["transfer_standard"].append("yes" if mixture in standards else "no")
                table["source_partition"].append(role)
            offset += len(block)
    if len(table["sample_id"]) != 112 or table["source_partition"].count("train") != 70:
        raise ValueError("Expected 10 calibration and 6 test mixtures on 7 combinations")
    return _dataset(
        np.vstack(spectra),
        axis,
        table,
        np.vstack(target),
        _continuous(["Acetone", "Ethanol", "Ethyl acetate"], ["% w/w"] * 3),
        title="Solvent mixtures on seven probe set-ups · ATR-FTIR",
        technique="FTIR",
        optical=_wavenumber,
    )


FUEL_TARGETS = {
    "T10": "°C",
    "T90": "°C",
    "Density": None,
    "Viscosity at -20 °C": None,
    "Viscosity at -40 °C": None,
}


def _fuel(folder: Path, *, freezing: bool) -> SherpaDataset:
    """Jet-fuel blends in the authors' cross-validation order."""
    order = pd.read_csv(source(folder, "legacy_cv_sample_order.csv"), encoding="utf-8-sig")
    reference = pd.read_csv(source(folder, "reference_properties.csv"), encoding="utf-8-sig").set_index("Sample_ID")
    reference = reference.loc[order["Sample_ID"]]
    if freezing:
        reference = reference[reference["Freezing_Point"].notna()]
    names = reference["sample"].tolist()
    spectra = pd.read_csv(source(folder, "ftir_spectra.csv"), encoding="utf-8-sig").set_index("sample").loc[names]
    if spectra.shape != (33 if freezing else 50, 2385) or len(set(names)) != len(names):
        raise ValueError("Expected 50 fuel blends on 2,385 channels, 33 of them with a freezing point")
    if freezing:
        columns, context = ["Freezing_Point"], _continuous(["Freezing point"], ["°C"])
    else:
        columns = ["T10", "T90", "Density", "Viscosity -20", "Viscosity -40"]
        context = _continuous(list(FUEL_TARGETS), list(FUEL_TARGETS.values()))
    return _dataset(
        spectra.to_numpy(dtype=float),
        [float(str(name).removeprefix("wn_")) for name in spectra.columns],
        {"sample_id": names, "blend": reference.index.tolist()},
        np.squeeze(reference[columns].to_numpy(dtype=float)),
        context,
        title="Aviation fuel freezing point · ATR-FTIR" if freezing else "Aviation fuel properties · ATR-FTIR",
        technique="FTIR",
        optical=_wavenumber,
    )


def fuel(folder: Path) -> SherpaDataset:
    return _fuel(folder, freezing=False)


def fuel_freezing(folder: Path) -> SherpaDataset:
    return _fuel(folder, freezing=True)


def stream_doc(folder: Path) -> SherpaDataset:
    """The 139 lab-measured samples and 85 predictors of the authors' combined stream model."""
    book = pd.ExcelFile(source(folder, "PLS_PublicationData.xlsx"))
    data = book.parse("Data")
    data = data[(data["ExcludedForTraining"] == "NO") & data["LabDOC"].notna()]
    listing = book.parse("Combined PLS Results", header=None)[0].dropna().astype(str).tolist()
    variables = listing[listing.index("Training Set Variable") + 2 :]
    if len(data) != 139 or len(variables) != 85 or data["SampleID"].duplicated().any():
        raise ValueError("Expected 139 named samples and 85 predictors")
    readable = {
        "Turb700_730_S1": "Spectral slope 275-295 nm",
        "Turb700_730_SR": "Spectral slope ratio",
        "HOBOSPC": "Specific conductance (uS/cm)",
        "HOBOWL": "Water level (m)",
    }
    labels = [readable.get(name) or f"A{float(name.rsplit('_', 1)[1]):g} (1/m)" for name in variables]
    frame = data[variables].to_numpy(dtype=float)
    return SherpaDataset(
        X=frame,
        feature_axis=FeatureAxis(labels=labels, title="Predictor"),
        sample_axis=SampleAxis(
            labels=data["SampleID"].tolist(),
            sample_table={
                "sample_id": data["SampleID"].tolist(),
                "site": data["Site"].map({"LHS": "hillslope", "UHS": "low-relief"}).tolist(),
                "sample_type": data["SampleType"].tolist(),
                "sampled_at": data["DateTime"].dt.strftime("%Y-%m-%dT%H:%M").tolist(),
            },
        ),
        target=data["LabDOC"].to_numpy(dtype=float),
        target_context=_continuous(["Dissolved organic carbon"], ["mg C/L"]),
        title="Stream dissolved organic carbon · UV-Vis",
        data_role="X_features",
        domain=DomainContext(technique="UV-Vis"),
    )


KELP_TARGETS = {
    "Phlorotannins": "phenols_pct_dw",
    "Glucose": "glucose_pct_dw",
    "Alginate": "alginate_pct_dw",
    "Fucose": "fucose_pct_dw",
    "Ash": "ash_pct_dw",
    "Nitrogen": "nitrogen_pct_dw",
    "Carbon": "carbon_pct_dw",
    "Sulfur": "sulfur_pct_dw",
}


def _kelp(folder: Path, name: str, label: str) -> SherpaDataset:
    """Calibration and validation kelp samples of one spectrometer, matched to chemistry by sample name."""
    chemistry = pd.read_csv(source(folder, "chemistry.csv")).set_index("sample")
    # Aug_6 has no phlorotannin value. The authors leave it out of those models.
    chemistry = chemistry[chemistry["phenols_pct_dw"].notna()]
    spectra = pd.read_csv(source(folder, f"{name}.csv")).set_index("sample").loc[chemistry.index]
    roles = chemistry["set"].map({"calibration": "train", "validation": "test"}).tolist()
    if (roles.count("train"), roles.count("test")) != (161, 24) or spectra["set"].tolist() != chemistry["set"].tolist():
        raise ValueError("Expected 161 calibration and 24 validation samples")
    spectra = spectra.drop(columns="set")
    return _dataset(
        spectra.to_numpy(dtype=float),
        [float(value) for value in spectra.columns],
        {"sample_id": chemistry.index.tolist(), "site": chemistry["site"].tolist(), "source_partition": roles},
        chemistry[list(KELP_TARGETS.values())].to_numpy(dtype=float),
        _continuous(list(KELP_TARGETS), ["% dry weight"] * len(KELP_TARGETS)),
        title=f"Kelp composition · {label}",
        technique="FTIR" if name == "mir" else "NIR",
        optical=_wavenumber,
    )


def kelp_mir(folder: Path) -> SherpaDataset:
    return _kelp(folder, "mir", "mid-infrared")


def kelp_nir(folder: Path) -> SherpaDataset:
    return _kelp(folder, "nir", "near-infrared")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_dir", type=Path, help="Folder holding the source files")
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args(argv)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, build in {
        "prepared-phbv-fermentation-ftir": phbv,
        "prepared-river-nitrogen-uvvis": river,
        "prepared-sugar-source-uvvis": sugar,
        "prepared-probe-transfer-ftir": probe,
        "prepared-aviation-fuel-ftir": fuel,
        "prepared-aviation-fuel-freezing-ftir": fuel_freezing,
        "prepared-stream-doc-uvvis": stream_doc,
        "prepared-kelp-composition-mir": kelp_mir,
        "prepared-kelp-composition-nir": kelp_nir,
    }.items():
        artifact = build_export_artifact(build(args.source_dir), filename=f"{name}.csv", format="portable_csv")
        content = artifact["content"].encode("utf-8")
        digest = hashlib.sha256(content).hexdigest()
        path = args.output_dir / f"{name}-01-{digest[:12]}.csv"
        path.write_bytes(content)
        print(path.name, digest, len(content))


if __name__ == "__main__":
    main()
