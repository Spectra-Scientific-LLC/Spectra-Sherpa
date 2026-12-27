"""Datasets, portfolios and executed group overlap over MCP, on the synthetic wafer project."""

import json

import pytest

from spectra_sherpa.app.services.inspection_bridge import InspectionRefused
from spectra_sherpa.app.services.inspection_grants import issue_inspection_credential
from spectra_sherpa.app.services.inspection_partitions import overlap
from tests.scientific_project import project_builder, science  # noqa: F401

READS = (
    ("list_datasets", lambda s: {}),
    ("describe_dataset", lambda s: {"dataset_id": s.dataset_id}),
    ("describe_dataset", lambda s: {"dataset_id": s.dataset_id, "file_id": s.file_ids[0]}),
    ("list_portfolios", lambda s: {}),
    ("get_portfolio", lambda s: {"portfolio_id": s.portfolios["curated"]["id"]}),
    ("list_workflows", lambda s: {}),
    ("inspect_workflow", lambda s: {"workflow_id": s.sheets["grouped"]}),
    ("list_runs", lambda s: {}),
    ("get_run", lambda s: {"run_id": s.runs["grouped"]}),
    ("get_run_settings", lambda s: {"run_id": s.runs["grouped"]}),
    ("get_results", lambda s: {"run_id": s.runs["grouped"]}),
)


def identities() -> set[str]:
    return project_builder.identities()


async def answers(science, client):  # noqa: F811
    found = {}
    for operation, arguments in READS:
        try:
            found[operation + json.dumps(arguments(science))] = await science.read(
                client, operation, **arguments(science)
            )
        except InspectionRefused as exc:
            found[operation] = exc.code
    return found


def leaked(response, values) -> set[str]:
    text = json.dumps(response)
    return {value for value in values if f'"{value}"' in text or f"{value} " in text or f" {value}" in text}


@pytest.mark.parametrize("client", ["full", "designs", "methods", "legacy"])
async def test_no_identity_leaves_at_any_consent_level(science, client):  # noqa: F811
    assert not leaked(await answers(science, client), identities())


async def test_opened_attributes_leave_as_recorded_and_others_stay_coded(
    science, test_session, test_user  # noqa: F811
):
    science.grants["open"] = await issue_inspection_credential(
        test_session,
        test_user,
        science.project_id,
        "Claude open wafers",
        project_summaries=True,
        retained_results=True,
        # specimen_id holds the same values as wafer_id here, so both must be opened.
        attribute_choices={"wafer_id": "open", "specimen_id": "open", "chamber_name": "coded"},
    )
    science.grants["half"] = await issue_inspection_credential(
        test_session,
        test_user,
        science.project_id,
        "Claude wafers only",
        project_summaries=True,
        attribute_choices={"wafer_id": "open"},
    )
    await test_session.commit()
    half = await science.read("half", "describe_dataset", dataset_id=science.dataset_id, file_id=science.file_ids[0])
    # A value that is coded anywhere in an answer stays coded everywhere, so no code is shown next to its value.
    half_wafers = next(row for row in half["attributes"] if row["name"] == "wafer_id")
    assert half_wafers["kind"] == "open" and all(row["value"].startswith("SPC-") for row in half_wafers["values"])
    detail = await science.read("open", "describe_dataset", dataset_id=science.dataset_id, file_id=science.file_ids[0])
    attributes = {row["name"]: row for row in detail["attributes"]}
    assert attributes["wafer_id"]["kind"] == "open"
    opened = {row["value"] for row in attributes["wafer_id"]["values"]}
    # Each wafer ID contains its lot ID. Lots stay coded, so the lot part of an opened wafer is coded too.
    assert len(opened) == 12 and all(value.startswith("LOT-") and value[-4:] in {"-W01", "-W02"} for value in opened)
    assert attributes["chamber_name"]["kind"] == "coded"
    assert all(row["value"].startswith("VAL-") for row in attributes["chamber_name"]["values"])
    assert not leaked(detail, identities())


