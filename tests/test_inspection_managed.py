"""Workbench control, adapter restart and OS-store failures without touching a real credential store."""

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from spectra_sherpa.app.api.v1.routes import inspection
from spectra_sherpa.app.core.config import app_config
from spectra_sherpa.app.models.inspection_grant import InspectionGrant, InspectionPairing
from spectra_sherpa.app.models.project import Project
from spectra_sherpa.mcp import managed_connection as vault
from tests.test_inspection_routes import CONTROL, endpoint  # noqa: F401

PAIR = {"assistant": "Claude", "access": "results", "ttl_seconds": 3600, "confirm_external_provider": True}


def adapter_available(monkeypatch, available):
    # Isolate the optional SDK probe to this route. The protected store is a test double.
    def find_spec(name):
        assert name == "mcp"
        return object() if available else None

    monkeypatch.setattr(inspection, "importlib", SimpleNamespace(util=SimpleNamespace(find_spec=find_spec)))


@pytest.fixture
def protected(monkeypatch):
    monkeypatch.setattr(app_config, "mode", "local")
    adapter_available(monkeypatch, True)
    entries = {}
    backend = SimpleNamespace(
        set_password=lambda s, u, v: entries.__setitem__((s, u), v),
        get_password=lambda s, u: entries.get((s, u)),
        delete_password=lambda s, u: entries.pop((s, u)),
    )
    monkeypatch.setattr(vault, "_vault", lambda: backend)
    return entries, backend


async def test_missing_adapter_refuses_pairing(endpoint, protected, monkeypatch):  # noqa: F811
    client, project = endpoint
    adapter_available(monkeypatch, False)
    issued = await client.post(f"/projects/{project}/inspection-pairings", json=PAIR, headers=CONTROL)
    assert issued.status_code == 503
    assert issued.json() == {"detail": "Install the local MCP adapter"}
    assert protected[0] == {}
    assert (await client.get("/inspection-pairings", headers=CONTROL)).json() == []


async def test_pairing_lifecycle_and_restart(endpoint, protected, test_session, test_user, monkeypatch):  # noqa: F811
    client, project = endpoint
    entries, backend = protected
    path = f"/projects/{project}/inspection-pairings"
    issued = await client.post(path, json=PAIR, headers=CONTROL)
    assert issued.status_code == 201, issued.text
    assert set(issued.json()) == {"assistant", "pairing_id"}
    pairing = issued.json()["pairing_id"]
    first = vault.load(pairing, project)
    assert first.credential not in repr(first) and len(entries) == 1
    other = Project(name="Another", user_id=test_user.id)
    test_session.add(other)
    await test_session.commit()
    grant_path = f"/projects/{other.id}/inspection-pairings"
    grant = {**PAIR, "pairing_id": pairing}
    assert (await client.post(grant_path, json={**grant, "assistant": "ChatGPT"}, headers=CONTROL)).status_code == 403
    assert (await client.post(grant_path, json=grant, headers=CONTROL)).status_code == 201
    assert (await client.post(grant_path, json=grant, headers=CONTROL)).status_code == 403
    assert len(entries) == 1
    restarted = vault.load(pairing, other.id)
    assert restarted.credential == first.credential
    directory = await client.get("/inspection-projects", headers=CONTROL)
    pairings = await client.get("/inspection-pairings", headers=CONTROL)
    assert pairings.json() == [issued.json()]
    for response in (issued, directory, pairings):
        assert first.credential not in response.text and "token_digest" not in response.text
        assert response.headers["cache-control"] == "no-store"
    clients = {row["id"]: row["connections"][0] for row in directory.json() if row["connections"]}
    assert clients[project]["pairing_id"] == clients[other.id]["pairing_id"] == pairing

    async def read(conn):
        return await client.post(
            f"/inspection/{conn.project_id}/{conn.client_id}/call",
            headers={"Authorization": f"Bearer {conn.credential}"},
            json={"operation": "list_node_types", "arguments": {"limit": 1}},
        )

    assert (await read(first)).status_code == 200 and (await read(restarted)).status_code == 200
    assert (
        await client.delete(f"/projects/{project}/inspection-clients/{clients[project]['client_id']}", headers=CONTROL)
    ).status_code == 204
    assert (await read(first)).status_code in (401, 403)
    assert (await read(restarted)).status_code == 200
    disconnected = await client.delete(f"/inspection-pairings/{pairing}", headers=CONTROL)
    assert disconnected.json() == {"credential_removed": True, "settings_removed": True} and not entries
    assert (await read(restarted)).status_code in (401, 403)
    with pytest.raises(vault.ProtectionUnavailable):
        vault.load(pairing, project)


