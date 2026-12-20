"""Attribute types, per-connection codes and the last check before release."""

import json

import pytest

from spectra_sherpa.app.services.inspection_disclosure import (
    WITHHELD,
    AttributePolicy,
    Disclosure,
    default_kind,
    new_policy,
    validate_overrides,
)


@pytest.mark.parametrize(
    "name",
    [
        "sample_id",
        "specimen_id",
        "lot_id",
        "wafer_id",
        "target_name",
        "measurement_id",
        "spectrum_filename",
        "PatientID",
        "Subject",
        "batch",
    ],
)
def test_identity_attributes_are_coded_by_default(name):
    assert default_kind(name) == "coded"


@pytest.mark.parametrize(
    "name",
    [
        "measurement_step",
        "wafer_sequence",
        "die_number",
        "channel",
        "metrology_tool",
        "chamber_name",
        "block",
        "Moisture",
    ],
)
def test_recorded_context_is_open_by_default(name):
    assert default_kind(name) == "open"


def test_codes_are_stable_within_a_connection_and_fresh_for_the_next():
    first, second = (AttributePolicy.from_stored(new_policy()) for _ in range(2))
    assert first.code("wafer_id", "0000000065") == first.code("wafer_id", "0000000065")
    assert first.code("wafer_id", "0000000065") != second.code("wafer_id", "0000000065")
    # The same recorded value keeps one code body across attributes, so a wafer is recognisable as a specimen.
    assert first.code("wafer_id", "x").split("-")[1] == first.code("specimen_id", "x").split("-")[1]
    assert first.code("wafer_id", "x").startswith("WAF-") and first.code("sample_id", "x").startswith("SMP-")


def test_ticks_override_defaults_and_only_differences_are_stored():
    stored = new_policy({"wafer_id": "open", "chamber_name": "coded", "sample_id": "coded"})
    assert stored["overrides"] == {"chamber_name": "coded", "sample_id": "coded", "wafer_id": "open"}
    disclosure = Disclosure(AttributePolicy.from_stored(stored))
    assert disclosure.value("wafer_id", "W123") == "W123"
    assert disclosure.value("chamber_name", "chamber_7") != "chamber_7"
    with pytest.raises(ValueError):
        validate_overrides({"wafer_id": "public"})


def test_grouping_columns_are_coded_unless_opened():
    disclosure = Disclosure(AttributePolicy.from_stored(new_policy()))
    disclosure.grouping.add("cultivar")
    assert disclosure.kind("cultivar") == "coded" and disclosure.value("cultivar", "Gala") != "Gala"
    opened = Disclosure(AttributePolicy.from_stored(new_policy({"cultivar": "open"})))
    opened.grouping.add("cultivar")
    assert opened.value("cultivar", "Gala") == "Gala"


def test_older_connections_send_no_attribute_values():
    disclosure = Disclosure(AttributePolicy.from_stored(None))
    assert disclosure.value("chamber_name", "chamber_7") is None and disclosure.kind("die_number") == "withheld"
    assert disclosure.release({"note": "seen at chamber_7"}) == {"note": f"seen at {WITHHELD}"}


def test_release_replaces_values_that_reached_labels_keys_and_errors():
    disclosure = Disclosure(AttributePolicy.from_stored(new_policy()))
    code = disclosure.value("wafer_id", "CANARY-WAFER-0042")
    short = disclosure.value("sample_id", "7")
    response = {
        "label": "Fit on CANARY-WAFER-0042 only",
        "CANARY-WAFER-0042": [1, "CANARY-WAFER-0042", "7", "17 samples, 7.5 nm"],
        "error": "wafer CANARY-WAFER-0042 missing",
    }
    released = disclosure.release(response)
    text = json.dumps(released)
    assert "CANARY-WAFER-0042" not in text and code in text
    # A short or numeric value is replaced only where it is the whole string.
    assert released[code] == [1, code, short, "17 samples, 7.5 nm"]
    # Part of a longer token is not an occurrence.
    assert disclosure.release("CANARY-WAFER-00421") == "CANARY-WAFER-00421"
