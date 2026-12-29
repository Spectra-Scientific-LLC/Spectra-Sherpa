"""Virtual Fab version 2: physical targets, sites, repeats and wafer geometry, without identity collisions."""

import hashlib
import importlib.util
import json
from collections import Counter
from pathlib import Path

import pytest

from spectra_sherpa.ingestion_errors import UnreadableSpectrumError
from spectra_sherpa.io.registry import builtin_registry

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("vf_targets", HERE.parent / "scripts/virtual_fab_targets_fixture.py")
fixture = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fixture)


def ingest(tmp_path, members=None):
    return builtin_registry.ingest(fixture.write(tmp_path / "targets.zip", members))


def reseal(members, change):
    """Apply a change to the data section and update every digest that depends on it."""
    data = json.loads(members["sherpa/manifest.json"])
    change(data, members)
    for record in data["measurements"]:
        if record["path"] in members:
            record["sha256"] = hashlib.sha256(members[record["path"]]).hexdigest()
    raw = json.dumps(data).encode()
    envelope = json.loads(members["virtual-fab.json"])
    envelope["sherpa"]["sha256"] = hashlib.sha256(raw).hexdigest()
    return {**members, "sherpa/manifest.json": raw, "virtual-fab.json": json.dumps(envelope).encode()}


def test_every_acquisition_keeps_its_own_identity(tmp_path):
    result = ingest(tmp_path)
    assert [asset.asset_id for asset in result.assets] == ["step_004_psi_deg", "step_004_delta_deg", "step_008_r"]
    for asset in result.assets:
        table = asset.dataset.sample_axis.sample_table
        rows = list(
            zip(*(table[k] for k in ("lot_id", "wafer_id", "die_number", "target_name", "site_index", "repeat_index")))
        )
        # 6 lots x 2 wafers x 4 dies x (G01 at two sites, G02, G03 twice).
        assert len(rows) == len(set(rows)) == 240
        assert len(set(table["measurement_id"])) == len(set(table["acquisition_id"])) == 240
        # 144 physical targets. Each name repeats on all 48 dies, so the name alone identifies nothing.
        assert len(set(table["target_instance_id"])) == 144
        assert Counter(table["target_name"]) == {"G01": 96, "G02": 48, "G03": 96}
        geometry = dict(zip(table["target_name"], table["target_geometry"]))
        assert geometry["G01"] == geometry["G02"] != geometry["G03"]
        locations = {name: (x, y) for name, x, y in zip(table["target_name"], table["target_x"], table["target_y"])}
        assert len(set(locations.values())) == 3
        assert set(table["target_location_frame"]) == {"die"} and set(table["target_location_units"]) == {"um"}
        assert set(table["measurement_position_frame"]) == {"wafer"}
        sites = {(n, s, x) for n, s, x in zip(table["target_name"], table["site_index"], table["site_x_um"])}
        assert {item for item in sites if item[0] == "G01"} == {("G01", "1", "-4"), ("G01", "2", "4")}
        assert {item[2] for item in sites if item[0] != "G01"} == {None}
        assert Counter(table["repeat_index"]) == {"1": 192, "2": 48}
        # No recorded diameter: the 300 mm default is labelled. The notch was recorded.
        assert set(table["wafer_diameter_mm"]) == {"300"} and set(table["wafer_diameter_source"]) == {"default"}
        assert set(table["wafer_notch_deg"]) == {"270"}
        # The modeling response is the measured width, not the nominal design.
        data = asset.dataset
        assert data.target_context.target_names == ["measured_cd_nm"] and data.target_context.target_units == "nm"
        assert len({round(float(v), 4) for v in data.target.ravel()}) > 200