@pytest.mark.parametrize("failure", ["locked", "missing", "wrong"])
async def test_rollback_on_vault_failure(endpoint, protected, test_session, failure):  # noqa: F811
    client, project = endpoint
    entries, backend = protected

    def fail(*args):
        if failure == "locked":
            raise RuntimeError("private failure")
        return None if failure == "missing" else "mismatch"

    backend.get_password = fail
    response = await client.post(f"/projects/{project}/inspection-pairings", json=PAIR, headers=CONTROL)
    assert response.status_code == 503 and "private failure" not in response.text
    assert not entries
    assert await test_session.scalar(select(InspectionPairing)) is None
    assert await test_session.scalar(select(InspectionGrant)) is None


async def test_workbench_only_and_disconnect_when_locked(endpoint, protected):  # noqa: F811
    client, project = endpoint
    _, backend = protected
    path = f"/projects/{project}/inspection-pairings"
    for headers in (
        {},
        {**CONTROL, "Origin": "https://example.com"},
        {**CONTROL, "Authorization": "Bearer ssmcp_untrusted"},
    ):
        assert (await client.post(path, json=PAIR, headers=headers)).status_code == 403
    assert (
        await client.post(path, json={**PAIR, "confirm_external_provider": False}, headers=CONTROL)
    ).status_code == 422
    response = await client.post(path, json=PAIR, headers=CONTROL)
    pairing = response.json()["pairing_id"]

    def locked(*args):
        raise RuntimeError("locked")

    backend.delete_password = locked
    result = await client.delete(f"/inspection-pairings/{pairing}", headers=CONTROL)
    assert result.json() == {"credential_removed": False, "settings_removed": True}
    assert (await client.get("/inspection-pairings", headers=CONTROL)).json() == []
    stale = vault.load(pairing, project)
    refused = await client.post(
        f"/inspection/{project}/{pairing}/call",
        headers={"Authorization": f"Bearer {stale.credential}"},
        json={"operation": "list_node_types", "arguments": {}},
    )
    assert refused.status_code in (401, 403)


def test_adapter_does_not_accept_destination_or_secret_substitution(protected, monkeypatch, tmp_path):
    from uuid import uuid4

    from spectra_sherpa import cli
    from spectra_sherpa.mcp import server

    pairing = str(uuid4())
    origin = "http://127.0.0.1:8000"
    token = "ssmcp_" + "a" * 43
    vault.store(pairing, token, origin, tmp_path)
    routes = []

    async def capture(connection):
        routes.append(connection)

    monkeypatch.setattr(server, "serve", capture)
    monkeypatch.setenv("SPECTRA_INSPECTION_CREDENTIAL", "ssmcp_" + "b" * 43)
    args = ["mcp", "--pairing-id", pairing, "--project-id", "7", "--workbench-url", "http://127.0.0.1:8001"]
    cli.main(args)
    cli.main(args)
    assert routes[0] == routes[1]
    assert routes[0].credential == token and routes[0].desktop_profile == tmp_path
    assert routes[0].base_url == origin and routes[0].project_id == 7
    with pytest.raises(SystemExit, match="Invalid inspection connection"):
        cli.main([*args, "--desktop-profile", str(tmp_path / "other")])
    assert len(routes) == 2


@pytest.mark.parametrize("platform", ["darwin", "linux", "win32"])
def test_missing_native_backend_cannot_use_environment_fallback(monkeypatch, platform):
    import sys
    from uuid import uuid4

    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")
    monkeypatch.setitem(sys.modules, "keyring.backends.macOS", None)
    monkeypatch.setitem(sys.modules, "keyring.backends.Windows", None)
    monkeypatch.setitem(sys.modules, "keyring.backends.SecretService", None)
    pairing = str(uuid4())
    with pytest.raises(vault.ProtectionUnavailable):
        vault.store(pairing, "ssmcp_" + "a" * 43, "http://127.0.0.1:8000", None)
    with pytest.raises(vault.ProtectionUnavailable):
        vault.load(pairing, 1)


@pytest.mark.parametrize("cleanup", ["no_op", "unreadable", "already_absent"])
async def test_disconnect_confirms_absence_after_revocation(endpoint, protected, cleanup):  # noqa: F811
    client, project = endpoint
    entries, backend = protected
    path = f"/projects/{project}/inspection-pairings"
    pairing = (await client.post(path, json=PAIR, headers=CONTROL)).json()["pairing_id"]
    active = vault.load(pairing, project)
    if cleanup == "no_op":
        backend.delete_password = lambda *_: None
    elif cleanup == "unreadable":

        def unavailable(*args):
            raise RuntimeError("private storage failure")

        backend.get_password = unavailable
    else:
        entries.clear()

    result = await client.delete(f"/inspection-pairings/{pairing}", headers=CONTROL)
    assert result.json() == {"credential_removed": cleanup == "already_absent", "settings_removed": True}
    assert bool(entries) == (cleanup == "no_op")
    assert (await client.get("/inspection-pairings", headers=CONTROL)).json() == []
    refused = await client.post(
        f"/inspection/{pairing}/call",
        headers={"Authorization": f"Bearer {active.credential}"},
        json={"operation": "list_projects", "arguments": {}},
    )
    assert refused.status_code == 403
    assert active.credential not in result.text + refused.text


