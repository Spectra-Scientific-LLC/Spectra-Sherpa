"""One installation, live project grants and explicit workbook selection."""

import pytest
from sqlalchemy import select, update

from spectra_sherpa.app.models.inspection_grant import InspectionCall
from spectra_sherpa.app.models.project import Project
from spectra_sherpa.app.services import inspection_projects as projects
from spectra_sherpa.app.services.inspection_bridge import LOCAL_OPERATIONS, InspectionBridge, InspectionRefused
from spectra_sherpa.app.services.inspection_grants import (
    InspectionAccessDenied,
    grant_inspection_project,
    pair_inspection_client,
    revoke_inspection_credential,
)
from spectra_sherpa.mcp.catalog import paired_registry
from tests.inspection_navigation_fixtures import navigation  # noqa: F401
from tests.test_inspection_pairing import managed  # noqa: F401


def test_managed_schema_is_explicit_and_read_only():
    registry = paired_registry()
    assert registry.operation_names() == LOCAL_OPERATIONS | {"list_projects"}
    for name in registry.operation_names():
        definition, _ = registry.get(name)
        assert definition.mutation == "read" and definition.distribution == "oss"
        schema = definition.parameters
        routed = name not in projects.METHODS | {"list_projects"}
        assert ("project_id" in schema.get("required", [])) == routed
        assert ("project_id" in schema["properties"]) == routed


async def read(nav, pairing, operation="list_projects", **arguments):
    return await projects.paired_call(
        InspectionBridge(timeout_seconds=30),
        nav.sessions,
        token=pairing.token,
        client_id=pairing.pairing_id,
        operation=operation,
        arguments=arguments,
    )


async def test_routing_across_workbooks(managed, test_user):  # noqa: F811
    nav, pair = managed
    a, b, c = [nav.projects[k].id for k in "ABC"]
    async with nav.sessions.begin() as db:
        await grant_inspection_project(db, test_user, pair.pairing_id, c)
    empty = await read(nav, pair)
    assert empty == {"schema_version": "sherpa-navigation/1", "items": [], "next_offset": None}
    assert (await read(nav, pair, "list_node_types", limit=1))["items"]
    async with nav.sessions.begin() as db:
        await db.execute(update(Project).where(Project.id.in_([a, b])).values(name="Repeated"))
        first = await grant_inspection_project(
            db, test_user, pair.pairing_id, a, project_summaries=True, retained_results=True
        )
        second = await grant_inspection_project(db, test_user, pair.pairing_id, b, project_summaries=True)
        other = await pair_inspection_client(db, test_user, "ChatGPT")
        await grant_inspection_project(db, test_user, other.pairing_id, a, project_summaries=True)
    page = await read(nav, pair, limit=1)
    assert page["items"] == [{"project_id": a, "name": "Repeated"}]
    assert page["next_offset"] == 1
    more = await read(nav, pair, limit=1, offset=1)
    assert more["items"] == [{"project_id": b, "name": "Repeated"}] and more["next_offset"] is None
    for args in ({}, {"project_id": True}, {"project_id": str(a)}, {"project_id": 2**53}):
        with pytest.raises(InspectionRefused, match="invalid_arguments"):
            await read(nav, pair, "inspect_workflow", workflow_id=nav.sheets["ABaseline"].id, **args)
    for key in ("ABaseline", "BBaseline", "ABaseline"):
        sheet = nav.sheets[key].id
        result = await read(nav, pair, "inspect_workflow", project_id=nav.projects[key[0]].id, workflow_id=sheet)
        assert result["name"] == nav.sheets[key].name and result["node_count"]
    with pytest.raises(InspectionRefused, match="object_unavailable"):
        await read(nav, pair, "inspect_workflow", project_id=a, workflow_id=nav.sheets["BBaseline"].id)
    assert {row["id"] for row in (await read(nav, pair, "list_runs", project_id=a))["runs"]} == {
        nav.runs["ABaseline"].id,
        nav.runs["AMSC"].id,
    }
    for forbidden in (c, 999999):
        with pytest.raises(InspectionAccessDenied):
            await read(nav, pair, "inspect_workflow", project_id=forbidden, workflow_id=nav.sheets["ABaseline"].id)
    with pytest.raises(InspectionRefused):
        await read(nav, pair, "list_runs", project_id=b)
    with pytest.raises(InspectionRefused):
        await read(nav, pair, "get_run", project_id=a, run_id=nav.runs["BBaseline"].id)
    async with nav.sessions.begin() as db:
        await revoke_inspection_credential(db, test_user, first.client_id)
    assert (await read(nav, pair))["items"] == more["items"]
    assert (await read(nav, other))["items"] == page["items"]
    with pytest.raises(InspectionAccessDenied):
        await read(nav, pair, "inspect_workflow", project_id=a, workflow_id=nav.sheets["ABaseline"].id)
    assert await read(nav, pair, "inspect_workflow", project_id=b, workflow_id=nav.sheets["BBaseline"].id)
    async with nav.sessions() as db:
        logged = await db.scalars(select(InspectionCall.client_id).where(InspectionCall.operation == "list_projects"))
        assert {first.client_id, second.client_id} <= set(logged)


