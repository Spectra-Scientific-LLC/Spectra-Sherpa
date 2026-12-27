"""Attribute types, per-connection codes and the last check before release."""

import json
import re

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
    # Numbers stay numbers; 17 and 7.5 are not the identity 7.
    assert released[code] == [1, code, short, "17 samples, 7.5 nm"]
    # Part of a longer token is not an occurrence.
    assert disclosure.release("CANARY-WAFER-00421") == "CANARY-WAFER-00421"


@pytest.mark.parametrize("legacy", [False, True])
def test_short_and_numeric_identities_never_leave_inside_text(legacy):
    disclosure = Disclosure(AttributePolicy.from_stored(None if legacy else new_policy()))
    identities = {"sample_id": "123", "lot_id": "42", "wafer_id": "7", "target": "A", "specimen_id": "B2"}
    for attribute, value in identities.items():
        disclosure.value(attribute, value)
    science = {"n_samples": 123, "wavelength_nm": 42.0, "rmse": 0.7, "folds": 7, "lv": [1, 2, 3]}
    response = {
        "reason": "Excluded sample 123 after review",
        "label": "Lot 42, wafer 7",
        "warning": {"warning": "Lot 123 and wafer 456"},
        "link": "/runs/9/samples/123",
        "error": "target A is missing",
        "list": ["ID 42", "specimen B2 (edge)", "sample 123."],
        "123": "keyed by identity",
        "Lot 42": "composite key",
        "Lot 7": "second composite key",
        "metrics": science,
        "notes": ["17 samples, 7.5 nm", "RMSE 0.7 at 1230 nm", "A1 band", "v7 grid", "1.23e-4"],
    }
    released = disclosure.release(response)

    def strings(item):
        if isinstance(item, str):
            yield item
        elif isinstance(item, list):
            for part in item:
                yield from strings(part)
        elif isinstance(item, dict):
            for name, part in item.items():
                yield name
                yield from strings(part)

    # Identities travel as text; numbers sent as numbers are scientific values and stay.
    text = "\n".join(strings(released))
    for value in identities.values():
        assert re.search(rf"(?<![A-Za-z0-9.]){re.escape(value)}(?![A-Za-z0-9]|\.\d)", text) is None, value
    assert released["metrics"] == science
    assert released["notes"] == ["17 samples, 7.5 nm", "RMSE 0.7 at 1230 nm", "A1 band", "v7 grid", "1.23e-4"]
    for field in ("reason", "label", "link", "error"):
        assert released[field] == WITHHELD
    assert released["warning"] == {"warning": WITHHELD}
    assert released["list"] == [WITHHELD] * 3
    # Composite keys are withheld without merging their entries.
    withheld_keys = sorted(v for k, v in released.items() if k.startswith(WITHHELD))
    expected_keys = ["composite key", "second composite key"] + (["keyed by identity"] if legacy else [])
    assert withheld_keys == sorted(expected_keys)
    assert disclosure.release("123") == (WITHHELD if legacy else disclosure.released["123"])


@pytest.mark.parametrize("policy", ["default", "class_coded", "legacy"])
def test_describe_contents_reports_categorical_responses_without_identities(policy):
    import numpy as np

    from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis, SherpaDataset, SpectralAxis, TargetContext
    from spectra_sherpa.app.services.inspection_sources import describe_contents

    sample_ids = ["123", "42", "7", "A", "B2", "908"]
    lots = ["17", "17", "9", "9", "9", "17"]
    classes = ["Greece", "Spain", "", "NA", None, "Spain"]
    dataset = SherpaDataset(
        X=np.arange(6 * 5, dtype=float).reshape(6, 5),
        feature_axis=SpectralAxis(values=np.linspace(800.0, 1000.0, 5), units="cm-1", title="Wavenumber"),
        sample_axis=SampleAxis(
            labels=sample_ids, sample_table={"sample_id": sample_ids, "lot_id": lots, "country": classes}
        ),
        units="absorbance",
        data_role="X_spectra",
    )
    dataset.target = np.asarray(classes, dtype=object)
    dataset.target_context = TargetContext(target_type="categorical", target_name="country", target_names=["country"])
    overrides = {"country": "coded"} if policy == "class_coded" else {}
    disclosure = Disclosure(AttributePolicy.from_stored(None if policy == "legacy" else new_policy(overrides)))
    released = disclosure.release(describe_contents(dataset, disclosure, {"group_column": "lot_id"}))

    (response,) = released["responses"]
    assert response == {"name": "country", "units": None, "type": "categorical", "missing": 3}
    assert released["dimensions"] == {"shape": [6, 5], "n_samples": 6}
    text = json.dumps(released)
    for value in sample_ids + ["17", "9"]:
        assert re.search(rf'"{re.escape(value)}"|(?<![A-Za-z0-9.]){re.escape(value)}(?![A-Za-z0-9]|\.\d)', text) is None
    # A class is context, open by default; it is coded when the scientist ticks it.
    assert ('"Greece"' in text) == (policy == "default")