@pytest.mark.parametrize("failure", ["locked", "missing", "different_token"])
async def test_unavailable_pair_cannot_expand_to_another_project(
    endpoint, protected, test_session, test_user, monkeypatch, failure  # noqa: F811
):
    client, project = endpoint
    entries, backend = protected
    other = Project(name="Second", user_id=test_user.id)
    test_session.add(other)
    await test_session.commit()
    issued = await client.post(f"/projects/{project}/inspection-pairings", json=PAIR, headers=CONTROL)
    pairing = issued.json()["pairing_id"]
    original = vault.load(pairing)
    previous = entries.copy()

    def unavailable(*key):
        if failure == "locked":
            raise RuntimeError("private storage failure")
        if failure == "missing":
            return None
        return previous[key].replace(original.credential, "ssmcp_" + "b" * 43)

    with monkeypatch.context() as patch:
        patch.setattr(backend, "get_password", unavailable)
        response = await client.post(
            f"/projects/{other.id}/inspection-pairings", json={**PAIR, "pairing_id": pairing}, headers=CONTROL
        )
        assert response.status_code == 503
        assert response.json() == {"detail": "Protected assistant storage unavailable"}
    assert entries == previous and vault.load(pairing) == original
    assert (await client.get(f"/projects/{other.id}/inspection-clients", headers=CONTROL)).json() == []
    assert (await client.get("/inspection-pairings", headers=CONTROL)).json() == [issued.json()]


@pytest.mark.parametrize("failure", ["locked", "missing", "damaged"])
def test_adapter_restart_refuses_unavailable_pair_even_with_environment_credential(protected, monkeypatch, failure):
    from uuid import uuid4

    from spectra_sherpa import cli
    from spectra_sherpa.mcp import server

    _, backend = protected
    pairing = str(uuid4())
    token = "ssmcp_" + "a" * 43
    vault.store(pairing, token, "http://127.0.0.1:8000", None)

    def unavailable(*args):
        if failure == "locked":
            raise RuntimeError("private storage failure")
        return None if failure == "missing" else "{"

    async def unexpected(connection):
        pytest.fail("Adapter started without a usable protected entry")

    backend.get_password = unavailable
    monkeypatch.setattr(server, "serve", unexpected)
    monkeypatch.setenv("SPECTRA_INSPECTION_CREDENTIAL", token)
    with pytest.raises(SystemExit, match="^Invalid inspection connection configuration$"):
        cli.main(["mcp", "--pairing-id", pairing])


@pytest.mark.parametrize("operation", ["create", "disconnect", "verify"])
async def test_cancel_unlock_does_not_reprompt(endpoint, protected, test_session, monkeypatch, operation):  # noqa: F811
    import sys

    class KeyringLocked(Exception):
        pass

    monkeypatch.setitem(sys.modules, "keyring.errors", SimpleNamespace(KeyringLocked=KeyringLocked))
    client, project = endpoint
    entries, backend = protected
    path = f"/projects/{project}/inspection-pairings"
    attempts = []

    def cancelled(*args):
        attempts.append("cancel")
        raise KeyringLocked("private storage failure")

    if operation == "disconnect":
        pair = (await client.post(path, json=PAIR, headers=CONTROL)).json()["pairing_id"]
        backend.delete_password = backend.get_password = cancelled
        response = await client.delete(f"/inspection-pairings/{pair}", headers=CONTROL)
        assert response.json() == {"credential_removed": False, "settings_removed": True}
        assert entries and (await client.get("/inspection-pairings", headers=CONTROL)).json() == []
    else:
        if operation == "create":
            backend.set_password = backend.delete_password = backend.get_password = cancelled
        else:
            # A failed verification follows a successful write. Still remove that entry.
            original = backend.get_password

            def verify(*args):
                if not attempts:
                    cancelled()
                return original(*args)

            backend.get_password = verify
        response = await client.post(path, json=PAIR, headers=CONTROL)
        assert response.status_code == 503
        assert response.json() == {"detail": "Protected assistant storage unavailable"}
        assert not entries
        assert await test_session.scalar(select(InspectionPairing)) is None
        assert await test_session.scalar(select(InspectionGrant)) is None
    assert attempts == ["cancel"]
