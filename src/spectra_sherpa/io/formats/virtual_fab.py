"""Native Virtual Fab point-CSV data; reproduction definitions stay outside this reader."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import stat
import zipfile
from collections.abc import Mapping
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import PurePosixPath

import numpy as np

from spectra_sherpa.app.lib.axes import SampleAxis, SpectralAxis
from spectra_sherpa.app.lib.sherpa_dataset import DomainContext, SherpaDataset, TargetContext
from spectra_sherpa.app.services.sherpa_object import (
    DEFAULT_MAX_CENTRAL_DIRECTORY_BYTES,
    preflight_zip_central_directory,
)
from spectra_sherpa.ingestion_errors import ParserLimitError, UnreadableSpectrumError, UnsupportedFormatVariantError
from spectra_sherpa.io.base import BoundedSource
from spectra_sherpa.io.formats._helpers import dataset_asset, ingestion_result
from spectra_sherpa.io.types import IngestionResult, ParserLimits, ProbeConfidence, ProbeResult

MANIFEST = "virtual-fab.json"
SCHEMA = "virtual-fab-point-spectra/1"
# Version 2 adds physical targets, sites within a target, repeats and wafer geometry. Version 1
# packages keep their exact reader, output and parser version, so earlier imports stay identical.
SCHEMA_V2 = "virtual-fab-point-spectra/2"
DATA_V2 = "virtual-fab-sherpa-data/2"
DEFAULT_WAFER_DIAMETER_MM = 300.0
MAX_MEASUREMENTS_V2 = 10_000
MAX_MEMBERS = 3000
MAX_EXPANDED = 64 * 1024 * 1024
MAX_FILE = 4 * 1024 * 1024
MAX_SOURCE = 16 * 1024 * 1024
CHANNELS = {
    "Psi/Delta": ("psi_deg", "delta_deg"),
    "R": ("r",),
    "Rs/Rp": ("rs", "rp"),
    "Cos(Delta)/Tan(Psi)": ("cos_delta", "tan_psi"),
    "N/C/S": ("n", "c", "s"),
}
METADATA = {
    "measurement_id",
    "lot_id",
    "wafer_id",
    "wafer_sequence",
    "chamber_name",
    "metrology_tool",
    "timestamp_utc",
    "measurement_x_mm",
    "measurement_y_mm",
    "die_number",
    "measurement_step",
    "data_type",
    "material",
    "spectrum_filename",
}


def archive_inventory(payload: bytes) -> tuple[zipfile.ZipInfo, ...]:
    """Preflight the directory before ZipFile allocates one object per member."""
    if len(payload) > MAX_SOURCE:
        raise ParserLimitError("Virtual Fab ZIP exceeds 16 MiB")
    preflight_zip_central_directory(
        payload,
        max_members=MAX_MEMBERS,
        max_directory_bytes=1024 * 1024,
        max_uncompressed_bytes=MAX_EXPANDED,
    )
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        return tuple(archive.infolist())


def is_virtual_fab_archive(payload: bytes) -> bool:
    # Recognition must not narrow the ordinary ZIP transport's expanded-byte
    # allowance. The native reader applies its smaller limits after recognition.
    preflight_zip_central_directory(
        payload,
        max_members=MAX_MEMBERS,
        max_directory_bytes=DEFAULT_MAX_CENTRAL_DIRECTORY_BYTES,
        max_uncompressed_bytes=512 * 1024 * 1024,
    )
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        return MANIFEST in archive.namelist()


def _closed(value, keys, label):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError(f"Invalid {label} fields")
    return value


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Repeated JSON key")
        result[key] = value
    return result


def _json(raw):
    return json.loads(
        raw, object_pairs_hook=_pairs, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Non-finite JSON"))
    )


def _positive(value):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or value <= 0:
        raise ValueError("Expected a finite positive number")
    return float(value)


def _integer(value, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError("Integer outside package limits")
    return value


def _grid(value):
    _closed(value, ("start_nm", "end_nm", "spacing_nm"), "wavelength grid")
    start, end, spacing = (Decimal(str(_positive(value[key]))) for key in ("start_nm", "end_nm", "spacing_nm"))
    count = (end - start) / spacing
    if count <= 0 or count > 1000 or count != count.to_integral_value():
        raise ValueError("Step requires an inclusive grid of 2–1,001 wavelengths")
    return [float(start + index * spacing) for index in range(int(count) + 1)]


def _read(archive, name, digest):
    raw = archive.read(name)
    if (
        not isinstance(digest, str)
        or not re.fullmatch(r"[0-9a-f]{64}", digest)
        or hashlib.sha256(raw).hexdigest() != digest
    ):
        raise ValueError("Package member digest mismatch")
    return raw


def _profiles(data):
    _closed(data, ("schema_version", "profiles", "measurements"), "Sherpa data section")
    if data["schema_version"] != "virtual-fab-sherpa-data/1":
        raise ValueError("Unsupported Sherpa data section")
    values = data["profiles"]
    if not isinstance(values, list) or not 1 <= len(values) <= 12:
        raise ValueError("Expected 1–12 measurement profiles")
    profiles = {}
    deposited_names = []
    for profile in values:
        _closed(
            profile,
            ("measurement_step", "data_type", "wavelength", "aoi_deg", "target_names", "measurement_count"),
            "step profile",
        )
        step = _integer(profile["measurement_step"], 2, 24)
        if step % 2 or step in profiles or profile["data_type"] not in CHANNELS:
            raise ValueError("Invalid or repeated metrology profile")
        angle = profile["aoi_deg"]
        if (
            isinstance(angle, bool)
            or not isinstance(angle, (float, int))
            or not math.isfinite(angle)
            or not 0 <= angle < 90
            or (profile["data_type"] == "R" and angle != 0)
        ):
            raise ValueError("Invalid angle of incidence; R requires AOI = 0")
        names = profile["target_names"]
        if (
            not isinstance(names, list)
            or len(names) != step // 2
            or len(set(names)) != len(names)
            or any(
                not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}_thickness_nm", name)
                for name in names
            )
        ):
            raise ValueError("Invalid deposited-layer target names")
        if names[: len(deposited_names)] != deposited_names:
            raise ValueError("Deposited-layer target names change at a later step")
        deposited_names = names
        count = _integer(profile["measurement_count"], 1, 2000)
        profiles[step] = (profile["data_type"], _grid(profile["wavelength"]), names, count)
    if list(profiles) != sorted(profiles):
        raise ValueError("Measurement profiles must be ordered")
    return profiles


def _member_sizes(payload):
    entries = archive_inventory(payload)
    seen = set()
    for item in entries:
        name = item.filename
        path = PurePosixPath(name)
        if (
            path.is_absolute()
            or ".." in path.parts
            or "\\" in name
            or str(path) != name
            or name.casefold() in seen
            or item.is_dir()
            or stat.S_ISLNK(item.external_attr >> 16)
            or item.flag_bits & 1
            or item.file_size > MAX_FILE
        ):
            raise ValueError("Unsafe, repeated or oversized ZIP member")
        seen.add(name.casefold())
    sizes = {item.filename: item.file_size for item in entries}
    return sizes


def _datasets(source: BoundedSource, payload: bytes):
    sizes = _member_sizes(payload)
    source.require_metadata_bytes(sizes.get(MANIFEST, 0), format_id="virtual-fab")
    source.require_decoded_bytes(sizes.get(MANIFEST, 0) * 8, format_id="virtual-fab")
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        envelope = _closed(
            _json(archive.read(MANIFEST)), ("schema_version", "sherpa", "reproducibility"), "experiment ZIP"
        )
        if envelope["schema_version"] not in (SCHEMA, SCHEMA_V2):
            raise ValueError("Unsupported Virtual Fab package schema")
        for key, path in (("sherpa", "sherpa/manifest.json"), ("reproducibility", "reproducibility/manifest.json")):
            entry = _closed(envelope[key], ("path", "sha256"), "experiment section")
            if (
                entry["path"] != path
                or not isinstance(entry["sha256"], str)
                or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])
                or path not in sizes
            ):
                raise ValueError("Invalid experiment section identity")
        # Sherpa consumes only its data section. The reproduction section stays
        # in the source ZIP and is never parsed as features, targets or a recipe.
        entry = envelope["sherpa"]
        metadata_bytes = sizes[MANIFEST] + sizes[entry["path"]]
        source.require_metadata_bytes(metadata_bytes, format_id="virtual-fab")
        source.require_decoded_bytes(metadata_bytes * 8, format_id="virtual-fab")
        manifest = _json(_read(archive, entry["path"], entry["sha256"]))
        if envelope["schema_version"] == SCHEMA_V2:
            return _targets_v2(source, archive, sizes, manifest, metadata_bytes)
        profiles = _profiles(manifest)
        records = manifest["measurements"]
        expected_count = sum(profile[3] for profile in profiles.values())
        if not isinstance(records, list) or len(records) != expected_count or expected_count > 2000:
            raise ValueError("Measurement-location count differs from profiles or exceeds 2,000")
        cells = sum(len(grid) * len(CHANNELS[kind]) * count for kind, grid, _, count in profiles.values())
        if cells > 2_000_000:
            raise ValueError("Virtual Fab package exceeds two million channel values")
        source.require_elements(cells, format_id="virtual-fab")
        source.require_blocks(expected_count, format_id="virtual-fab")
        expected = {MANIFEST, "sherpa/manifest.json"}
        expected.update(name for name in sizes if name.startswith("reproducibility/"))
        source.require_decoded_bytes(cells * 64 + sum(sizes.values()) * 4 + metadata_bytes * 8, format_id="virtual-fab")
        grouped = {step: [] for step in profiles}
        ids = set()
        identities = set()
        wafer_lineage = {}
        wafer_ordinals = {}
        step_tools = {}
        site_positions = {}
        held_thickness = {}
        for record in records:
            _closed(record, ("path", "sha256", "metadata", "thickness_targets_nm"), "measurement")
            row = _closed(record["metadata"], METADATA, "measurement metadata")
            if any(not isinstance(value, str) or not value or len(value) > 512 for value in row.values()):
                raise ValueError("Invalid measurement metadata text")
            lot, wafer = row["lot_id"], row["wafer_id"]
            step, die, sequence = (int(row[key]) for key in ("measurement_step", "die_number", "wafer_sequence"))
            if (
                not re.fullmatch(r"[0-9a-f]{7}", lot)
                or not re.fullmatch(r"[0-9a-f]{11}", wafer)
                or step not in profiles
                or not 1 <= die <= 89
                or not 1 <= sequence <= 20
            ):
                raise ValueError("Invalid lot, wafer, step or location identity")
            identity = (lot, wafer, step, die)
            path = f"sherpa/spectra/{lot}/{wafer}/step_{step:03d}_die_{die:06d}.csv"
            if (
                identity in identities
                or row["measurement_id"] in ids
                or record["path"] != path
                or row["spectrum_filename"] != path
                or path in expected
                or row["measurement_id"] != f"m_{lot}_{wafer}_{step:03d}_{die:06d}"
            ):
                raise ValueError("Repeated or contradictory measurement identity")
            identities.add(identity)
            ids.add(row["measurement_id"])
            kind, grid, target_names, _ = profiles[step]
            if row["data_type"] != kind:
                raise ValueError("Measurement representation differs from step profile")
            timestamp = datetime.fromisoformat(row["timestamp_utc"])
            if timestamp.utcoffset() != timedelta(0):
                raise ValueError("Measurement timestamp must be UTC")
            x, y = float(row["measurement_x_mm"]), float(row["measurement_y_mm"])
            if not math.isfinite(x) or not math.isfinite(y) or x * x + y * y > 75 * 75:
                raise ValueError("Invalid wafer coordinates")
            lineage = (sequence, row["chamber_name"])
            if wafer_lineage.setdefault((lot, wafer), lineage) != lineage:
                raise ValueError("Wafer lineage changes across measurements")
            if wafer_ordinals.setdefault((lot, sequence), wafer) != wafer:
                raise ValueError("Wafer sequence reused by a different wafer")
            if step_tools.setdefault((lot, wafer, step), row["metrology_tool"]) != row["metrology_tool"]:
                raise ValueError("Metrology tool changes within a wafer measurement step")
            if site_positions.setdefault((lot, wafer, die), (x, y)) != (x, y):
                raise ValueError("Measurement location changes across steps")
            targets = _closed(record["thickness_targets_nm"], target_names, "thickness targets")
            target_values = [_positive(targets[name]) for name in target_names]
            for name, value in zip(target_names, target_values):
                if held_thickness.setdefault((lot, wafer, die, name), value) != value:
                    raise ValueError("Deposited thickness changes at a later measurement step")
            raw = _read(archive, path, record["sha256"])
            expected.add(path)
            reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")))
            if next(reader) != ["wavelength_nm", *CHANNELS[kind]]:
                raise ValueError("Expected wavelength first and all step channels in one CSV")
            rows = []
            for csv_row in reader:
                if len(rows) >= len(grid):
                    raise ValueError("CSV has more rows than its step grid")
                rows.append(csv_row)
            if len(rows) != len(grid) or any(len(row) != len(CHANNELS[kind]) + 1 for row in rows):
                raise ValueError("CSV shape differs from step wavelength grid")
            numeric = np.asarray(rows, dtype=np.float64)
            if not np.isfinite(numeric).all() or not np.array_equal(numeric[:, 0], grid):
                raise ValueError("Nonfinite data or wavelength grid differs from step profile")
            grouped[step].append((row, numeric[:, 1:], target_values, timestamp.isoformat()))
        if set(sizes) != expected:
            raise ValueError("Package file inventory differs from manifest")
        if any(len(grouped[step]) != profile[3] for step, profile in profiles.items()):
            raise ValueError("Measurement step census differs from profiles")
        assets = []
        for step, observations in grouped.items():
            observations.sort(
                key=lambda item: (item[0]["lot_id"], int(item[0]["wafer_sequence"]), int(item[0]["die_number"]))
            )
            kind, grid, target_names, _ = profiles[step]
            table = {key: [item[0][key] for item in observations] for key in sorted(METADATA)}
            table.update(
                sample_id=table["measurement_id"],
                specimen_id=table["wafer_id"],
                block=[f"step_{step:03d}"] * len(observations),
            )
            for channel_index, channel in enumerate(CHANNELS[kind]):
                dataset = SherpaDataset(
                    X=np.asarray([item[1][:, channel_index] for item in observations]),
                    feature_axis=SpectralAxis(values=grid, title="Wavelength", units="nm"),
                    sample_axis=SampleAxis(
                        labels=table["sample_id"], title="Measurement locations", sample_table=table
                    ),
                    target=np.asarray([item[2] for item in observations]),
                    target_context=TargetContext(
                        target_type="continuous",
                        target_names=target_names,
                        target_units="nm",
                        target_units_by_name={name: "nm" for name in target_names},
                    ),
                    domain=DomainContext(
                        technique="reflectance" if kind == "R" else "ellipsometry", data_quantity=channel
                    ),
                    title=f"Virtual Fab · step {step} · {channel.upper() if kind == 'R' else channel}",
                    units="deg" if kind == "Psi/Delta" else "1",
                    extra={
                        "virtual_fab.schema": SCHEMA,
                        "virtual_fab.measurement_profile": next(
                            p for p in manifest["profiles"] if p["measurement_step"] == step
                        ),
                    },
                    data_role="X_spectra",
                )
                assets.append(dataset_asset(dataset, asset_id=f"step_{step:03d}_{channel}"))
        return tuple(assets)


METADATA_V2 = METADATA | {"target_name", "site_index", "repeat_index", "acquisition_id"}
OPTIONAL_V2 = {"site_x_um", "site_y_um"}
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


def _finite(value, label):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
        raise ValueError(f"Expected a finite number for {label}")
    return float(value)


def _wafer_v2(value):
    """Recorded diameter and notch. Without a recorded diameter, the 300 mm default is labelled as such."""
    if value is None:
        return DEFAULT_WAFER_DIAMETER_MM, "default", None
    _closed(value, set(value) & {"diameter_mm", "notch_deg"} or {"diameter_mm"}, "wafer geometry")
    diameter = _positive(value["diameter_mm"]) if "diameter_mm" in value else DEFAULT_WAFER_DIAMETER_MM
    notch = value.get("notch_deg")
    if notch is not None and not 0 <= _finite(notch, "notch_deg") < 360:
        raise ValueError("Notch angle must be in [0, 360) degrees")
    return diameter, "recorded" if "diameter_mm" in value else "default", notch


_TARGET_SCOPE = ("lot_id", "wafer_id", "die_number")


def _target_catalog(values):
    """Named physical targets with nominal geometry and a location relative to their die.

    A definition without a scope applies to every target of that name. A scope
    (any of lot, wafer and die) gives the same name a different design or
    location there. Each measurement takes the most specific matching
    definition; two equally specific matches are refused as ambiguous.
    """
    if not isinstance(values, list) or not 1 <= len(values) <= 4096:
        raise ValueError("Expected 1–4,096 target definitions")
    catalog: dict[str, list[dict]] = {}
    for target in values:
        _closed(target, ("name", "geometry", "location", *(("scope",) if "scope" in target else ())), "target")
        name = target["name"]
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise ValueError("Invalid target name")
        scope = target.get("scope", {})
        if (
            not isinstance(scope, dict)
            or ("scope" in target and not scope)
            or not set(scope) <= set(_TARGET_SCOPE)
            or any(not isinstance(value, str) or not _NAME.fullmatch(value) for value in scope.values())
            or ("die_number" in scope and not scope["die_number"].isdigit())
        ):
            raise ValueError("A target scope names a lot_id, wafer_id or die_number")
        scope = {key: scope[key] for key in _TARGET_SCOPE if key in scope}
        if any(existing["scope"] == scope for existing in catalog.get(name, [])):
            raise ValueError("Repeated target name in the same scope")
        geometry = _closed(target["geometry"], ("kind", "parameters", "units"), "target geometry")
        if not isinstance(geometry["kind"], str) or not _NAME.fullmatch(geometry["kind"]):
            raise ValueError("Invalid target geometry kind")
        parameters = geometry["parameters"]
        if not isinstance(parameters, dict) or not 1 <= len(parameters) <= 8 or geometry["units"] not in {"nm", "um"}:
            raise ValueError("Target geometry needs 1–8 named dimensions in nm or um")
        sizes = {}
        for key, number in parameters.items():
            if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", key):
                raise ValueError("Invalid target geometry dimension")
            sizes[key] = _positive(number)
        location = _closed(target["location"], ("x", "y", "units", "frame"), "target location")
        if location["frame"] != "die" or location["units"] not in {"um", "mm"}:
            raise ValueError("A target location is relative to its die, in um or mm")
        catalog.setdefault(name, []).append(
            {
                "scope": scope,
                "kind": geometry["kind"],
                "parameters": dict(sorted(sizes.items())),
                "units": geometry["units"],
                "x": _finite(location["x"], "target x"),
                "y": _finite(location["y"], "target y"),
                "location_units": location["units"],
            }
        )
    return catalog


def _target_definition(catalog, row) -> dict:
    """The most specific definition of this measurement's target name for its lot, wafer and die."""
    matches = [
        design
        for design in catalog.get(row["target_name"], [])
        if all(row[key] == value for key, value in design["scope"].items())
    ]
    if not matches:
        raise ValueError("A measured target has no definition for its lot, wafer and die")
    best = max(len(design["scope"]) for design in matches)
    chosen = [design for design in matches if len(design["scope"]) == best]
    if len(chosen) > 1:
        raise ValueError("Two equally specific target definitions match one measurement")
    return chosen[0]