@pytest.mark.parametrize(
    "mutation",
    ["repeat_identity", "repeat_acquisition", "outside_wafer", "half_site", "unknown_target", "die_frame"],
)
def test_contradictions_refuse_the_whole_package(tmp_path, mutation):
    def change(data, members):
        first, second = data["measurements"][0], data["measurements"][1]
        if mutation == "repeat_identity":
            second["metadata"].update(site_index=first["metadata"]["site_index"])
        elif mutation == "repeat_acquisition":
            second["metadata"]["acquisition_id"] = first["metadata"]["acquisition_id"]
        elif mutation == "outside_wafer":
            first["metadata"]["measurement_x_mm"] = "151"
        elif mutation == "half_site":
            del first["metadata"]["site_y_um"]
        elif mutation == "unknown_target":
            first["metadata"]["target_name"] = "G99"
        else:
            data["targets"][0]["location"]["frame"] = "wafer"

    with pytest.raises(UnreadableSpectrumError):
        ingest(tmp_path, reseal(fixture.build(), change))


def test_a_recorded_diameter_sets_the_wafer_boundary(tmp_path):
    def smaller(data, members):
        data["wafer"] = {"diameter_mm": 200.0}

    with pytest.raises(UnreadableSpectrumError):
        # Die 4 lies 117 mm from the centre, outside a 200 mm wafer.
        ingest(tmp_path, reseal(fixture.build(), smaller))


def test_the_qualification_package_is_reproducible(tmp_path):
    first, second = fixture.write(tmp_path / "a.zip"), fixture.write(tmp_path / "b.zip")
    assert first.read_bytes() == second.read_bytes()
    provenance = json.loads(fixture.build()["reproducibility/manifest.json"])
    assert provenance["seed"] == fixture.SEED and "Synthetic" in provenance["provenance"]


def test_version_1_output_is_unchanged():
    """The same fingerprint as the 0.7.9 baseline reader, so earlier imports keep their identity."""
    import tempfile

    from tests.test_virtual_fab_point_zip import package, write_package

    with tempfile.TemporaryDirectory() as folder:
        result = builtin_registry.ingest(write_package(Path(folder) / "v1.zip", *package()))
    digest = hashlib.sha256()
    for asset in result.assets:
        data = asset.dataset
        digest.update(asset.asset_id.encode())
        digest.update(data.X.tobytes())
        digest.update(data.target.tobytes())
        digest.update(json.dumps(data.sample_axis.sample_table, sort_keys=True).encode())
        meta = dict(data.meta)
        authority = dict(meta.pop("ingestion.authority"))
        # The test archive's own hash depends on when it was written.
        authority.pop("source_members")
        digest.update(json.dumps({"meta": meta, "authority": authority}, sort_keys=True, default=str).encode())
    assert digest.hexdigest() == "604a222d360d6d05b0d803b75f49d497cde46fc8cae4b22558f2ce5c841b9c4b"


def test_loaders_read_through_the_target_layer_to_their_exact_predecessors():
    import spectra_sherpa.app.services.dag.nodes  # noqa: F401
    from spectra_sherpa.app.services.dag.node_base import node_registry
    from spectra_sherpa.core.contract_compatibility import (
        _VIRTUAL_FAB_TARGET_READERS,
        _recorded_column_inspection_reader,
        _rpd_inspection_reader,
        _sst_and_merge_inspection_reader,
        _virtual_fab_target_inspection_reader,
        _wafer_identity_inspection_reader,
        previous_board_inspection_reader,
        stateless_application_predecessor_is_compatible,
    )

    for operation, (current, previous) in _VIRTUAL_FAB_TARGET_READERS.items():
        live = node_registry.get_metadata(operation).resolved_execution_contract()
        live = _recorded_column_inspection_reader(
            _sst_and_merge_inspection_reader(_wafer_identity_inspection_reader(live))
        )
        assert live.digest == current
        prior = _virtual_fab_target_inspection_reader(live)
        assert prior.digest == previous and _virtual_fab_target_inspection_reader(prior) is prior
        assert _rpd_inspection_reader(live).digest == previous
        # Only the Virtual Fab reader component differs between the two.
        changed = [
            (a["component_id"], a["digest"] != b["digest"])
            for a, b in zip(live.as_dict()["implementation_components"], prior.as_dict()["implementation_components"])
        ]
        assert [name for name, differs in changed if differs] == ["spectra_sherpa.io.formats.virtual_fab"]
        assert previous_board_inspection_reader(live).digest == previous_board_inspection_reader(prior).digest
        assert not stateless_application_predecessor_is_compatible(operation, previous, current)