async def test_codes_are_fresh_for_each_connection_and_consistent_within_one(
    science, test_session, test_user  # noqa: F811
):
    science.grants["second"] = await issue_inspection_credential(
        test_session, test_user, science.project_id, "Claude again", project_summaries=True, retained_results=True
    )
    await test_session.commit()

    async def wafer_codes(client):
        detail = await science.read(
            client, "describe_dataset", dataset_id=science.dataset_id, file_id=science.file_ids[0]
        )
        return [row["value"] for row in next(a for a in detail["attributes"] if a["name"] == "wafer_id")["values"]]

    first = await wafer_codes("full")
    assert first == await wafer_codes("full") and set(first).isdisjoint(await wafer_codes("second"))


async def test_measurement_identity_and_coordinates(science):  # noqa: F811
    detail = await science.read("full", "describe_dataset", dataset_id=science.dataset_id, file_id=science.file_ids[0])
    levels = {row["level"]: row["distinct"] for row in detail["measurement_identity"]["levels"]}
    assert levels | {"lot": 6, "wafer": 12, "target": 144, "target_name": 3, "site": 2, "repeat": 2} == levels
    assert detail["measurement_identity"]["not_recorded"] == []
    coordinates = detail["coordinates"]
    assert coordinates["alignment"] == "unevaluated"
    assert (
        coordinates["measurement_position"]["frame"] == "wafer" and coordinates["measurement_position"]["units"] == "mm"
    )
    designs = coordinates["target_designs"]
    # Three shared definitions and three scoped to a die, a wafer, or a wafer's die.
    assert [d["location"]["frame"] for d in designs] == ["die"] * 6
    assert len({json.dumps(d["geometry"]) for d in designs}) == 4
    assert sorted(sorted(d["scope"]) for d in designs if d["scope"]) == [
        ["die_number"],
        ["die_number", "lot_id", "wafer_id"],
        ["wafer_id"],
    ]
    assert coordinates["wafer"] == {"diameter_mm": 300.0, "diameter_source": "default", "notch_deg": 270.0}
    assert detail["responses"] == [{"name": "measured_cd_nm", "units": "nm", "type": "continuous", "missing": 0}]
    assert detail["parsing"]["package_schema"] == "virtual-fab-point-spectra/2"
    assert detail["source_exclusions"] == {"included": 240, "excluded": 0}


async def test_portfolios_keep_their_source_relationship_and_curation(science):  # noqa: F811
    listed = (await science.read("full", "list_portfolios"))["portfolios"]
    assert [(row["name"], row["group_column"], row["included"]) for row in listed] == [
        ("Step 4 Psi by wafer", "wafer_id", 240),
        ("Step 4 Psi by lot", "lot_id", 240),
        ("Step 4 Psi without two drifted sites", "wafer_id", 238),
    ]
    assert {row["dataset_id"] for row in listed} == {science.dataset_id}
    curated = await science.read("full", "get_portfolio", portfolio_id=science.portfolios["curated"]["id"])
    assert curated["verification"] == "matches_source" and curated["kind"] == "curated"
    assert curated["curation"]["excluded"] == 2 and curated["curation"]["action"] == "exclude"
    # The scientist typed the two sample IDs in the reason; both leave as the same codes as in the list.
    assert all(code in curated["curation"]["reason"] for code in curated["curation"]["excluded_samples"])
    assert curated["curation"]["based_on_portfolio"] == science.portfolios["grouped"]["id"]
    assert (await science.read("full", "list_datasets"))["datasets"][0]["portfolio_count"] == 3


async def test_consent_and_project_boundaries(science, test_session, test_user):  # noqa: F811
    for operation, arguments in (("list_datasets", {}), ("get_portfolio", {"portfolio_id": 1})):
        with pytest.raises(InspectionRefused, match="project_summary_consent_required"):
            await science.read("methods", operation, **arguments)
    other = await issue_inspection_credential(
        test_session, test_user, science.other_project_id, "Claude other", project_summaries=True, retained_results=True
    )
    await test_session.commit()
    science.grants["other"] = other
    assert (await science.read("other", "list_datasets"))["datasets"] == []
    for operation, arguments in (
        ("describe_dataset", {"dataset_id": science.dataset_id}),
        ("get_portfolio", {"portfolio_id": science.portfolios["grouped"]["id"]}),
        ("get_run_settings", {"run_id": science.runs["grouped"]}),
    ):
        with pytest.raises(InspectionRefused, match="object_unavailable"):
            await science.read("other", operation, **arguments)
    with pytest.raises(InspectionRefused, match="retained_result_consent_required"):
        await science.read("designs", "get_run_settings", run_id=science.runs["grouped"])