def _catalog_record(catalog) -> dict:
    """Unscoped definitions keep their name as the key; scoped ones name their scope too."""
    record = {}
    for name in sorted(catalog):
        for design in catalog[name]:
            entry = {key: value for key, value in design.items() if key != "scope"}
            if not design["scope"]:
                record[name] = entry
                continue
            label = ", ".join(f"{key}={value}" for key, value in design["scope"].items())
            record[f"{name} [{label}]"] = {**entry, "name": name, "scope": dict(design["scope"])}
    return dict(sorted(record.items()))


def _profiles_v2(values):
    if not isinstance(values, list) or not 1 <= len(values) <= 12:
        raise ValueError("Expected 1–12 measurement profiles")
    profiles = {}
    for profile in values:
        _closed(
            profile,
            ("measurement_step", "data_type", "wavelength", "aoi_deg", "response_names", "response_units"),
            "step profile",
        )
        step = _integer(profile["measurement_step"], 1, 999)
        if step in profiles or profile["data_type"] not in CHANNELS:
            raise ValueError("Invalid or repeated metrology profile")
        angle = profile["aoi_deg"]
        if (
            isinstance(angle, bool)
            or not isinstance(angle, (float, int))
            or not math.isfinite(angle)
            or not 0 <= angle < 90
            or (profile["data_type"] == "R" and angle != 0)
        ):
            raise ValueError("Invalid angle of incidence; R requires AOI = 0")
        names = profile["response_names"]
        if (
            not isinstance(names, list)
            or not 1 <= len(names) <= 12
            or len(set(names)) != len(names)
            or any(not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", name) for name in names)
            or profile["response_units"] not in {"nm", "um", "1", "deg"}
        ):
            raise ValueError("Invalid modeling responses")
        profiles[step] = (profile["data_type"], _grid(profile["wavelength"]), names, profile["response_units"])
    if list(profiles) != sorted(profiles):
        raise ValueError("Measurement profiles must be ordered")
    return profiles


def _targets_v2(source, archive, sizes, manifest, metadata_bytes):
    """Version 2: lot, wafer, die, target, optional site and repeat identify each acquisition."""
    _closed(manifest, set(manifest) & {"wafer"} | {"schema_version", "targets", "profiles", "measurements"}, "data")
    if manifest["schema_version"] != DATA_V2:
        raise ValueError("Unsupported Sherpa data section")
    diameter, diameter_source, notch = _wafer_v2(manifest.get("wafer"))
    catalog = _target_catalog(manifest["targets"])
    profiles = _profiles_v2(manifest["profiles"])
    records = manifest["measurements"]
    if not isinstance(records, list) or not 1 <= len(records) <= MAX_MEASUREMENTS_V2:
        raise ValueError("Expected 1–10,000 measurements")
    cells = 0
    for record in records:
        step = record.get("metadata", {}).get("measurement_step") if isinstance(record, dict) else None
        if not isinstance(step, str) or not step.isdigit() or int(step) not in profiles:
            raise ValueError("Measurement names an unknown step")
        kind, grid, _, _ = profiles[int(step)]
        cells += len(grid) * len(CHANNELS[kind])
    if cells > 2_000_000:
        raise ValueError("Virtual Fab package exceeds two million channel values")
    source.require_elements(cells, format_id="virtual-fab")
    source.require_blocks(len(records), format_id="virtual-fab")
    expected = {MANIFEST, "sherpa/manifest.json"}
    expected.update(name for name in sizes if name.startswith("reproducibility/"))
    source.require_decoded_bytes(cells * 64 + sum(sizes.values()) * 4 + metadata_bytes * 8, format_id="virtual-fab")
    grouped = {step: [] for step in profiles}
    identities, ids, acquisitions = set(), set(), set()
    wafer_lineage = {}
    radius = diameter / 2
    for record in records:
        _closed(record, ("path", "sha256", "metadata", "responses"), "measurement")
        row = record["metadata"]
        if not isinstance(row, dict) or not METADATA_V2 <= set(row) or not set(row) <= METADATA_V2 | OPTIONAL_V2:
            raise ValueError("Invalid measurement metadata fields")
        if any(not isinstance(row[key], str) or not row[key] or len(row[key]) > 512 for key in METADATA_V2):
            raise ValueError("Invalid measurement metadata text")
        lot, wafer, target = row["lot_id"], row["wafer_id"], row["target_name"]
        step, die, sequence, site, repeat = (
            int(row[key]) if row[key].isdigit() else -1
            for key in ("measurement_step", "die_number", "wafer_sequence", "site_index", "repeat_index")
        )
        if (
            not _NAME.fullmatch(lot)
            or not _NAME.fullmatch(wafer)
            or step not in profiles
            or not 1 <= die <= 100_000
            or not 1 <= sequence <= 1000
            or not 1 <= site <= 1000
            or not 1 <= repeat <= 1000
            or target not in catalog
        ):
            raise ValueError("Invalid lot, wafer, step, die, target, site or repeat identity")
        _target_definition(catalog, row)
        # wafer_id is the permanent scribe ID and the lot is its carrier at this step.
        identity = (wafer, step, die, target, site, repeat)
        path = record["path"]
        if identity in identities:
            raise ValueError("One wafer, step, die, target, site and repeat is recorded twice")
        if (
            row["measurement_id"] in ids
            or row["acquisition_id"] in acquisitions
            or not isinstance(path, str)
            or not path.startswith("sherpa/spectra/")
            or not path.endswith(".csv")
            or row["spectrum_filename"] != path
            or path in expected
        ):
            raise ValueError("Repeated or contradictory measurement identity")
        identities.add(identity)
        ids.add(row["measurement_id"])
        acquisitions.add(row["acquisition_id"])
        kind, grid, response_names, _ = profiles[step]
        if row["data_type"] != kind:
            raise ValueError("Measurement representation differs from step profile")
        timestamp = datetime.fromisoformat(row["timestamp_utc"])
        if timestamp.utcoffset() != timedelta(0):
            raise ValueError("Measurement timestamp must be UTC")
        x, y = float(row["measurement_x_mm"]), float(row["measurement_y_mm"])
        if not math.isfinite(x) or not math.isfinite(y) or x * x + y * y > radius * radius:
            raise ValueError("Measurement position lies outside the wafer")
        site_position = tuple(row.get(key) for key in ("site_x_um", "site_y_um"))
        if (site_position[0] is None) != (site_position[1] is None) or any(
            value is not None and not math.isfinite(float(value)) for value in site_position
        ):
            raise ValueError("A site position needs both coordinates")
        # Wafers change lots, slots and chambers between steps, but not within one.
        slot = (sequence, row["chamber_name"])
        if wafer_lineage.setdefault((lot, wafer, step), slot) != slot:
            raise ValueError("Wafer slot or chamber changes within one step")
        responses = _closed(record["responses"], response_names, "modeling responses")
        values = [_finite(responses[name], name) for name in response_names]
        raw = _read(archive, path, record["sha256"])
        expected.add(path)
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")))
        if next(reader) != ["wavelength_nm", *CHANNELS[kind]]:
            raise ValueError("Expected wavelength first and all step channels in one CSV")
        rows = []
        for csv_row in reader:
            if len(rows) >= len(grid):
                raise ValueError("CSV has more rows than its step grid")
            rows.append(csv_row)
        if len(rows) != len(grid) or any(len(item) != len(CHANNELS[kind]) + 1 for item in rows):
            raise ValueError("CSV shape differs from step wavelength grid")
        numeric = np.asarray(rows, dtype=np.float64)
        if not np.isfinite(numeric).all() or not np.array_equal(numeric[:, 0], grid):
            raise ValueError("Nonfinite data or wavelength grid differs from step profile")
        grouped[step].append((row, numeric[:, 1:], values))
    if set(sizes) != expected:
        raise ValueError("Package file inventory differs from manifest")
    assets = []
    for step, observations in grouped.items():
        if not observations:
            raise ValueError("A measurement profile has no measurements")
        observations.sort(
            key=lambda item: (
                item[0]["lot_id"],
                int(item[0]["wafer_sequence"]),
                int(item[0]["die_number"]),
                item[0]["target_name"],
                int(item[0]["site_index"]),
                int(item[0]["repeat_index"]),
            )
        )
        kind, grid, response_names, response_units = profiles[step]
        table = {key: [item[0][key] for item in observations] for key in sorted(METADATA_V2)}
        for key in sorted(OPTIONAL_V2):
            table[key] = [item[0].get(key) for item in observations]
        designs = [_target_definition(catalog, row) for row, _, _ in observations]
        table.update(
            sample_id=table["measurement_id"],
            specimen_id=table["wafer_id"],
            # wafer_id is the permanent scribe ID. A lot is only the carrier at that step, and a
            # wafer can change lots, so the lot never identifies the wafer, a die or a target.
            target_instance_id=[
                f"{row['wafer_id']}/{row['die_number']}/{row['target_name']}" for row, _, _ in observations
            ],
            target_geometry_kind=[design["kind"] for design in designs],
            target_geometry=[
                " ".join(f"{key}={value:g}" for key, value in design["parameters"].items()) + f" {design['units']}"
                for design in designs
            ],
            target_x=[f"{design['x']:g}" for design in designs],
            target_y=[f"{design['y']:g}" for design in designs],
            target_location_units=[design["location_units"] for design in designs],
            target_location_frame=["die"] * len(observations),
            measurement_position_frame=["wafer"] * len(observations),
            measurement_position_units=["mm"] * len(observations),
            wafer_diameter_mm=[f"{diameter:g}"] * len(observations),
            wafer_diameter_source=[diameter_source] * len(observations),
            wafer_notch_deg=[None if notch is None else f"{notch:g}"] * len(observations),
            block=[f"step_{step:03d}"] * len(observations),
        )
        for channel_index, channel in enumerate(CHANNELS[kind]):
            dataset = SherpaDataset(
                X=np.asarray([item[1][:, channel_index] for item in observations]),
                feature_axis=SpectralAxis(values=grid, title="Wavelength", units="nm"),
                sample_axis=SampleAxis(labels=table["sample_id"], title="Measurements", sample_table=table),
                target=np.asarray([item[2] for item in observations]),
                target_context=TargetContext(
                    target_type="continuous",
                    target_names=response_names,
                    target_units=response_units,
                    target_units_by_name={name: response_units for name in response_names},
                ),
                domain=DomainContext(technique="reflectance" if kind == "R" else "ellipsometry", data_quantity=channel),
                title=f"Virtual Fab · step {step} · {channel.upper() if kind == 'R' else channel}",
                units="deg" if kind == "Psi/Delta" else "1",
                extra={
                    "virtual_fab.schema": SCHEMA_V2,
                    "virtual_fab.measurement_profile": next(
                        p for p in manifest["profiles"] if p["measurement_step"] == step
                    ),
                    "virtual_fab.targets": _catalog_record(catalog),
                },
                data_role="X_spectra",
            )
            assets.append(dataset_asset(dataset, asset_id=f"step_{step:03d}_{channel}"))
    return tuple(assets)


class VirtualFabPlugin:
    format_id = "virtual-fab"
    display_name = "Virtual Fab experiment ZIP"
    description = "Multi-step point CSVs, thickness targets and lot/wafer genealogy"
    extensions = (".zip",)
    parser_id = "spectrasherpa.virtual-fab"
    parser_version = "1"

    def probe(self, source: BoundedSource) -> ProbeResult:
        prefix = source.read_at(0, min(source.size_bytes, source.limits.max_probe_bytes, 4), format_id=self.format_id)
        matches = source.extension == ".zip" and prefix.startswith(b"PK\x03\x04")
        return ProbeResult(
            self.format_id,
            "point-spectra" if matches else None,
            ProbeConfidence.COMPATIBLE if matches else ProbeConfidence.NO_MATCH,
            bytes_inspected=len(prefix),
        )

    def read(
        self, source: BoundedSource, *, limits: ParserLimits, parser_options: Mapping[str, str] | None = None
    ) -> IngestionResult:
        if parser_options:
            raise UnsupportedFormatVariantError("Virtual Fab packages do not accept parser options")
        if source.size_bytes > MAX_SOURCE:
            raise ParserLimitError("Virtual Fab ZIP exceeds 16 MiB")
        try:
            assets = _datasets(source, source.read_all(format_id=self.format_id))
        except Exception as exc:
            if isinstance(exc, (ParserLimitError, UnsupportedFormatVariantError)):
                raise
            raise UnreadableSpectrumError(format_id=self.format_id, detail=source.exception_detail(exc)) from exc
        return ingestion_result(
            source=source,
            format_id=self.format_id,
            variant="point-spectra",
            parser_id=self.parser_id,
            # One reader version for both package schemas; each asset records its schema.
            parser_version=self.parser_version,
            assets=assets,
        )


PLUGIN = VirtualFabPlugin()
