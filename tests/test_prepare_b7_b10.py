from __future__ import annotations

import hashlib
from collections import Counter

import numpy as np
import pytest
from scripts import prepare_b7_b10 as preparation


def test_b7_b10_manifest_matches_publisher_files() -> None:
    manifest = preparation.source_manifest()
    expected = preparation.expected_files(manifest)
    rows = manifest["rows"]
    assert len(expected) == len(rows) == len({row["lot"] for row in rows}) == 30
    assert set(expected) == {row["source"] for row in rows}
    assert Counter(row["fuel_blend"] for row in rows) == {"B7": 10, "B10": 20}
    assert next(row["lot"] for row in rows if row["source"] == "DO_CX3_868.0") == "D0_CX3_868"
    assert manifest["missing_ward_lot"] == "D0_SL5_868"


def test_b7_b10_preparation_checks_bytes_and_preserves_lot_labels(tmp_path, monkeypatch) -> None:
    manifest = preparation.source_manifest()
    rows = manifest["rows"]
    axis = np.array([1777.0, 1697.0, 1224.0, 1164.0])
    expected = {}
    decoded = []
    for position, row in enumerate(rows, start=1):
        filename = row["source"]
        payload = bytes([position])
        (tmp_path / filename).write_bytes(payload)
        expected[filename] = (len(payload), hashlib.sha256(payload).hexdigest())

    def read_verified_copy(path):
        assert path.parent != tmp_path
        decoded.append(path.name)
        return axis, np.full(axis.shape, path.read_bytes()[0])

    monkeypatch.setattr(preparation, "expected_files", lambda manifest: expected)
    monkeypatch.setattr(preparation, "read_transmittance", read_verified_copy)
    full, ward, digests = preparation.assemble(tmp_path, manifest)
    assert decoded == [row["source"] for row in rows]
    assert digests == {name: digest for name, (_, digest) in expected.items()}
    assert tuple(full.X.shape) == (30, 4)
    assert list(full.target) == [row["fuel_blend"] for row in rows]
    assert list(ward.sample_axis.labels) == manifest["ward_lots"]
    assert Counter(ward.target) == {"B7": 3, "B10": 6}
    lot_positions = {row["lot"]: position for position, row in enumerate(rows, start=1)}
    assert list(ward.X[:, 0]) == [lot_positions[lot] for lot in manifest["ward_lots"]]

    decoded.clear()
    (tmp_path / rows[-1]["source"]).write_bytes(b"\x00")
    with pytest.raises(ValueError, match="SHA-256 differs"):
        preparation.assemble(tmp_path, manifest)
    assert not decoded
