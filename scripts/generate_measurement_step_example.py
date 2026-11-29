#!/usr/bin/env python3
"""Generate an explicitly artificial single-step import/software-test fixture.

The smooth signals are algebraic basis functions, not an optical simulation or
measured spectra. No physical thickness-to-spectrum relationship is asserted.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

from spectra_sherpa.app.lib.export_artifact import build_export_artifact
from spectra_sherpa.app.lib.sherpa_dataset import DomainContext, SampleAxis, SherpaDataset, SpectralAxis

SEED = 705


def generate(output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("Example destination must be empty")
    rng = np.random.default_rng(SEED)
    wavelength = np.linspace(450.0, 850.0, 24)
    basis_1 = np.exp(-(((wavelength - 590) / 95) ** 2))
    basis_2 = np.sin((wavelength - 450) / 130)
    matrices, measurements, references = [], [], []
    for wafer in range(1, 13):
        wafer_response = float(rng.uniform(-1.0, 1.0))
        for site in range(1, 5):
            identity = f"measurement-{wafer:03d}-{site:02d}"
            response = 10.0 + wafer_response + (site - 2.5) * 0.15
            signal = 0.5 + (response - 10) * basis_1 + rng.normal(scale=0.1) * basis_2
            signal += rng.normal(scale=0.005, size=wavelength.size)
            matrices.append(np.round(signal, 12))
            measurements.append(
                {
                    "measurement_id": identity,
                    "wafer_id": f"wafer-{wafer:03d}",
                    "lot_id": f"lot-{(wafer - 1) // 4 + 1:02d}",
                    "site_id": f"site-{site:02d}",
                    "measurement_step": "002",
                    "metrology_tool": "artificial-tool-A",
                }
            )
            references.append({"measurement_id": identity, "thickness_nm": round(response, 12)})
    for label, count in (("multi-wafer", 48), ("one-wafer", 4)):
        source = SherpaDataset(
            X=np.array(matrices[:count]),
            dataset_id=f"example/single-step-{label}/1",
            feature_axis=SpectralAxis(values=wavelength, units="nm", title="Wavelength"),
            sample_axis=SampleAxis(
                labels=[row["measurement_id"] for row in measurements[:count]],
                sample_table={"sample_id": [row["measurement_id"] for row in measurements[:count]]},
            ),
            domain=DomainContext(technique="NIR", expected_units="nm"),
            title=f"ARTIFICIAL SOFTWARE FIXTURE: {label}; no physical metrology claim",
            units="a.u.",
            data_role="X_spectra",
        )
        filename = f"{label}-spectra.json"
        content = build_export_artifact(source, filename=filename, format="json")["content"]
        (output / filename).write_text(str(content), encoding="utf-8", newline="\n")
        for name, rows in (("measurements", measurements[:count]), ("references", references[:count][::-1])):
            with (output / f"{label}-{name}.csv").open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(output.iterdir())}
    manifest = {
        "fixture": "single-step-measurements/1",
        "seed": SEED,
        "data_license": "CC0-1.0",
        "purpose": "Artificial software import and validation fixture; not measured or simulated fab data",
        "limitations": [
            "Algebraic signals have no validated optical relationship to layer thickness",
            "The response is an artificial numeric label with declared example units",
            "No reference-method uncertainty, gauge R&R or operational fitness is established",
            "One-wafer data cannot establish unseen-wafer performance",
        ],
        "files_sha256": files,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Empty destination directory")
    generate(parser.parse_args().output)