def test_filter_and_holdouts_follow_the_active_branch_only():
    from spectra_sherpa.app.services import inspection_disclosure as policy
    from spectra_sherpa.app.services.inspection_settings import project_steps

    disclosure = Disclosure(AttributePolicy.from_stored(new_policy({"country": "open", "subject": "coded"})))
    token = policy.bind(disclosure)
    try:
        nodes = [
            {"node_id": "first", "parameters": {"group_column": "country"}},
            {"node_id": "second", "parameters": {"group_column": "subject"}},
            {
                "node_id": "labels",
                "parameters": {
                    "field": "sample_label",
                    "sample_table_column": "country",
                    "pattern": "private-label",
                    "filter_values": ["private-label"],
                },
            },
            *[
                {"node_id": name, "parameters": {"held_out_groups": ["private-group"]}}
                for name in ("split", "mixed", "orphan")
            ],
        ]
        edges = [
            {"from_node_id": src, "to_node_id": dst}
            for src, dst in (("first", "mixed"), ("second", "mixed"), ("second", "split"))
        ]
        result = {s["node_id"]: s["settings"] for s in project_steps(nodes, edges, {}, [])}
        assert "private-label" not in json.dumps(result)
        assert result["split"]["held_out_groups"] == [disclosure.value("subject", "private-group")]
        assert result["mixed"]["held_out_groups"] == {"omitted": "unresolved_attribute"}
        assert result["orphan"]["held_out_groups"] == {"omitted": "unresolved_attribute"}
    finally:
        policy.unbind(token)


def test_coordinate_projections_respect_coding_and_missing_positions():
    from types import SimpleNamespace

    from spectra_sherpa.app.services.inspection_sources import _coordinates

    dataset = SimpleNamespace(get_extra=lambda _: {"design": {"x": 12345, "y": 12346}})
    table = {
        "wafer_notch_deg": ["270"],
        "site_x_um": [None],
        "site_y_um": [None],
        "measurement_x_mm": [54321],
        "measurement_y_mm": [54322],
    }
    restrictions = dict.fromkeys(["target_x", "target_y", "wafer_notch_deg", "measurement_x_mm"], "coded")
    for stored in (None, new_policy(restrictions)):
        result = _coordinates(table, dataset, Disclosure(AttributePolicy.from_stored(stored)))
        assert all(str(value) not in json.dumps(result) for value in (270, 12345, 12346, 54321))
    table["wafer_notch_deg"] = ["0"]
    result = _coordinates(table, dataset, Disclosure(AttributePolicy.from_stored(new_policy())))
    assert result["wafer"]["notch_deg"] == 0
    assert result["site_position"]["distinct_positions"] == 0


def test_unknown_group_and_legacy_policy_do_not_prove_matching_settings():
    from spectra_sherpa.app.services.inspection_settings import compare_recorded_settings, project_steps

    def run(name, group):
        nodes = [{"node_id": "a", "node_type": "data.partition"}]
        return {"steps": project_steps(nodes, [], {"a": {"held_out_groups": [name], **group}}, [])}

    for params in ({}, {"group_column": "wafer_id"}):
        changes, warning = compare_recorded_settings(run("private-a", params), run("private-b", params))
        assert warning and not changes


@pytest.mark.parametrize(
    ("name", "coded"),
    [
        ("LOT123_W05", True),
        ("LOT123 W05 (+3 more)", True),
        ("Repeat of LOT123_W05, second try", True),
        ("Diesel cetane study", False),
    ],
)
def test_a_dataset_name_taken_from_a_file_leaves_only_as_a_code(name, coded):
    from spectra_sherpa.app.services.inspection_sources import _dataset_label

    disclosure = Disclosure(AttributePolicy.from_stored(new_policy()))
    label = _dataset_label(disclosure, name, {"LOT123_W05.csv", "notes.txt"})
    assert (label != name) is coded
    # The last check also replaces the name wherever else it appears in the answer.
    assert ("LOT123" in str(disclosure.release({"name": label, "note": f"From {name}"}))) is False
