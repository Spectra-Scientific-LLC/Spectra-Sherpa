#!/usr/bin/env python3
"""Write the synthetic Virtual Fab version 2 qualification package.

The package exercises measurement identity, not physics. Spectra are a smooth
function of each target's measured line width plus noise, so a calibration can
be fitted and its evaluation traced to the right targets.

Layout: 6 lots × 2 wafers × 4 dies, each die with three targets.
- G01 and G02 share one design (lines and spaces, 50/50 nm) at different die locations.
- G03 is another design (40/60 nm).
- G01 is sampled at two sites. G03 is acquired twice.
- Two process steps: Psi/Delta ellipsometry, then normal reflectance.
Target names repeat on every die, so only lot, wafer, die and name identify a target.
Scoped definitions give one name its own design or location:
- G02 sits elsewhere on every wafer's die 3.
- On wafer L002-W01, die 3, G02 is also another design (60/40 nm).
- On wafer L001-W02, G03 is another design (45/55 nm).

    python scripts/virtual_fab_targets_fixture.py OUTPUT.zip
"""

from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

SEED = 790
TARGETS = [
    {
        "name": "G01",
        "geometry": {"kind": "line_space", "parameters": {"line_width": 50, "space_width": 50}, "units": "nm"},
        "location": {"x": -1200.0, "y": 800.0, "units": "um", "frame": "die"},
    },
    {
        "name": "G02",
        "geometry": {"kind": "line_space", "parameters": {"line_width": 50, "space_width": 50}, "units": "nm"},
        "location": {"x": 1500.0, "y": -600.0, "units": "um", "frame": "die"},
    },
    {
        "name": "G03",
        "geometry": {"kind": "line_space", "parameters": {"line_width": 40, "space_width": 60}, "units": "nm"},
        "location": {"x": 300.0, "y": 1900.0, "units": "um", "frame": "die"},
    },
]
SCOPED_TARGETS = [
    {**TARGETS[1], "scope": {"die_number": "3"}, "location": {**TARGETS[1]["location"], "x": 500.0, "y": 500.0}},
    {
        "name": "G02",
        "scope": {"lot_id": "L002", "wafer_id": "L002-W01", "die_number": "3"},
        "geometry": {"kind": "line_space", "parameters": {"line_width": 60, "space_width": 40}, "units": "nm"},
        "location": {"x": 700.0, "y": -700.0, "units": "um", "frame": "die"},
    },
    {
        **TARGETS[2],
        "scope": {"wafer_id": "L001-W02"},
        "geometry": {"kind": "line_space", "parameters": {"line_width": 45, "space_width": 55}, "units": "nm"},
    },
]


def design(lot_id: str, wafer_id: str, die: int, name: str) -> dict:
    """The most specific definition of a target name for one die, as the importer resolves it."""
    row = {"lot_id": lot_id, "wafer_id": wafer_id, "die_number": str(die)}
    matches = [
        t
        for t in TARGETS + SCOPED_TARGETS
        if t["name"] == name and all(row[key] == value for key, value in t.get("scope", {}).items())
    ]
    return max(matches, key=lambda t: len(t.get("scope", {})))


# (target, site, repeat). G01 has two sites; G03 is acquired twice.
SAMPLING = [("G01", 1, 1), ("G01", 2, 1), ("G02", 1, 1), ("G03", 1, 1), ("G03", 1, 2)]
SITE_POSITIONS = {1: (-4.0, 0.0), 2: (4.0, 0.0)}
DIES = {1: (-60.0, 20.0), 2: (0.0, 0.0), 3: (45.0, -40.0), 4: (90.0, 75.0)}
STEPS = [
    {"measurement_step": 4, "data_type": "Psi/Delta", "aoi_deg": 65.0, "grid": (400.0, 700.0, 20.0)},
    {"measurement_step": 8, "data_type": "R", "aoi_deg": 0.0, "grid": (400.0, 700.0, 20.0)},
]
CHANNELS = {"Psi/Delta": ["psi_deg", "delta_deg"], "R": ["r"]}
LOTS, WAFERS = 6, 2


