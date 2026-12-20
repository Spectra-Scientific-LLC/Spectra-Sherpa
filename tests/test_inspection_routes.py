"""HTTP admission and secret handling for the local inspection bridge."""

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from spectra_sherpa.app.api.v1.routes import inspection as routes
from spectra_sherpa.app.models.project import Project

CONTROL = {"X-Spectra-Workbench": "inspection", "Origin": "http://localhost:5173"}
CREATE = {"client_label": "External client", "confirm_external_provider": True}


@pytest.fixture
async def endpoint(test_session, test_engine, test_user, monkeypatch):
    app = FastAPI()
    app.include_router(routes.router)
    sessions = async_sessionmaker(test_engine, expire_on_commit=False)

    async def session():
        async with sessions() as value:
            yield value

    app.dependency_overrides[routes.get_session] = session
    app.dependency_overrides[routes.get_current_user] = lambda: test_user
    app.dependency_overrides[routes.inspection_sessions] = lambda: sessions
    monkeypatch.setattr(routes, "is_local", lambda: True)
    project = Project(name="HTTP inspection", user_id=test_user.id)
    test_session.add(project)
    await test_session.commit()
    async with AsyncClient(
        transport=ASGITransport(app=app, client=("127.0.0.1", 1234)), base_url="http://localhost"
    ) as client:
        yield client, project.id


async def test_issue_once_read_revoke_and_call_history(endpoint):
    client, project = endpoint
    path = f"/projects/{project}/inspection-clients"
    issued = await client.post(path, json=CREATE, headers=CONTROL)
    assert issued.status_code == 201, issued.text
    assert issued.headers["cache-control"] == "no-store"
    info = issued.json()
    assert info["project_summaries"] is False
    assert info["retained_results"] is False
    secret = info["credential"]
    listed = await client.get(path, headers={"X-Spectra-Workbench": "inspection"})
    assert listed.status_code == 200
    assert secret not in listed.text and "token_digest" not in listed.text
    call_path = f"/inspection/{project}/{info['client_id']}/call"
    headers = {"Authorization": f"Bearer {secret}"}
    body = {"operation": "list_node_types", "arguments": {"limit": 1}}
    read = await client.post(call_path, headers=headers, json=body)
    assert read.status_code == 200, read.text
    assert len(read.json()["items"]) == 1
    history = await client.get(f"/projects/{project}/inspection-calls", headers=CONTROL)
    assert history.status_code == 200 and history.json()[0]["outcome"] == "success"
    assert secret not in history.text and "items" not in history.text
    directory = (await client.get("/inspection-projects", headers=CONTROL)).json()
    grant = next(p for p in directory if p["id"] == project)["connections"][0]
    assert grant["last_success"] and grant["client_id"] == info["client_id"]
    log = await client.get("/inspection-log", params={"project_id": project, "outcome": "success"}, headers=CONTROL)
    assert log.status_code == 200 and log.json()[0]["operation"] == "list_node_types"
    assert secret not in log.text
    for filters in ({"operation": "missing"}, {"before": log.json()[0]["id"]}, {"since": "2099-01-01T00:00:00Z"}):
        assert (await client.get("/inspection-log", params=filters, headers=CONTROL)).json() == []
    from datetime import datetime, timedelta, timezone

    async with client._transport.app.dependency_overrides[routes.inspection_sessions]()() as db:
        grant = await db.get(routes.InspectionGrant, info["client_id"])
        grant.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        await db.commit()
    assert (await client.post(call_path, headers=headers, json=body)).status_code == 403
    renew = f"{path}/{info['client_id']}/renew"
    assert (await client.post(renew, headers=headers, json={"ttl_seconds": 3600})).status_code == 403
    renewed = await client.post(renew, headers=CONTROL, json={"ttl_seconds": 3600})
    assert renewed.status_code == 200 and renewed.json()["client_id"] == info["client_id"]
    assert "credential" not in renewed.json() and not renewed.json()["retained_results"]
    assert (await client.post(call_path, headers=headers, json=body)).status_code == 200
    revoked = await client.delete(f"{path}/{info['client_id']}", headers=CONTROL)
    assert revoked.status_code == 204
    assert (await client.post(renew, headers=CONTROL, json={"ttl_seconds": 3600})).status_code == 403
    assert (await client.post(call_path, headers=headers, json=body)).status_code == 403

    # The owner can see every refusal and its reason. The caller cannot.
    log = (await client.get("/inspection-log", params={"project_id": project}, headers=CONTROL)).json()
    assert [row["outcome"] for row in log] == ["revoked", "success", "expired", "success"]
    stranger = {"Authorization": "Bearer ssmcp_" + "x" * 43}
    assert (await client.post(call_path, headers=stranger, json=body)).status_code == 403
    assert len((await client.get("/inspection-log", headers=CONTROL)).json()) == 4