def test_variable_selection_reads_through_to_its_exact_predecessor():
    import spectra_sherpa.app.services.dag.nodes  # noqa: F401
    from spectra_sherpa.app.services.dag.node_base import node_registry
    from spectra_sherpa.core.contract_compatibility import (
        _VARIABLE_SELECT_BINDING_READERS,
        _projection_inspection_reader,
        _rpd_inspection_reader,
        _study_inspection_reader,
        _variable_select_binding_inspection_reader,
        stateless_application_predecessor_is_compatible,
    )

    for operation, (current, previous) in _VARIABLE_SELECT_BINDING_READERS.items():
        newest = node_registry.get_metadata(operation).resolved_execution_contract()
        # Read the newer study and projected-score layers in reverse order.
        live = _projection_inspection_reader(_study_inspection_reader(newest))
        assert live.digest == current
        assert _variable_select_binding_inspection_reader(live).digest == previous
        assert _rpd_inspection_reader(newest).digest == previous
    current, previous = _VARIABLE_SELECT_BINDING_READERS["selection.variable_select"]
    assert stateless_application_predecessor_is_compatible("selection.variable_select", previous, current)
    assert not stateless_application_predecessor_is_compatible("selection.variable_select", current, previous)


def test_a_repeated_target_name_can_have_its_own_design_and_location(tmp_path):
    result = ingest(tmp_path)
    for asset in result.assets:
        table = asset.dataset.sample_axis.sample_table
        rows = list(
            zip(
                table["lot_id"],
                table["wafer_id"],
                table["die_number"],
                table["target_name"],
                table["target_geometry"],
                table["target_x"],
                table["target_y"],
            )
        )
        # No observation is dropped and every physical target keeps its own identity.
        assert len(rows) == 240 and len(set(table["target_instance_id"])) == 144
        assert table["target_instance_id"][0].count("/") == 2 and "L001/" not in table["target_instance_id"][0]
        design = {(lot, wafer, die, name): (geometry, x, y) for lot, wafer, die, name, geometry, x, y in rows}
        shared = ("line_width=50 space_width=50 nm", "1500", "-600")
        assert design[("L001", "L001-W01", "1", "G02")] == shared
        # The die-3 definition moves G02 on every wafer's die 3 but keeps its design.
        assert design[("L003", "L003-W02", "3", "G02")] == ("line_width=50 space_width=50 nm", "500", "500")
        # The most specific definition wins on that one wafer's die 3.
        assert design[("L002", "L002-W01", "3", "G02")] == ("line_width=60 space_width=40 nm", "700", "-700")
        assert design[("L002", "L002-W02", "3", "G02")][1:] == ("500", "500")
        assert {g for (lot, wafer, die, name), (g, _, _) in design.items() if name == "G03"} == {
            "line_width=40 space_width=60 nm",
            "line_width=45 space_width=55 nm",
        }
        assert {w for (lot, w, die, name), (g, _, _) in design.items() if g.startswith("line_width=45")} == {"L001-W02"}
        # Sites and repeats are untouched by the target definitions.
        assert Counter(table["repeat_index"]) == {"1": 192, "2": 48}
        recorded = asset.dataset.get_extra("virtual_fab.targets")
        assert set(recorded) == {
            "G01",
            "G02",
            "G03",
            "G02 [die_number=3]",
            "G02 [lot_id=L002, wafer_id=L002-W01, die_number=3]",
            "G03 [wafer_id=L001-W02]",
        }
        assert recorded["G03 [wafer_id=L001-W02]"]["scope"] == {"wafer_id": "L001-W02"}