async def test_regrant_before_discovery_release_denies_old_page(managed, test_user, monkeypatch):  # noqa: F811
    nav, pair = managed
    a = nav.projects["A"].id
    async with nav.sessions.begin() as db:
        first = await grant_inspection_project(db, test_user, pair.pairing_id, a, project_summaries=True)
    original = projects._page

    async def race(*args):
        result = await original(*args)
        monkeypatch.setattr(projects, "_page", original)
        async with nav.sessions.begin() as db:
            await revoke_inspection_credential(db, test_user, first.client_id)
            await grant_inspection_project(db, test_user, pair.pairing_id, a, project_summaries=True)
        return result

    monkeypatch.setattr(projects, "_page", race)
    with pytest.raises(InspectionAccessDenied):
        await read(nav, pair)
    async with nav.sessions() as db:
        rows = (await db.scalars(select(InspectionCall).where(InspectionCall.operation == "list_projects"))).all()
        assert [(row.client_id, row.outcome, row.response_bytes) for row in rows] == [
            (first.client_id, "access_denied", 0)
        ]
    assert (await read(nav, pair))["items"] == [{"project_id": a, "name": "A"}]


async def test_expiry_and_privacy_filter_before_disclosure(managed, test_user):  # noqa: F811
    from datetime import datetime, timedelta, timezone

    from spectra_sherpa.app.models.data_egress import UserEgressDefaults
    from spectra_sherpa.app.models.inspection_grant import InspectionGrant

    nav, pair = managed
    a, b = [nav.projects[k].id for k in "AB"]
    async with nav.sessions.begin() as db:
        first = await grant_inspection_project(db, test_user, pair.pairing_id, a, project_summaries=True)
        await grant_inspection_project(db, test_user, pair.pairing_id, b, project_summaries=True)
        await db.execute(
            update(InspectionGrant)
            .where(InspectionGrant.id == first.client_id)
            .values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))
        )
    assert (await read(nav, pair, limit=1)) == {
        "schema_version": "sherpa-navigation/1",
        "items": [{"project_id": b, "name": "B"}],
        "next_offset": None,
    }
    with pytest.raises(InspectionAccessDenied):
        await read(nav, pair, "inspect_workflow", project_id=a, workflow_id=nav.sheets["ABaseline"].id)
    for arguments in ({"limit": 26}, {"offset": -1}, {"project_id": b}, {"limit": True}):
        with pytest.raises(InspectionRefused, match="invalid_arguments"):
            await read(nav, pair, **arguments)
    async with nav.sessions.begin() as db:
        await db.execute(
            update(UserEgressDefaults).where(UserEgressDefaults.user_id == test_user.id).values(allow_llm_context=False)
        )
    with pytest.raises(InspectionRefused, match="privacy_denied"):
        await read(nav, pair)


async def test_fixed_credentials_cannot_use_pairing_endpoint(managed):  # noqa: F811
    nav, _ = managed
    grant = nav.grants["ClaudeA"]
    for name, arguments in [("list_projects", {}), ("list_runs", {"project_id": grant.identity.project_id})]:
        with pytest.raises(InspectionAccessDenied):
            await projects.paired_call(
                InspectionBridge(timeout_seconds=30),
                nav.sessions,
                token=grant.token,
                client_id=grant.identity.client_id,
                operation=name,
                arguments=arguments,
            )


@pytest.mark.parametrize("operation", ["examine_dataset", "query_dataset"])
async def test_project_pair_routes_local_dataset_tools(operation):
    from unittest.mock import AsyncMock

    from spectra_sherpa.mcp.catalog import inspection_registry

    bridge = AsyncMock()
    args = dict(dataset_id=5, file_id=2)
    if operation == "query_dataset":
        args.update(question="summary", group_by="batch", column="protein")
    await projects.paired_call(
        bridge, None, token="test", client_id="local", operation=operation, arguments={"project_id": 3, **args}
    )
    forwarded = bridge.call.await_args.kwargs
    assert forwarded["routed"] and forwarded["project_id"] == 3
    assert forwarded["arguments"] == args
    assert inspection_registry().validate_arguments(operation, forwarded["arguments"]).dataset_id == 5