@pytest.mark.parametrize(
    "headers",
    [{}, {**CONTROL, "Origin": "https://evil.example"}, {**CONTROL, "Authorization": "Bearer ssmcp_untrusted"}],
)
async def test_connection_control_requires_workbench_request(endpoint, headers):
    client, project = endpoint
    assert (
        await client.post(f"/projects/{project}/inspection-clients", headers=headers, json=CREATE)
    ).status_code == 403


async def test_explicit_confirmation_body_bounds_and_no_implicit_bridge_identity(endpoint):
    client, project = endpoint
    path = f"/projects/{project}/inspection-clients"
    assert (await client.post(path, headers=CONTROL, json={"client_label": "No consent"})).status_code == 422
    assert (await client.post(path, headers=CONTROL, content=b"x" * 8193)).status_code == 413
    response = await client.post(f"/inspection/{project}/unknown/call", json={"operation": "list_node_types"})
    assert response.status_code == 401


async def test_hosted_mode_and_non_loopback_are_not_admitted(endpoint, monkeypatch):
    client, project = endpoint
    path = f"/projects/{project}/inspection-clients"
    monkeypatch.setattr(routes, "is_local", lambda: False)
    assert (await client.post(path, headers=CONTROL, json=CREATE)).status_code == 404
    monkeypatch.setattr(routes, "is_local", lambda: True)
    monkeypatch.setattr(routes, "get_client_host", lambda _: "192.0.2.1")
    assert (await client.post(path, headers=CONTROL, json=CREATE)).status_code == 404


async def test_custom_port_same_origin_control_and_rebinding_denial(endpoint):
    client, project = endpoint
    path = f"http://127.0.0.1:8001/projects/{project}/inspection-clients"
    headers = {"X-Spectra-Workbench": "inspection", "Origin": "http://127.0.0.1:8001"}
    issued = await client.post(path, headers=headers, json=CREATE)
    assert issued.status_code == 201
    assert (await client.delete(f"{path}/{issued.json()['client_id']}", headers=headers)).status_code == 204
    hostile = "http://rebound.example:8001"
    headers["Origin"] = hostile
    assert (
        await client.post(f"{hostile}/projects/{project}/inspection-clients", headers=headers, json=CREATE)
    ).status_code == 403


@pytest.mark.parametrize("field", ["project_summaries", "retained_results"])
async def test_project_summary_consent_is_explicit_and_retained(endpoint, field):
    client, project = endpoint
    path = f"/projects/{project}/inspection-clients"
    issued = await client.post(path, headers=CONTROL, json={**CREATE, field: True})
    assert issued.status_code == 201, issued.text
    assert issued.json()[field] is True
    listed = await client.get(path, headers=CONTROL)
    assert listed.json()[0][field] is True
    invalid = await client.post(path, headers=CONTROL, json={**CREATE, field: "true"})
    assert invalid.status_code == 422