async def test_older_connections_receive_no_attribute_values(science):  # noqa: F811
    detail = await science.read(
        "legacy", "describe_dataset", dataset_id=science.dataset_id, file_id=science.file_ids[0]
    )
    assert {row["kind"] for row in detail["attributes"] if row["name"]} == {"withheld"}
    assert all("values" not in row for row in detail["attributes"])
    curated = await science.read("legacy", "get_portfolio", portfolio_id=science.portfolios["curated"]["id"])
    assert curated["curation"]["excluded_samples"] == [None, None]
    assert "[withheld]" in curated["curation"]["reason"]


async def test_executed_overlap_supports_unseen_wafers_but_not_unseen_lots(science):  # noqa: F811
    (wafers,) = (await science.read("full", "get_run_settings", run_id=science.runs["grouped"]))["partitions"]
    verdicts = {row["level"]: (row["groups_in_both"], row["verdict"]) for row in wafers["levels"]}
    assert wafers["assignment_source"] == "executed" and wafers["executed_group_column"] == "wafer_id"
    assert wafers["training_observations"] + wafers["test_observations"] == 240
    assert verdicts["executed_grouping"] == (0, "disjoint") and verdicts["target"] == (0, "disjoint")
    # Whole wafers were held out, but the test wafers' lots also have wafers in training.
    assert verdicts["lot"][1] == "overlap_detected" and verdicts["lot"][0] >= 1
    (lots,) = (await science.read("full", "get_run_settings", run_id=science.runs["by_lot"]))["partitions"]
    assert {row["verdict"] for row in lots["levels"]} == {"disjoint"}
    assert lots["training_observations"] + lots["test_observations"] == 240


def test_overlap_verdicts_for_missing_membership_and_known_overlap():
    train = {"wafer_id": ["A", "A", "B", None]}
    test = {"wafer_id": ["C", "B"]}
    found = overlap(train, test, 4, 2, "wafer", ("wafer_id",), True)
    assert (found.groups_in_both, found.observations_without_membership, found.verdict) == (1, 1, "overlap_detected")
    found = overlap({"wafer_id": ["A", None]}, {"wafer_id": ["C"]}, 2, 1, "wafer", ("wafer_id",), True)
    assert found.verdict == "not_established"
    found = overlap({"wafer_id": ["A"]}, {"wafer_id": ["C"]}, 1, 1, "wafer", ("wafer_id",), True)
    assert found.verdict == "disjoint"
    # A level that was not recorded is not evaluated, never assumed disjoint.
    assert overlap({}, {}, 1, 1, "die", ("die_number",), False) is None


async def test_held_out_groups_in_a_design_leave_as_the_same_codes(science, auth_client):  # noqa: F811
    sheet = (await auth_client.get(f"/api/v1/workflows/{science.sheets['grouped']}")).json()
    for node in sheet["nodes"]:
        if node["node_id"] == "partition_1":
            node["parameters"] = {
                "split_method": "group_holdout",
                "held_out_groups": ["L001-W01", "L004-W02"],
                "validation_goal": "unseen_specimens",
            }
    nodes = [
        {k: n[k] for k in ("node_id", "node_type", "label", "parameters", "position_x", "position_y")}
        for n in sheet["nodes"]
    ]
    edges = [{k: e[k] for k in ("from_node_id", "to_node_id", "from_output", "to_input")} for e in sheet["edges"]]
    saved = await auth_client.put(
        f"/api/v1/workflows/{science.sheets['grouped']}", json={"nodes": nodes, "edges": edges}
    )
    assert saved.status_code == 200, saved.text
    design = await science.read("full", "inspect_workflow", workflow_id=science.sheets["grouped"])
    assert not leaked(design, identities())
    split = next(step for step in design["steps"] if step["node_id"] == "partition_1")
    held = split["settings"]["held_out_groups"]
    detail = await science.read("full", "describe_dataset", dataset_id=science.dataset_id, file_id=science.file_ids[0])
    wafers = {row["value"] for row in next(a for a in detail["attributes"] if a["name"] == "wafer_id")["values"]}
    # Same connection, same attribute: the held-out wafers are recognisable among the dataset's wafers.
    assert len(held) == 2 and set(held) <= wafers