async def test_all_advertised_readers_cross_the_pair_boundary(managed, test_user):  # noqa: F811
    from unittest.mock import AsyncMock

    from spectra_sherpa.mcp.catalog import inspection_registry, paired_registry

    nav, pair = managed
    project = nav.projects["A"].id
    async with nav.sessions.begin() as db:
        await grant_inspection_project(
            db, test_user, pair.pairing_id, project, project_summaries=True, retained_results=True
        )
    args = dict(
        describe_node_type=dict(node_type="model.fitted_pls"),
        get_template=dict(slug="pls-regression"),
        validate_template_request=dict(slug="pls-regression", template_digest="a" * 64),
        describe_dataset=dict(dataset_id=1),
        get_portfolio=dict(portfolio_id=1),
        inspect_workflow=dict(workflow_id=1),
        get_run=dict(run_id=1),
        get_run_settings=dict(run_id=1),
        get_results=dict(run_id=1),
        get_diagnostics=dict(run_id=1, node_id="pls"),
        compare_runs=dict(run_ids=[1, 2]),
        examine_dataset=dict(dataset_id=1, file_id=2),
        query_dataset=dict(dataset_id=1, file_id=2, question="summary", group_by="batch", column="protein"),
    )
    for name in paired_registry().operation_names():
        if name == "list_projects":
            assert (await read(nav, pair))["items"]
            continue
        payload = args.get(name, {}).copy()
        if name not in projects.METHODS:
            payload["project_id"] = project
        paired_registry().validate_arguments(name, payload)
        bridge = AsyncMock()
        await projects.paired_call(
            bridge, nav.sessions, token=pair.token, client_id=pair.pairing_id, operation=name, arguments=payload
        )
        routed = bridge.call.await_args.kwargs
        assert routed["project_id"] == project and routed["operation"] == name
        inspection_registry().validate_arguments(name, routed["arguments"])


def test_ordered_transforms_across_split_do_not_include_target_branch():
    from spectra_sherpa.app.services.inspection_run_models import _preparation

    types = {"train": "data.train_test_split", "snv": "preprocess.normalize", "filter": "preprocess.smooth"}
    graph = {
        "edges": [
            dict(from_node_id=a, from_output=b, to_node_id=c, to_input=d)
            for a, b, c, d in [
                ("filter", "default", "pls", "default"),
                ("train", "X_train", "filter", "default"),
                ("snv", "default", "train", "X"),
                ("other", "default", "pls", "y"),
            ]
        ]
    }
    assert _preparation(graph, types, "pls") == [("snv", True), ("filter", False)]


def test_shared_scaling_follows_calibration_reference_only():
    from spectra_sherpa.app.services.inspection_run_models import _preparation

    types = {
        "split": "data.train_test_split",
        "train": "preprocess.normalize",
        "test": "preprocess.normalize",
        "smooth": "preprocess.smooth",
        "scale": "preprocess.shared_reference_scale",
    }
    graph = {
        "edges": [
            dict(from_node_id=a, from_output=b, to_node_id=c, to_input=d)
            for a, b, c, d in [
                ("scale", "reference_scaled", "pls", "default"),
                ("train", "default", "scale", "reference"),
                ("test", "default", "scale", "default"),
                ("split", "X_train", "train", "default"),
                ("split", "X_test", "test", "default"),
                ("smooth", "default", "split", "X"),
            ]
        ]
    }
    assert _preparation(graph, types, "pls") == [("smooth", True), ("train", False), ("scale", False)]


def test_preparation_follows_feature_input_across_sample_selection():
    from spectra_sherpa.app.services.inspection_run_models import _preparation

    types = {
        "snv": "preprocess.normalize",
        "filter": "data.filter_samples",
        "split": "data.train_test_split",
        "mask": "preprocess.smooth",
    }
    graph = {
        "edges": [
            dict(from_node_id=a, from_output=b, to_node_id=c, to_input=d)
            for a, b, c, d in [
                ("snv", "default", "filter", "X"),
                ("mask", "default", "filter", "mask"),
                ("filter", "default", "split", "X"),
                ("split", "X_train", "pls", "default"),
            ]
        ]
    }
    assert _preparation(graph, types, "pls") == [("snv", True), ("filter", True)]