async def test_retained_consent_issues_scientific_classes_without_upgrading_old_grants(endpoint, test_session):
    from spectra_sherpa.app.models.inspection_grant import InspectionGrant

    client, project = endpoint
    path = f"/projects/{project}/inspection-clients"
    old = (await client.post(path, json=CREATE, headers=CONTROL)).json()
    scientific = (await client.post(path, json={**CREATE, "retained_results": True}, headers=CONTROL)).json()
    old_grant = await test_session.get(InspectionGrant, old["client_id"], populate_existing=True)
    new_grant = await test_session.get(InspectionGrant, scientific["client_id"], populate_existing=True)
    assert old_grant.disclosures == ["metadata"]
    assert set(new_grant.disclosures) == {"metadata", "metrics", "statistics"}


async def test_setup_describes_this_installation_without_credentials(endpoint, monkeypatch):
    client, _project = endpoint
    assert (await client.get("/inspection-setup")).status_code == 403
    monkeypatch.setattr(routes.importlib.util, "find_spec", lambda name: None)
    response = await client.get("/inspection-setup", headers=CONTROL)
    assert response.status_code == 200, response.text
    setup = response.json()
    # "localhost" in the browser becomes the loopback IP the adapter requires.
    assert setup == {
        "workbench_url": "http://127.0.0.1:80",
        "command": routes.sys.executable,
        "args": ["-m", "spectra_sherpa", "mcp"],
        "credential_env": "SPECTRA_INSPECTION_CREDENTIAL",
        "adapter_installed": False,
        "previous_port": None,
        "started_at": None,
    }
    async with AsyncClient(
        transport=ASGITransport(app=client._transport.app, client=("127.0.0.1", 1234)),
        base_url="http://127.0.0.1:8791",
    ) as custom:
        same_origin = {"X-Spectra-Workbench": "inspection", "Origin": "http://127.0.0.1:8791"}
        assert (await custom.get("/inspection-setup", headers=same_origin)).json()["workbench_url"] == (
            "http://127.0.0.1:8791"
        )


async def test_setup_is_not_admitted_in_hosted_mode(endpoint, monkeypatch):
    client, _project = endpoint
    monkeypatch.setattr(routes, "is_local", lambda: False)
    assert (await client.get("/inspection-setup", headers=CONTROL)).status_code == 404


async def test_frozen_setup_uses_bundled_mcp_command(endpoint, monkeypatch):
    client, _ = endpoint
    monkeypatch.setattr(routes.sys, "frozen", True, raising=False)
    setup = (await client.get("/inspection-setup", headers=CONTROL)).json()
    assert setup["command"] == routes.sys.executable
    assert setup["args"] == ["mcp"]


