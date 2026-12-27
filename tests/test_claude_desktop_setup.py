"""G05 · One consent connects Claude Desktop. Failure or refusal leaves no access behind."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from spectra_sherpa.app.api.v1.routes import inspection as routes
from spectra_sherpa.app.models.inspection_grant import InspectionGrant, InspectionPairing
from spectra_sherpa.app.models.project import Project
from spectra_sherpa.mcp import claude_desktop as claude
from spectra_sherpa.mcp import managed_connection as vault
from tests.test_inspection_managed import protected  # noqa: F401
from tests.test_inspection_routes import CONTROL, endpoint  # noqa: F401

BODY = {"access": "results", "ttl_seconds": 3600, "confirm_external_provider": True}
USER = {"preferences": {"theme": "dark"}, "mcpServers": {"other": {"command": "npx", "env": {"KEY": "private"}}}}


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    path = tmp_path / "Claude" / claude.CONFIG_NAME
    path.parent.mkdir()
    path.write_text(json.dumps(USER), encoding="utf-8")
    monkeypatch.setattr(claude, "config_files", lambda: [path] if path.parent.is_dir() else [])
    return path


def _named(settings):
    return json.loads(settings.read_text(encoding="utf-8"))["mcpServers"][claude.SERVER_NAME]["args"][-1]


async def _active(session, model):
    return (
        await session.scalars(select(model).where(model.revoked_at.is_(None)).execution_options(populate_existing=True))
    ).all()


async def _read(client, pairing, project):
    connection = vault.load(pairing, project)
    return await client.post(
        f"/inspection/{project}/{pairing}/call",
        headers={"Authorization": f"Bearer {connection.credential}"},
        json={"operation": "list_runs", "arguments": {}},
    )


async def test_connect_switch_retry_and_disconnect(
    endpoint, protected, settings, test_session, test_user  # noqa: F811
):
    client, project = endpoint
    entries, _ = protected
    assert (await client.get("/claude-desktop", headers=CONTROL)).json()["state"] == "not_configured"
    made = await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)
    assert made.status_code == 201, made.text
    pairing = made.json()["pairing_id"]
    secret = vault.load(pairing, project).credential

    # One entry, no secret, and everything else unchanged.
    saved = json.loads(settings.read_text(encoding="utf-8"))
    added = saved["mcpServers"].pop(claude.SERVER_NAME)
    assert saved == USER
    assert added["args"][-2:] == ["--pairing-id", pairing] and set(added) == {"command", "args"}
    assert secret not in settings.read_text(encoding="utf-8") and secret not in made.text
    assert (await client.get("/claude-desktop", headers=CONTROL)).json() == made.json()
    assert (await _read(client, pairing, project)).status_code == 200

    # Project B stays closed until it is granted, then uses the same entry.
    other = Project(name="B", user_id=test_user.id)
    test_session.add(other)
    await test_session.commit()
    assert (await _read(client, pairing, other.id)).status_code in (401, 403)
    again = await client.post(f"/projects/{other.id}/claude-desktop", json=BODY, headers=CONTROL)
    assert again.json()["pairing_id"] == pairing and len(entries) == 1
    assert (await _read(client, pairing, other.id)).status_code == 200

    # Repeating setup replaces the access level instead of adding a connection.
    before = settings.read_bytes()
    less = await client.post(f"/projects/{project}/claude-desktop", json={**BODY, "access": "catalog"}, headers=CONTROL)
    assert less.status_code == 201 and settings.read_bytes() == before
    assert len(await _active(test_session, InspectionPairing)) == 1
    assert len(await _active(test_session, InspectionGrant)) == 2
    assert (await _read(client, pairing, project)).status_code == 422
    assert (await _read(client, pairing, other.id)).status_code == 200

    # Claude can drop the entry when it rewrites its settings. Setup puts it back.
    settings.write_text(json.dumps(USER), encoding="utf-8")
    assert (await client.get("/claude-desktop", headers=CONTROL)).json()["state"] == "not_configured"

    stale = vault.load(pairing, other.id)
    inventory = await client.get(f"/projects/{project}/inspection-attributes", headers=CONTROL)
    assert inventory.headers["x-spectra-grant"] != "none"
    repaired = await client.post(
        f"/projects/{project}/claude-desktop",
        json=BODY,
        headers={**CONTROL, "X-Spectra-Grant": inventory.headers["x-spectra-grant"]},
    )
    assert repaired.status_code == 201 and _named(settings) == repaired.json()["pairing_id"]
    refreshed = await client.get(f"/projects/{project}/inspection-attributes", headers=CONTROL)
    assert refreshed.headers["x-spectra-grant"] != inventory.headers["x-spectra-grant"]
    gone = await client.delete(f"/inspection-pairings/{pairing}", headers=CONTROL)
    assert gone.json() == {"credential_removed": True, "settings_removed": True}
    refused = await client.post(
        f"/inspection/{other.id}/{pairing}/call",
        headers={"Authorization": f"Bearer {stale.credential}"},
        json={"operation": "list_runs", "arguments": {}},
    )
    assert refused.status_code in (401, 403)


async def test_activity_keeps_refusals_and_deleted_projects(
    endpoint, protected, settings, test_session, test_user  # noqa: F811
):
    """Troubleshooting needs the requests that failed, also after a revoke or a deletion."""

    client, project = endpoint
    other = Project(name="Closed", user_id=test_user.id)
    test_session.add(other)
    await test_session.commit()
    pairing = (await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)).json()[
        "pairing_id"
    ]
    secret = vault.load(pairing, project).credential

    async def ask(operation, **arguments):
        return await client.post(
            f"/inspection/{pairing}/call",
            headers={"Authorization": f"Bearer {secret}"},
            json={"operation": operation, "arguments": arguments},
        )

    assert (await ask("list_projects")).status_code == 200
    assert (await ask("list_runs", project_id=project)).status_code == 200
    closed = await ask("list_runs", project_id=other.id)
    grant = (await _active(test_session, InspectionGrant))[0]
    await client.delete(f"/projects/{project}/inspection-clients/{grant.id}", headers=CONTROL)
    after = [await ask("list_projects"), await ask("list_runs", project_id=project)]
    await client.delete(f"/inspection-pairings/{pairing}", headers=CONTROL)
    after.append(await ask("list_projects"))
    # The answer is the same for every reason and names nothing.
    assert {(r.status_code, r.text) for r in (closed, *after)} == {(403, '{"detail":"Inspection access denied"}')}

    row = await test_session.get(Project, project)
    row.deleted_at = datetime.now(timezone.utc)
    await test_session.commit()
    log = (await client.get("/inspection-log", headers=CONTROL)).json()
    assert [(r["operation"], r["outcome"]) for r in reversed(log)] == [
        ("list_projects", "success"),
        ("list_runs", "success"),
        ("list_runs", "project_not_connected"),
        ("list_projects", "revoked"),
        ("list_runs", "revoked"),
        ("list_projects", "revoked"),
    ]
    assert all(r["project_name"].endswith("(deleted)") for r in log) and "Closed" not in json.dumps(log)


async def test_disconnect_removes_only_the_sherpa_entry(endpoint, protected, settings):  # noqa: F811
    client, project = endpoint
    made = await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)
    await client.delete(f"/inspection-pairings/{made.json()['pairing_id']}", headers=CONTROL)
    assert json.loads(settings.read_text(encoding="utf-8")) == USER


@pytest.mark.parametrize("problem", ["invalid", "not_installed", "unstable_location", "not_writable", "changed"])
async def test_blocked_setup_creates_no_access(
    endpoint, protected, settings, test_session, monkeypatch, problem  # noqa: F811
):
    client, project = endpoint
    entries, _ = protected
    if problem == "invalid":
        settings.write_text("{broken", encoding="utf-8")
    elif problem == "not_installed":
        settings.unlink(), settings.parent.rmdir()
    elif problem == "unstable_location":
        monkeypatch.setattr("sys.executable", "/Volumes/Sherpa/backend")
    else:

        def fail(*args):
            raise claude.ClaudeConfigError(problem)

        monkeypatch.setattr(claude, "_replace", fail)
    before = settings.read_bytes() if settings.exists() else None
    response = await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)
    assert (response.status_code, response.json()) == (409, {"detail": problem})
    assert not entries and not await _active(test_session, InspectionPairing)
    assert not await _active(test_session, InspectionGrant)
    assert (settings.read_bytes() if settings.exists() else None) == before


@pytest.mark.parametrize(
    "theirs", ["another program", "another profile", "another user", "edited by the user", "wrapped by the user"]
)
async def test_an_unfamiliar_entry_is_kept_and_reported(
    endpoint, protected, settings, test_session, theirs  # noqa: F811
):
    """Same name and a pairing argument are not proof. No access is created and nothing is replaced."""
    client, project = endpoint
    entries, _ = protected
    made = await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)
    pairing = made.json()["pairing_id"]
    ours = json.loads(settings.read_text(encoding="utf-8"))["mcpServers"][claude.SERVER_NAME]
    existing = {
        "another program": {"command": "lab-bridge", "args": ["--pairing-id", "lab-7"]},
        "another profile": {**ours, "args": [*ours["args"][:-1], "0a0a0a0a-0000-4000-8000-00000000000f"]},
        "another user": ours,
        "edited by the user": {**ours, "env": {"HTTPS_PROXY": "http://lab"}},
        "wrapped by the user": {**ours, "command": "/lab/python-sherpa-wrapper"},
    }[theirs]
    if theirs == "another user":
        pair = await test_session.get(InspectionPairing, pairing, populate_existing=True)
        pair.user_id = 999
        await test_session.commit()
    content = json.dumps({"mcpServers": {claude.SERVER_NAME: existing}}).encode()
    settings.write_bytes(content)
    secrets = dict(entries)
    grants = {row.id for row in await _active(test_session, InspectionGrant)}

    status = (await client.get("/claude-desktop", headers=CONTROL)).json()
    assert (status["state"], status["problem"]) == ("blocked", "conflict")
    refused = await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)
    assert (refused.status_code, refused.json()) == (409, {"detail": "conflict"})
    assert "lab" not in refused.text
    assert settings.read_bytes() == content and entries == secrets
    assert {row.id for row in await _active(test_session, InspectionGrant)} == grants

    if theirs != "another user":
        # Disconnecting ends access at once and leaves the unfamiliar entry to its owner.
        gone = (await client.delete(f"/inspection-pairings/{pairing}", headers=CONTROL)).json()
        assert gone["settings_removed"] is (not theirs.endswith("by the user"))
        assert settings.read_bytes() == content and not await _active(test_session, InspectionPairing)


async def test_setup_repairs_its_own_entry_after_the_application_moves(
    endpoint, protected, settings, monkeypatch  # noqa: F811
):
    client, project = endpoint
    first = (await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)).json()["pairing_id"]
    monkeypatch.setattr("sys.executable", "/moved/bin/python")
    again = await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)
    assert again.status_code == 201 and again.json()["pairing_id"] == first
    entry = json.loads(settings.read_text(encoding="utf-8"))["mcpServers"][claude.SERVER_NAME]
    assert entry["command"] == "/moved/bin/python"


async def test_an_entry_left_by_an_earlier_disconnect_is_still_ours(
    endpoint, protected, settings, test_session, monkeypatch  # noqa: F811
):
    client, project = endpoint
    first = (await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)).json()["pairing_id"]
    with monkeypatch.context() as locked:
        locked.setattr(claude, "remove", lambda *_: False)
        await client.delete(f"/inspection-pairings/{first}", headers=CONTROL)
    assert _named(settings) == first
    second = await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)
    assert second.status_code == 201 and _named(settings) == second.json()["pairing_id"] != first


async def test_locked_storage_leaves_settings_alone(endpoint, protected, settings, test_session):  # noqa: F811
    client, project = endpoint
    entries, backend = protected

    def locked(*args):
        raise RuntimeError("private failure")

    backend.set_password = locked
    before = settings.read_bytes()
    response = await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)
    assert response.status_code == 503 and "private" not in response.text
    assert settings.read_bytes() == before and not entries
    assert not await _active(test_session, InspectionPairing)


async def test_lost_secret_is_replaced_and_the_old_identity_retired(
    endpoint, protected, settings, test_session  # noqa: F811
):
    client, project = endpoint
    entries, _ = protected
    first = (await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)).json()["pairing_id"]
    entries.clear()
    second = (await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)).json()["pairing_id"]
    assert second != first and _named(settings) == second
    assert [row.id for row in await _active(test_session, InspectionPairing)] == [second]
    assert len(await _active(test_session, InspectionGrant)) == 1


async def test_only_the_workbench_can_start_setup_and_consent_is_required(endpoint, protected, settings):  # noqa: F811
    client, project = endpoint
    path = f"/projects/{project}/claude-desktop"
    before = settings.read_bytes()
    for headers in ({}, {**CONTROL, "Origin": "https://example.com"}, {**CONTROL, "Authorization": "Bearer ssmcp_x"}):
        assert (await client.post(path, json=BODY, headers=headers)).status_code == 403
        assert (await client.get("/claude-desktop", headers=headers)).status_code == 403
    for body in ({**BODY, "confirm_external_provider": False}, {"access": "results", "ttl_seconds": 60}):
        assert (await client.post(path, json=body, headers=CONTROL)).status_code == 422
    assert settings.read_bytes() == before


def test_linux_uses_the_appimage_file_and_not_its_mounted_copy(tmp_path, monkeypatch):
    from spectra_sherpa.app.api.v1.routes import inspection

    mounted = tmp_path / ".mount_SherpaXy"
    backend = mounted / "resources/backend/SpectraSherpa"
    backend.parent.mkdir(parents=True)
    backend.write_text("")
    image = tmp_path / "Applications/SpectraSherpa.AppImage"
    image.parent.mkdir()
    image.write_text("")
    monkeypatch.setattr(inspection.sys, "platform", "linux")
    monkeypatch.setattr(inspection.sys, "frozen", True, raising=False)
    monkeypatch.setattr(inspection.sys, "executable", str(backend))
    monkeypatch.setenv("APPIMAGE", str(image))
    monkeypatch.setenv("APPDIR", str(mounted))
    assert inspection._adapter_command() == (str(image), ["mcp"])
    claude.require_stable(inspection._adapter_command()[0])

    # A moved image, or variables left by a different AppImage, give no stable path.
    monkeypatch.setenv("APPDIR", str(tmp_path / "other"))
    assert inspection._adapter_command() == (str(backend), ["mcp"])
    monkeypatch.setenv("APPDIR", str(mounted))
    image.unlink()
    with pytest.raises(claude.ClaudeConfigError, match="unstable_location"):
        claude.require_stable(inspection._adapter_command()[0])


async def test_attribute_choices_are_stored_and_codes_match_what_claude_sees(
    endpoint, protected, settings, test_session  # noqa: F811
):
    from spectra_sherpa.app.services.inspection_disclosure import AttributePolicy

    client, project = endpoint
    body = {**BODY, "attributes": {"wafer_id": "open", "chamber_name": "coded"}}
    made = await client.post(f"/projects/{project}/claude-desktop", json=body, headers=CONTROL)
    assert made.status_code == 201, made.text
    (grant,) = await _active(test_session, InspectionGrant)
    policy = AttributePolicy.from_stored(grant.attribute_policy)
    assert policy.overrides == {"chamber_name": "coded", "wafer_id": "open"} and not policy.legacy
    attributes = await client.get(f"/projects/{project}/inspection-attributes", headers=CONTROL)
    assert attributes.status_code == 200 and attributes.json() == {"attributes": [], "truncated": False}
    for attribute, kind in (("sample_id", "coded"), ("wafer_id", "open"), ("chamber_name", "coded")):
        answer = await client.post(
            f"/projects/{project}/inspection-codes",
            json={"attribute": attribute, "values": ["S-1", "S-2"]},
            headers=CONTROL,
        )
        assert answer.status_code == 200, answer.text
        expected = {v: v if kind == "open" else policy.code(attribute, v) for v in ("S-1", "S-2")}
        assert answer.json() == {"kind": kind, "codes": expected}
    refused = await client.post(
        f"/projects/{project}/claude-desktop", json={**BODY, "attributes": {"wafer_id": "public"}}, headers=CONTROL
    )
    assert refused.status_code == 422
    assert (
        await client.post(f"/projects/{project}/inspection-codes", json={"attribute": "x", "values": ["a"]})
    ).status_code == 403


async def test_scope_changes_preserve_coding_even_if_attribute_inventory_is_partial(
    endpoint, protected, settings, test_session  # noqa: F811
):
    from spectra_sherpa.app.services.inspection_disclosure import AttributePolicy, Disclosure

    client, project = endpoint
    url = f"/projects/{project}/claude-desktop"
    for change in ({"attributes": {"supplier": "coded"}}, {"access": "catalog"}, {"attributes": {"wafer_id": "open"}}):
        response = await client.post(url, json={**BODY, **change}, headers=CONTROL)
        assert response.status_code == 201, response.text
        (grant,) = await _active(test_session, InspectionGrant)
        policy = AttributePolicy.from_stored(grant.attribute_policy)
        assert Disclosure(policy).value("supplier", "ExampleCorp") != "ExampleCorp"
    assert policy.kind("wafer_id") == "open"


async def test_catalog_and_missing_inventory_cannot_extend_open_exceptions(
    endpoint, protected, settings, test_session  # noqa: F811
):
    from spectra_sherpa.app.services.inspection_disclosure import AttributePolicy

    client, project = endpoint
    url = f"/projects/{project}/claude-desktop"
    first = {"attributes": {"wafer_id": "open", "supplier": "coded"}}
    for change in (first, {"access": "catalog", "ttl_seconds": 604800}, {}):
        response = await client.post(url, json={**BODY, **change}, headers=CONTROL)
        assert response.status_code == 201, response.text
        (grant,) = await _active(test_session, InspectionGrant)
        policy = AttributePolicy.from_stored(grant.attribute_policy)
        assert policy.kind("supplier") == "coded"
        assert policy.kind("wafer_id") == ("open" if change == first else "coded")


async def test_stale_attribute_review_cannot_replace_newer_grant(
    endpoint, protected, settings, test_session  # noqa: F811
):
    client, project = endpoint
    url = f"/projects/{project}/claude-desktop"
    assert (await client.post(url, json=BODY, headers=CONTROL)).status_code == 201
    inventory = await client.get(f"/projects/{project}/inspection-attributes", headers=CONTROL)
    assert "x-spectra-grant" in inventory.headers["access-control-expose-headers"].lower()
    reviewed = {**CONTROL, "X-Spectra-Grant": inventory.headers["x-spectra-grant"]}
    assert (await client.post(url, json=BODY, headers=reviewed)).status_code == 201
    (before,) = await _active(test_session, InspectionGrant)
    stale = await client.post(url, json=BODY, headers=reviewed)
    assert stale.status_code == 409
    (after,) = await _active(test_session, InspectionGrant)
    assert before.id == after.id


async def test_desktop_updates_do_not_read_or_revoke_a_separate_claude_pairing(
    endpoint, protected, settings, test_session  # noqa: F811
):
    client, project = endpoint
    url = f"/projects/{project}"
    desktop = await client.post(f"{url}/claude-desktop", json=BODY, headers=CONTROL)
    assert desktop.status_code == 201
    (original,) = await _active(test_session, InspectionGrant)
    other = await client.post(
        f"{url}/inspection-pairings",
        json={**BODY, "assistant": "Claude", "attributes": {"wafer_id": "open"}},
        headers=CONTROL,
    )
    assert other.status_code == 201
    pairing = other.json()["pairing_id"]
    for repair in (False, True):
        if repair:
            settings.write_text(json.dumps(USER), encoding="utf-8")
        inventory = await client.get(f"{url}/inspection-attributes", headers=CONTROL)
        assert inventory.headers["x-spectra-grant"] == original.id
        updated = await client.post(
            f"{url}/claude-desktop",
            json={**BODY, "access": "catalog"},
            headers={**CONTROL, "X-Spectra-Grant": original.id},
        )
        assert updated.status_code == 201
        assert (await _read(client, pairing, project)).status_code == 200
        active = await _active(test_session, InspectionGrant)
        assert len(active) == 2
        (original,) = [grant for grant in active if not grant.retained_results]


@pytest.mark.parametrize("lost_secret", [False, True])
@pytest.mark.parametrize("expired", [False, True])
async def test_repair_keeps_sibling_coding_until_its_own_reconnect(
    lost_secret, expired, endpoint, protected, settings, test_session, test_user  # noqa: F811
):
    client, project = endpoint
    sibling = Project(name="Sibling", user_id=test_user.id)
    test_session.add(sibling)
    await test_session.commit()
    url = f"/projects/{project}/claude-desktop"
    other = f"/projects/{sibling.id}"
    first = await client.post(url, json=BODY, headers=CONTROL)
    old_pair = first.json()["pairing_id"]
    granted = await client.post(
        f"{other}/claude-desktop", json={**BODY, "attributes": {"supplier": "coded"}}, headers=CONTROL
    )
    assert granted.json()["pairing_id"] == old_pair
    if expired:
        from datetime import datetime, timedelta, timezone

        grant = await test_session.scalar(select(InspectionGrant).where(InspectionGrant.project_id == sibling.id))
        grant.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        await test_session.commit()
    inventory = await client.get(f"{other}/inspection-attributes", headers=CONTROL)
    reviewed = inventory.headers["x-spectra-grant"]
    assert (reviewed == "none") == expired
    if lost_secret:
        protected[0].clear()
        reviewed = "none"
    else:
        settings.write_text(json.dumps(USER), encoding="utf-8")
    repaired = await client.post(url, json=BODY, headers=CONTROL)
    new_pair = repaired.json()["pairing_id"]
    assert new_pair != old_pair
    assert (await _read(client, new_pair, sibling.id)).status_code in (401, 403)
    inventory = await client.get(f"{other}/inspection-attributes", headers=CONTROL)
    assert inventory.headers["x-spectra-grant"] == reviewed
    renewed = await client.post(f"{other}/claude-desktop", json=BODY, headers={**CONTROL, "X-Spectra-Grant": reviewed})
    assert renewed.json()["pairing_id"] == new_pair
    if not lost_secret:
        assert (await _read(client, old_pair, sibling.id)).status_code in (401, 403)
    assert (await _read(client, new_pair, sibling.id)).status_code == 200
    codes = await client.post(
        f"{other}/inspection-codes", json={"attribute": "supplier", "values": ["X"]}, headers=CONTROL
    )
    assert codes.json()["kind"] == "coded"


@pytest.mark.parametrize("action", ["revoke", "replace"])
async def test_grant_change_during_vault_read_wins(
    endpoint, protected, settings, test_session, monkeypatch, action  # noqa: F811
):
    import asyncio

    client, project = endpoint
    url = f"/projects/{project}/claude-desktop"
    assert (await client.post(url, json=BODY, headers=CONTROL)).status_code == 201
    (original,) = await _active(test_session, InspectionGrant)
    reviewed = {**CONTROL, "X-Spectra-Grant": original.id}
    to_thread = asyncio.to_thread
    changed = False

    async def interleave(function, *args, **kwargs):
        nonlocal changed
        result = await to_thread(function, *args, **kwargs)
        if not changed and function is vault.load:
            changed = True
            if action == "revoke":
                response = await client.delete(f"/projects/{project}/inspection-clients/{original.id}", headers=CONTROL)
                assert response.is_success
            else:
                response = await client.post(url, json={**BODY, "access": "catalog"}, headers=reviewed)
                assert response.status_code == 201
        return result

    monkeypatch.setattr(asyncio, "to_thread", interleave)
    stale = await client.post(url, json=BODY, headers=reviewed)
    assert changed and stale.status_code == 409
    remaining = await _active(test_session, InspectionGrant)
    assert [grant.retained_results for grant in remaining] == ([] if action == "revoke" else [False])


@pytest.mark.parametrize("lost_entry", [False, True])
@pytest.mark.parametrize("reopen", [False, True])
async def test_expired_grant_previews_only_carried_restrictions(
    endpoint, protected, settings, test_session, test_user, monkeypatch, reopen, lost_entry  # noqa: F811
):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from spectra_sherpa.app.models.experiment import Experiment
    from spectra_sherpa.app.models.experiment_file import ExperimentFile
    from spectra_sherpa.app.services.inspection_disclosure import AttributePolicy

    client, project = endpoint
    url = f"/projects/{project}"
    body = {**BODY, "attributes": {"supplier": "coded", "wafer_id": "open"}}
    assert (await client.post(f"{url}/claude-desktop", json=body, headers=CONTROL)).status_code == 201
    (previous,) = await _active(test_session, InspectionGrant)
    if lost_entry:
        settings.write_text(json.dumps(USER), encoding="utf-8")
    previous.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    experiment = Experiment(user_id=test_user.id, project_id=project, name="Materials", metadata_path="test")
    experiment.files = [ExperimentFile(file_path="sample.csv", stage="raw")]
    test_session.add(experiment)
    await test_session.commit()
    axis = SimpleNamespace(sample_table={"supplier": ["x"], "wafer_id": ["y"]})
    monkeypatch.setattr(
        "spectra_sherpa.app.services.model_application.load_project_dataset",
        AsyncMock(return_value=SimpleNamespace(dataset=SimpleNamespace(sample_axis=axis))),
    )
    inventory = await client.get(f"{url}/inspection-attributes", headers=CONTROL)
    assert inventory.headers["x-spectra-grant"] == "none"
    assert inventory.json()["attributes"] == [
        {"name": "supplier", "default": "open", "current": "coded"},
        {"name": "wafer_id", "default": "coded", "current": None},
    ]
    codes = await client.post(
        f"{url}/inspection-codes", json={"attribute": "supplier", "values": ["x"]}, headers=CONTROL
    )
    assert codes.status_code == 404
    renewed = await client.post(
        f"{url}/claude-desktop",
        json={**BODY, "attributes": {"supplier": "open"} if reopen else {}},
        headers={**CONTROL, "X-Spectra-Grant": "none"},
    )
    assert renewed.status_code == 201
    (grant,) = await _active(test_session, InspectionGrant)
    policy = AttributePolicy.from_stored(grant.attribute_policy)
    assert policy.kind("supplier") == ("open" if reopen else "coded")
    assert policy.kind("wafer_id") == "coded"


@pytest.mark.parametrize("explicit_open", [False, True])
async def test_group_default_survives_selection_change(
    endpoint, protected, settings, test_session, test_user, monkeypatch, explicit_open  # noqa: F811
):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from spectra_sherpa.app.models.experiment import Experiment
    from spectra_sherpa.app.models.experiment_file import ExperimentFile

    client, project = endpoint
    url = f"/projects/{project}"
    experiment = Experiment(user_id=test_user.id, project_id=project, name="Materials", metadata_path="test")
    experiment.files = [ExperimentFile(file_path="sample.csv", stage="raw")]
    axis = SimpleNamespace(sample_table={"supplier": ["x"]})
    monkeypatch.setattr(
        "spectra_sherpa.app.services.model_application.load_project_dataset",
        AsyncMock(return_value=SimpleNamespace(dataset=SimpleNamespace(sample_axis=axis))),
    )
    test_session.add(experiment)
    await test_session.commit()
    selection = {"selected_target": "yield", "group_column": "supplier"}
    monkeypatch.setattr("spectra_sherpa.app.services.inspection_sources._selection", lambda _: selection)
    inventory = await client.get(f"{url}/inspection-attributes", headers=CONTROL)
    assert inventory.json()["attributes"][0]["grouped"] is True
    body = {**BODY, "attributes": {"supplier": "open"} if explicit_open else {}}
    assert (await client.post(f"{url}/claude-desktop", json=body, headers=CONTROL)).status_code == 201
    for grouped in (True, False):
        if not grouped:
            selection.pop("group_column")
        codes = await client.post(
            f"{url}/inspection-codes", json={"attribute": "supplier", "values": ["X"]}, headers=CONTROL
        )
        assert codes.json()["kind"] == ("open" if explicit_open else "coded")


@pytest.mark.parametrize("local", [True, False])
async def test_conflict_reset_is_explicit_scoped_and_never_grants_access(
    endpoint, protected, settings, test_session, local  # noqa: F811
):
    client, project = endpoint
    entries, _ = protected
    made = await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)
    pairing = made.json()["pairing_id"]
    saved = json.loads(settings.read_bytes())
    entry = saved["mcpServers"][claude.SERVER_NAME]
    entry["env"] = {"CUSTOM": "secret-value"}
    if not local:
        entry["args"][-1] = "different-profile"
    before = json.dumps(saved).encode()
    settings.write_bytes(before)
    review = await client.get("/claude-desktop", headers=CONTROL)
    assert "secret-value" not in review.text and "different-profile" not in review.text
    assert review.json()["reset_revokes_access"] is local
    url = "/claude-desktop/reset"
    body = {"revision": review.json()["reset_revision"]}
    assert (await client.post(url, json=body)).status_code == 403
    assert (await client.post(url, json={}, headers=CONTROL)).status_code == 422
    assert settings.read_bytes() == before
    entry["env"]["CUSTOM"] = "changed"
    updated = json.dumps(saved).encode()
    settings.write_bytes(updated)
    assert (await client.post(url, json=body, headers=CONTROL)).status_code == 409
    assert settings.read_bytes() == updated
    assert await _active(test_session, InspectionGrant)
    body["revision"] = (await client.get("/claude-desktop", headers=CONTROL)).json()["reset_revision"]
    saved["preferences"]["theme"] = "light"
    settings.write_bytes(json.dumps(saved).encode())
    response = await client.post(url, json=body, headers=CONTROL)
    assert response.status_code == 200
    assert json.loads(settings.read_bytes()) == {**USER, "preferences": {"theme": "light"}}
    assert bool(entries) is not local
    assert bool(await _active(test_session, InspectionGrant)) is not local
    assert bool(await _active(test_session, InspectionPairing)) is not local
    assert (await client.get("/claude-desktop", headers=CONTROL)).json()["state"] == "not_configured"
    assert (await client.post(url, json=body, headers=CONTROL)).status_code == 409
    again = await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)
    assert again.status_code == 201 and again.json()["pairing_id"] != pairing
    assert (await client.post(url, json=body, headers=CONTROL)).status_code == 409
    assert _named(settings) == again.json()["pairing_id"]


@pytest.mark.parametrize("failure", ["write", "commit"])
async def test_failed_reset_preserves_settings_and_access(
    endpoint, protected, settings, monkeypatch, test_session, failure  # noqa: F811
):
    client, project = endpoint
    made = await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)
    pairing = made.json()["pairing_id"]
    saved = json.loads(settings.read_bytes())
    saved["mcpServers"][claude.SERVER_NAME]["env"] = {"A": "1"}
    before = json.dumps(saved).encode()
    settings.write_bytes(before)
    revision = (await client.get("/claude-desktop", headers=CONTROL)).json()["reset_revision"]
    with monkeypatch.context() as patch:
        if failure == "write":

            def fail_write(*args):
                raise claude.ClaudeConfigError("not_writable")

            patch.setattr(claude, "_replace", fail_write)
            result = await client.post("/claude-desktop/reset", json={"revision": revision}, headers=CONTROL)
            assert result.status_code == 409 and result.json()["detail"] == "not_writable"
        else:

            async def fail_commit(self):
                raise RuntimeError("commit failed")

            patch.setattr("sqlalchemy.ext.asyncio.AsyncSession.commit", fail_commit)
            with pytest.raises(RuntimeError, match="commit failed"):
                await client.post("/claude-desktop/reset", json={"revision": revision}, headers=CONTROL)
    assert settings.read_bytes() == before
    assert (await _read(client, pairing, project)).status_code == 200


async def test_reset_ends_access_behind_a_wrapped_launcher(endpoint, protected, settings, test_session):  # noqa: F811
    client, project = endpoint
    entries, _ = protected
    pairing = (await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)).json()[
        "pairing_id"
    ]
    connection = vault.load(pairing, project)
    saved = json.loads(settings.read_bytes())
    saved["mcpServers"][claude.SERVER_NAME]["command"] = "/lab/python-sherpa-wrapper"
    settings.write_text(json.dumps(saved), encoding="utf-8")
    review = (await client.get("/claude-desktop", headers=CONTROL)).json()
    assert review["problem"] == "conflict" and review["reset_revokes_access"] is True
    done = await client.post("/claude-desktop/reset", json={"revision": review["reset_revision"]}, headers=CONTROL)
    assert done.json() == {"credential_removed": True, "settings_removed": True}
    assert json.loads(settings.read_bytes()) == USER and not entries
    assert not await _active(test_session, InspectionPairing) and not await _active(test_session, InspectionGrant)
    refused = await client.post(
        f"/inspection/{project}/{pairing}/call",
        headers={"Authorization": f"Bearer {connection.credential}"},
        json={"operation": "list_runs", "arguments": {}},
    )
    assert refused.status_code in (401, 403)


async def test_reset_keeps_other_access_when_script_is_ambiguous(endpoint, protected, settings):  # noqa: F811
    client, project = endpoint
    url = f"/projects/{project}"
    first = await client.post(f"{url}/claude-desktop", json=BODY, headers=CONTROL)
    second = await client.post(f"{url}/inspection-pairings", json={**BODY, "assistant": "Claude"}, headers=CONTROL)
    a, b = first.json()["pairing_id"], second.json()["pairing_id"]
    saved = json.loads(settings.read_bytes())
    saved["mcpServers"][claude.SERVER_NAME] = {
        "command": "sh",
        "args": ["-c", f'echo --pairing-id {b} >&2; exec sherpa mcp "$@"', "sh", "--pairing-id", a],
    }
    settings.write_text(json.dumps(saved), encoding="utf-8")
    status = (await client.get("/claude-desktop", headers=CONTROL)).json()
    assert status["reset_revokes_access"] is False
    done = await client.post("/claude-desktop/reset", json={"revision": status["reset_revision"]}, headers=CONTROL)
    assert done.status_code == 200 and json.loads(settings.read_bytes()) == USER
    for pairing in (a, b):
        assert (await _read(client, pairing, project)).status_code == 200


async def test_reset_clears_orphaned_legacy_launcher_with_conflicting_local_pairing(
    endpoint, protected, settings, monkeypatch  # noqa: F811
):
    client, project = endpoint
    app = "/Applications/SpectraSherpa.app/Contents/Resources/backend/SpectraSherpa"
    monkeypatch.setattr(routes, "_adapter_command", lambda: (app, ["mcp"]))
    saved = json.loads(settings.read_bytes())
    legacy = f"spectra-sherpa-project-{project}"
    saved["mcpServers"][legacy] = {
        "command": app,
        "args": [
            "mcp",
            "--workbench-url",
            "http://127.0.0.1:49291",
            "--project-id",
            str(project),
            "--client-id",
            "00000000-0000-4000-8000-000000000002",
        ],
        "env": {"SPECTRA_INSPECTION_CREDENTIAL": "fixture-only"},
    }
    settings.write_text(json.dumps(saved), encoding="utf-8")
    assert (await client.get("/claude-desktop", headers=CONTROL)).json()["state"] == "not_configured"
    assert not any(row["connections"] for row in (await client.get("/inspection-projects", headers=CONTROL)).json())
    saved["mcpServers"][claude.SERVER_NAME] = {
        "command": saved["mcpServers"][legacy]["command"],
        "args": ["mcp", "--pairing-id", "00000000-0000-4000-8000-000000000001"],
    }
    settings.write_text(json.dumps(saved), encoding="utf-8")
    response = await client.get("/claude-desktop", headers=CONTROL)
    assert response.json()["problem"] == "conflict" and "fixture-only" not in response.text
    done = await client.post(
        "/claude-desktop/reset", json={"revision": response.json()["reset_revision"]}, headers=CONTROL
    )
    assert done.status_code == 200
    assert json.loads(settings.read_bytes()) == USER
    assert (await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)).status_code == 201
    assert (await client.get("/claude-desktop", headers=CONTROL)).json()["state"] == "configured"
    assert (await _read(client, _named(settings), project)).status_code == 200
    assert legacy not in json.loads(settings.read_bytes())["mcpServers"]


@pytest.mark.parametrize("managed", [True, False])
async def test_clean_old_entries_keeps_live_access_and_rechecks_revision(
    endpoint, protected, settings, managed  # noqa: F811
):
    client, project = endpoint
    if managed:
        made = await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)
        pairing = made.json()["pairing_id"]
    url = f"/projects/{project}/inspection-clients"
    issued = (
        await client.post(url, json={"client_label": "Claude", "confirm_external_provider": True}, headers=CONTROL)
    ).json()
    saved = json.loads(settings.read_bytes())
    name = f"spectra-sherpa-project-{project}"
    saved["mcpServers"][name] = {
        "command": "/env/bin/python",
        "args": [
            "-m",
            "spectra_sherpa",
            "mcp",
            "--workbench-url",
            "http://[::1]:8000",
            "--project-id",
            str(project),
            "--client-id",
            issued["client_id"],
        ],
        "env": {"SPECTRA_INSPECTION_CREDENTIAL": issued["credential"]},
    }
    settings.write_text(json.dumps(saved))
    assert (await client.get("/claude-desktop", headers=CONTROL)).json()["reset_revision"] is None
    old = project + 1
    other = f"spectra-sherpa-project-{old}"
    saved["mcpServers"][other] = {
        **saved["mcpServers"][name],
        "command": sys.executable,
        "args": [*saved["mcpServers"][name]["args"][:-3], str(old), "--client-id", "missing"],
    }
    settings.write_text(json.dumps(saved))
    review = await client.get("/claude-desktop", headers=CONTROL)
    assert issued["credential"] not in review.text
    assert review.json()["state"] == ("configured" if managed else "not_configured")
    body = {"revision": review.json()["reset_revision"]}
    assert body["revision"]
    saved["mcpServers"][other]["args"][-1] = "different"
    settings.write_text(json.dumps(saved))
    assert (await client.post("/claude-desktop/reset", json=body, headers=CONTROL)).status_code == 409
    assert json.loads(settings.read_bytes()) == saved

    async def cleanup():
        revision = (await client.get("/claude-desktop", headers=CONTROL)).json()["reset_revision"]
        assert (
            await client.post("/claude-desktop/reset", json={"revision": revision}, headers=CONTROL)
        ).status_code == 200

    await cleanup()
    del saved["mcpServers"][other]
    assert json.loads(settings.read_bytes()) == saved
    assert (await client.delete(url + "/" + issued["client_id"], headers=CONTROL)).status_code == 204
    await cleanup()
    del saved["mcpServers"][name]
    assert json.loads(settings.read_bytes()) == saved
    if managed:
        assert (await _read(client, pairing, project)).status_code == 200


def _project_entry(command, args, project, client_id, credential):
    return {
        "command": command,
        "args": [
            *args,
            "--workbench-url",
            "http://127.0.0.1:49291",
            "--project-id",
            str(project),
            "--client-id",
            client_id,
        ],
        "env": {"SPECTRA_INSPECTION_CREDENTIAL": credential},
    }


async def test_appimage_cleanup_skips_other_installations(endpoint, settings, monkeypatch):  # noqa: F811
    client, _ = endpoint
    app = "/opt/SpectraSherpa-0.7.9.AppImage"
    monkeypatch.setattr(routes, "_adapter_command", lambda: (app, ["mcp"]))
    saved = json.loads(settings.read_bytes())
    servers = saved["mcpServers"]
    servers["spectra-sherpa-project-1"] = _project_entry(
        "/dev/venv/bin/python", ["-m", "spectra_sherpa", "mcp"], 1, "foreign", "other"
    )
    servers["spectra-sherpa-project-2"] = _project_entry("/other/SpectraSherpa", ["mcp"], 2, "unknown", "other")
    settings.write_text(json.dumps(saved))
    assert (await client.get("/claude-desktop", headers=CONTROL)).json()["reset_revision"] is None
    servers["spectra-sherpa-project-3"] = _project_entry(app, ["mcp"], 3, "missing", "old")
    settings.write_text(json.dumps(saved))
    revision = (await client.get("/claude-desktop", headers=CONTROL)).json()["reset_revision"]
    assert (await client.post("/claude-desktop/reset", json={"revision": revision}, headers=CONTROL)).status_code == 200
    del servers["spectra-sherpa-project-3"]
    assert json.loads(settings.read_bytes()) == saved


@pytest.mark.parametrize("case", ["paired", "wrong_project", "wrong_credential", "renewed", "expired", "deleted"])
async def test_cleanup_checks_identity_and_concurrent_renewal(
    endpoint, protected, settings, monkeypatch, test_session, case  # noqa: F811
):
    client, project = endpoint
    url = f"/projects/{project}/inspection-clients"
    if case == "paired":
        result = await client.post(f"/projects/{project}/claude-desktop", json=BODY, headers=CONTROL)
        identity = result.json()["pairing_id"]
        token = vault.load(identity, project).credential
    else:
        issue = await client.post(
            url, json={"client_label": "Claude", "confirm_external_provider": True}, headers=CONTROL
        )
        identity, token = issue.json()["client_id"], issue.json()["credential"]
    if case in ("expired", "renewed"):
        grant = await test_session.get(InspectionGrant, identity)
        grant.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        await test_session.commit()
    if case == "deleted":
        item = await test_session.get(Project, project)
        item.deleted_at = datetime.now(timezone.utc)
        await test_session.commit()
    target = project + 1 if case == "wrong_project" else project
    credential = "stale" if case == "wrong_credential" else token
    saved = json.loads(settings.read_bytes())
    saved["mcpServers"][f"spectra-sherpa-project-{target}"] = _project_entry(
        *routes._adapter_command(), target, identity, credential
    )
    before = json.dumps(saved).encode()
    settings.write_bytes(before)
    review = await client.get("/claude-desktop", headers=CONTROL)
    assert token not in review.text
    revision = review.json()["reset_revision"]
    if case == "paired":
        assert revision is None
        assert (await _read(client, identity, project)).status_code == 200
        return
    assert revision
    if case == "renewed":
        run = routes.asyncio.to_thread

        async def interleave(function, *args, **kwargs):
            if getattr(function, "__func__", None) is claude.ResetPlan.apply:
                renewed = await client.post(f"{url}/{identity}/renew", json={"ttl_seconds": 3600}, headers=CONTROL)
                assert renewed.status_code == 200
            return await run(function, *args, **kwargs)

        monkeypatch.setattr(routes.asyncio, "to_thread", interleave)
    done = await client.post("/claude-desktop/reset", json={"revision": revision}, headers=CONTROL)
    if case == "renewed":
        assert done.status_code == 409 and done.json()["detail"] == "changed"
        assert settings.read_bytes() == before
        assert (await client.get("/claude-desktop", headers=CONTROL)).json()["reset_revision"] is None
    else:
        assert done.status_code == 200 and json.loads(settings.read_bytes()) == USER
    if case in ("renewed", "wrong_project", "wrong_credential"):
        response = await client.post(
            f"/inspection/{project}/{identity}/call",
            headers={"Authorization": f"Bearer {token}"},
            json={"operation": "list_node_types", "arguments": {"limit": 1}},
        )
        assert response.status_code == 200