@pytest.mark.parametrize("problem", ["same_scope", "tie", "missing", "bad_scope", "empty_scope"])
def test_scoped_target_definitions_refuse_ambiguity(tmp_path, problem):
    def change(data, members):
        base = data["targets"][1]  # G02
        if problem == "same_scope":
            data["targets"] += [{**base, "scope": {"die_number": "3"}}, {**base, "scope": {"die_number": "3"}}]
        elif problem == "tie":
            # Equally specific on L001's die 2: one scope names the die, the other the lot.
            data["targets"] += [{**base, "scope": {"die_number": "2"}}, {**base, "scope": {"lot_id": "L001"}}]
        elif problem == "missing":
            # Only scoped definitions remain for G02, so G02 on die 1 has none.
            data["targets"][1] = {**base, "scope": {"die_number": "4"}}
        elif problem == "bad_scope":
            data["targets"].append({**base, "scope": {"site_index": "1"}})
        else:
            data["targets"].append({**base, "scope": {}})

    with pytest.raises(UnreadableSpectrumError):
        ingest(tmp_path, reseal(fixture.build(), change))


def test_scoped_designs_reach_the_assistant_with_coded_lots_and_wafers(tmp_path):
    from spectra_sherpa.app.services.inspection_disclosure import AttributePolicy, Disclosure, new_policy
    from spectra_sherpa.app.services.inspection_sources import describe_contents

    asset = ingest(tmp_path).assets[0]
    disclosure = Disclosure(AttributePolicy.from_stored(new_policy()))
    released = disclosure.release(describe_contents(asset.dataset, disclosure))
    designs = released["coordinates"]["target_designs"]
    scopes = [design["scope"] for design in designs if design["scope"]]
    assert len(designs) == 6 and len(scopes) == 3
    assert {"die_number": "3"} in scopes
    text = json.dumps(released)
    for identity in ("L002-W01", "L001-W02", '"L002"'):
        assert identity not in text
    full = next(scope for scope in scopes if len(scope) == 3)
    assert full["die_number"] == "3" and full["lot_id"].startswith("LOT-") and full["wafer_id"].startswith("WAF-")


def test_a_wafer_that_changes_lots_stays_the_same_wafer(tmp_path):
    """A lot is the carrier at one step. After a reshuffle the wafer, its dies and its targets are unchanged."""

    def reshuffle(data, members):
        for record in data["measurements"]:
            row = record["metadata"]
            if row["measurement_step"] == "8" and row["wafer_id"] == "L001-W01":
                row.update(lot_id="L006", wafer_sequence="25", chamber_name="chamber_9")

    result = ingest(tmp_path, reseal(fixture.build(), reshuffle))
    before, after = (result.assets[i].dataset.sample_axis.sample_table for i in (0, -1))

    def targets(table):
        return {t for t, wafer in zip(table["target_instance_id"], table["wafer_id"]) if wafer == "L001-W01"}

    lots = {lot for lot, wafer in zip(after["lot_id"], after["wafer_id"]) if wafer == "L001-W01"}
    assert lots == {"L006"}
    assert targets(before) == targets(after) and len(targets(after)) == 12


def test_one_wafer_cannot_be_two_wafers_in_two_lots(tmp_path):
    """A slot label such as W01 is not a wafer ID. Reusing it in another lot is refused, not merged."""

    def slot_labels(data, members):
        for record in data["measurements"]:
            row = record["metadata"]
            row["wafer_id"] = "W" + row["wafer_id"][-2:]
        data["targets"] = [t for t in data["targets"] if "wafer_id" not in t.get("scope", {})]

    with pytest.raises(UnreadableSpectrumError):
        ingest(tmp_path, reseal(fixture.build(), slot_labels))


def test_a_wafer_keeps_one_slot_and_chamber_within_a_step(tmp_path):
    def change(data, members):
        data["measurements"][0]["metadata"]["chamber_name"] = "chamber_9"

    with pytest.raises(UnreadableSpectrumError):
        ingest(tmp_path, reseal(fixture.build(), change))