async def test_desktop_inspection_validates_its_own_credential(endpoint):
    from spectra_sherpa.desktop_session import DesktopAccess

    client, project = endpoint
    issued = (await client.post(f"/projects/{project}/inspection-clients", json=CREATE, headers=CONTROL)).json()
    gateway = DesktopAccess(client._transport.app, "electron-private-token")
    async with AsyncClient(
        transport=ASGITransport(app=gateway, client=("127.0.0.1", 1234)), base_url="http://127.0.0.1:8791"
    ) as native:
        path = f"/inspection/{project}/{issued['client_id']}/call"

        # The production route is mounted under /api/v1; this fixture mounts
        # its router at root, so only the test adapter strips the mount prefix.
        async def mounted(scope, receive, send):
            scope = {**scope, "path": scope["path"].removeprefix("/api/v1")}
            await client._transport.app(scope, receive, send)

        gateway.app = mounted
        headers = {"Authorization": f"Bearer {issued['credential']}"}
        body = {"operation": "list_node_types", "arguments": {"limit": 1}}
        assert (await native.post("/api/v1" + path, headers=headers, json=body)).status_code == 200
        wrong = {"Authorization": "Bearer ssmcp_" + "x" * 43}
        assert (await native.post("/api/v1" + path, headers=wrong, json=body)).status_code == 403
        other = path.replace(f"/{project}/", f"/{project + 1}/")
        assert (await native.post("/api/v1" + other, headers=headers, json=body)).status_code == 403
        assert (await native.get("/api/v1/inspection-setup", headers=headers)).status_code == 403
        assert (await native.get("/api/v1" + path, headers=headers)).status_code == 403
        assert (
            await native.post("/api/v1" + path, headers={**headers, "Host": "attacker.example"}, json=body)
        ).status_code == 403
        assert (
            await native.post(
                "/api/v1" + path,
                headers=[("Authorization", headers["Authorization"]), ("Authorization", headers["Authorization"])],
                json=body,
            )
        ).status_code == 403
        gateway.active = False
        assert (await native.post("/api/v1" + path, headers=headers, json=body)).status_code == 403
        gateway.active = True
        assert (
            await native.post("/api/v1" + path, headers={**headers, "Origin": "http://127.0.0.1:8791"}, json=body)
        ).status_code == 403
        await client.delete(f"/projects/{project}/inspection-clients/{issued['client_id']}", headers=CONTROL)
        assert (await native.post("/api/v1" + path, headers=headers, json=body)).status_code == 403


async def test_fixed_adapter_version_only_changes_wire_response(endpoint, monkeypatch):
    from spectra_sherpa.app.services import inspection_bridge as bridge

    client, project = endpoint
    path = f"/projects/{project}/inspection-clients"
    info = (
        await client.post(path, json={**CREATE, "project_summaries": True, "retained_results": True}, headers=CONTROL)
    ).json()
    url = f"/inspection/{project}/{info['client_id']}/call"
    token = {"Authorization": f"Bearer {info['credential']}"}
    schema = "X-Sherpa-Inspection-Schema"
    result = {"run_id": 3, "variant_parent_run_id": 2}
    inspected = []

    async def read(*args):
        return result

    async def authorize(session, identity, operation, parsed, full):
        inspected.append(full["variant_parent_run_id"])

    monkeypatch.setattr(bridge, "read_inspection", read)
    monkeypatch.setattr(bridge, "authorize_inspection_result", authorize)
    body = {"operation": "get_run_settings", "arguments": {"run_id": 3}}
    assert (await client.post(url, headers=token, json=body)).json() == {"run_id": 3}
    assert (await client.post(url, headers={**token, schema: "2"}, json=body)).json() == result
    assert (await client.post(url, headers={**token, schema: "99"}, json=body)).status_code == 422
    assert inspected == [2, 2]
    await client.delete(f"{path}/{info['client_id']}", headers=CONTROL)
    assert (await client.post(url, headers=token, json=body)).status_code == 403


def test_legacy_results_preserve_supported_evidence_and_report_missing_metrics():
    from spectra_sherpa.mcp.response_contract import legacy_response

    result = {
        "availability": "available",
        "classification_results": [],
        "regression_results": [{"rmsep": 2, "prediction_rpd": 3}],
        "retained_context": {
            "study_binding": {},
            "source_populations": [{"count": 5, "source_digest": "abc", "provider_exclusions": []}],
        },
        "study_metrics": [{"value": 1}],
        "study_read_gaps": [{"node_id": "cv"}],
        "fruit_comparison": {},
        "reproduction": {"pca": {}, "limitations": ["held out"]},
    }
    assert legacy_response("get_results", result) == {
        "availability": "available",
        "classification_results": [],
        "regression_results": [{"rmsep": 2}],
        "retained_context": {"source_populations": [{"count": 5}]},
        "reproduction": {"limitations": ["held out"]},
    }
    assert result["regression_results"][0]["prediction_rpd"] == 3
    only = legacy_response("get_results", {**result, "regression_results": [], "reproduction": None})
    assert only["availability"] == "unavailable" and "adapter" in only["reason"]