async def test_vip_assisted_starter_runs_on_a_grouped_portfolio(science, auth_client):  # noqa: F811
    """Variable selection keeps the attached target and groups exact for the model fitted after it."""
    view = science.portfolios["grouped"]
    selection = view["selection"]
    binding = {
        "source": "experiment",
        "experiment_id": science.dataset_id,
        "stage": "raw",
        "file_ids": [science.file_ids[0]],
        "all_files": False,
        "target_authority": selection["target_authority"],
        "group_column": "wafer_id",
        "dataset_view_id": view["id"],
        "dataset_view_sha256": view["selection_sha256"],
    }
    sheet = await auth_client.post(
        f"/api/v1/workflow-templates/{science.template_id}/instantiate",
        json={
            "workflow_name": "VIP-assisted PLS",
            "project_id": science.project_id,
            "data_bindings": {"data_1": binding},
        },
    )
    assert sheet.status_code == 201, sheet.text
    executed = (await auth_client.post(f"/api/v1/workflows/{sheet.json()['id']}/execute", json={})).json()
    assert executed["status"] == "completed", executed.get("error")
    run = await science.read("full", "get_run", run_id=executed["run_id"])
    assert {model["node_id"] for model in run["models"]} == {"pls_full", "pls_reduced"}
    assert all(model["fitted_components"] == model["settings"]["n_components"] for model in run["models"])


async def test_scoped_target_designs_survive_portfolios_and_saved_runs(science, auth_client):  # noqa: F811
    """Each physical target keeps its own design and location through a portfolio-bound Run."""
    fixture = project_builder.targets_fixture()
    expected = {}
    for lot in range(1, fixture.LOTS + 1):
        for wafer in range(1, fixture.WAFERS + 1):
            lot_id, wafer_id = f"L{lot:03d}", f"L{lot:03d}-W{wafer:02d}"
            for die in fixture.DIES:
                for name in ("G01", "G02", "G03"):
                    design = fixture.design(lot_id, wafer_id, die, name)
                    width = design["geometry"]["parameters"]
                    expected[f"{wafer_id}/{die}/{name}"] = (
                        f"line_width={width['line_width']:g} space_width={width['space_width']:g} nm",
                        f"{design['location']['x']:g}",
                        f"{design['location']['y']:g}",
                    )
    assert len(expected) == 144 and len(set(expected.values())) == 6
    for key, run in science.runs.items():
        response = await auth_client.get(
            f"/api/v1/runs/{run}/outputs/data_1/default", params={"project_id": science.project_id}
        )
        assert response.status_code == 200, response.text[:300]
        # The retained data output keeps the measurement table on its sample axis.
        table = response.json()["value"]["y_axis"]["sample_table"]
        recorded = {
            instance: (geometry, x, y)
            for instance, geometry, x, y in zip(
                table["target_instance_id"], table["target_geometry"], table["target_x"], table["target_y"]
            )
        }
        # The portfolio selected all 240 measurements, so every physical target is present with its own design.
        assert recorded == expected, key
        assert len(table["target_instance_id"]) == 240


async def test_group_lookup_cancellation_returns_inspection_capacity(science, monkeypatch):  # noqa: F811
    import asyncio

    from spectra_sherpa.app.services import inspection_sources
    from spectra_sherpa.app.services.inspection_bridge import InspectionBridge

    async def cancelled(*args):
        raise asyncio.CancelledError()

    bridge = InspectionBridge(concurrency=1)
    grant = science.grants["full"]
    kwargs = dict(
        token=grant.token,
        client_id=grant.identity.client_id,
        project_id=grant.identity.project_id,
        operation="list_datasets",
        arguments={},
    )
    with monkeypatch.context() as patch:
        patch.setattr(inspection_sources, "project_grouping", cancelled)
        with pytest.raises(asyncio.CancelledError):
            await bridge.call(science.sessions, **kwargs)
    assert await bridge.call(science.sessions, **kwargs)