def build() -> dict[str, bytes]:
    rng = np.random.default_rng(SEED)
    # One wafer-level offset and one die-level offset, so grouping by wafer matters.
    wafer_offset = {(lot, wafer): rng.normal(0, 1.5) for lot in range(1, LOTS + 1) for wafer in range(1, WAFERS + 1)}
    files: dict[str, bytes] = {}
    measurements = []
    start = datetime(2026, 11, 2, tzinfo=timezone.utc)
    for step in STEPS:
        low, high, spacing = step["grid"]
        grid = np.arange(low, high + spacing / 2, spacing)
        for lot in range(1, LOTS + 1):
            lot_id = f"L{lot:03d}"
            for wafer in range(1, WAFERS + 1):
                wafer_id = f"{lot_id}-W{wafer:02d}"
                for die, (x, y) in DIES.items():
                    die_offset = rng.normal(0, 0.6)
                    for target, site, repeat in SAMPLING:
                        target_design = design(lot_id, wafer_id, die, target)
                        nominal = float(target_design["geometry"]["parameters"]["line_width"])
                        width = nominal + wafer_offset[(lot, wafer)] + die_offset + rng.normal(0, 0.2)
                        stamp = start + timedelta(minutes=len(measurements))
                        identity = f"{lot_id}_{wafer_id}_s{step['measurement_step']}_d{die}_{target}_{site}_{repeat}"
                        path = f"sherpa/spectra/{identity}.csv"
                        columns = []
                        for index, _ in enumerate(CHANNELS[step["data_type"]]):
                            signal = np.sin(grid / (40.0 + width + 5 * index)) + 0.01 * width
                            columns.append(signal + rng.normal(0, 0.002, grid.size))
                        lines = ["wavelength_nm," + ",".join(CHANNELS[step["data_type"]])]
                        lines += [
                            ",".join([f"{w:g}", *(f"{column[i]:.6f}" for column in columns)])
                            for i, w in enumerate(grid)
                        ]
                        raw = ("\n".join(lines) + "\n").encode()
                        files[path] = raw
                        dx, dy = SITE_POSITIONS[site] if target == "G01" else (0.0, 0.0)
                        location = target_design["location"]
                        metadata = {
                            "measurement_id": identity,
                            "acquisition_id": f"acq-{len(measurements) + 1:05d}",
                            "lot_id": lot_id,
                            "wafer_id": wafer_id,
                            "wafer_sequence": str(wafer),
                            "chamber_name": f"chamber_{(wafer - 1) % 2 + 1}",
                            "metrology_tool": "Tool-A" if step["data_type"] == "Psi/Delta" else "Tool-R",
                            "timestamp_utc": stamp.isoformat().replace("+00:00", "Z"),
                            # Wafer position of the target: the die position plus the target's die location.
                            "measurement_x_mm": f"{x + (location['x'] + dx) / 1000:.4f}",
                            "measurement_y_mm": f"{y + (location['y'] + dy) / 1000:.4f}",
                            "die_number": str(die),
                            "measurement_step": str(step["measurement_step"]),
                            "data_type": step["data_type"],
                            "material": "resist_on_si",
                            "spectrum_filename": path,
                            "target_name": target,
                            "site_index": str(site),
                            "repeat_index": str(repeat),
                        }
                        if target == "G01":
                            metadata.update(site_x_um=f"{dx:g}", site_y_um=f"{dy:g}")
                        measurements.append(
                            {
                                "path": path,
                                "sha256": hashlib.sha256(raw).hexdigest(),
                                "metadata": metadata,
                                "responses": {"measured_cd_nm": round(width, 4)},
                            }
                        )
    profiles = [
        {
            "measurement_step": step["measurement_step"],
            "data_type": step["data_type"],
            "wavelength": dict(zip(("start_nm", "end_nm", "spacing_nm"), step["grid"])),
            "aoi_deg": step["aoi_deg"],
            "response_names": ["measured_cd_nm"],
            "response_units": "nm",
        }
        for step in STEPS
    ]
    sections = {
        "sherpa/manifest.json": json.dumps(
            {
                "schema_version": "virtual-fab-sherpa-data/2",
                "wafer": {"notch_deg": 270.0},
                "targets": TARGETS + SCOPED_TARGETS,
                "profiles": profiles,
                "measurements": measurements,
            },
            indent=1,
        ).encode(),
        "reproducibility/manifest.json": json.dumps(
            {
                "schema_version": "virtual-fab-reproducibility/1",
                "generator": "scripts/virtual_fab_targets_fixture.py",
                "seed": SEED,
                "provenance": "Synthetic. Qualifies identity and pipeline handling only, not industrial data.",
            },
            indent=1,
        ).encode(),
    }
    envelope = {
        "schema_version": "virtual-fab-point-spectra/2",
        **{
            key: {"path": name, "sha256": hashlib.sha256(sections[name]).hexdigest()}
            for key, name in (("sherpa", "sherpa/manifest.json"), ("reproducibility", "reproducibility/manifest.json"))
        },
    }
    return {"virtual-fab.json": json.dumps(envelope).encode(), **sections, **files}


def write(path: Path, members: dict[str, bytes] | None = None) -> Path:
    members = build() if members is None else members
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(members):
            info = zipfile.ZipInfo(name, date_time=(2026, 11, 2, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, members[name])
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output", type=Path)
    target = write(parser.parse_args().output)
    print(f"{target} {hashlib.sha256(target.read_bytes()).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
