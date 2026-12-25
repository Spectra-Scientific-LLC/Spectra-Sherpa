"""Local managed credentials with real persisted grants and fresh bridge transactions."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import sqlalchemy as sa

from spectra_sherpa.app.core.config import app_config
from spectra_sherpa.app.models.data_egress import DataEgressPermission, UserEgressDefaults
from spectra_sherpa.app.models.inspection_grant import InspectionCall, InspectionGrant, InspectionPairing
from spectra_sherpa.app.services import inspection_bridge as bridge
from spectra_sherpa.app.services.inspection_grants import (
    InspectionAccessDenied,
    authenticate_inspection_client,
    disconnect_inspection_client,
    grant_inspection_project,
    pair_inspection_client,
    renew_inspection_credential,
    revoke_inspection_credential,
)
from tests.inspection_navigation_fixtures import navigation  # noqa: F401
from tests.test_init_db_bootstrap import _run_downgrade, _run_upgrade


@pytest.fixture
async def managed(navigation, test_user, monkeypatch):  # noqa: F811
    monkeypatch.setattr(app_config, "mode", "local")
    async with navigation.sessions.begin() as db:
        pair = await pair_inspection_client(db, test_user, "Claude")
        assert pair.token not in repr(pair)
        row = await db.get(InspectionPairing, pair.pairing_id)
        assert pair.token not in repr(vars(row))
    return navigation, pair


async def read(nav, pair, key):
    return await bridge.InspectionBridge(timeout_seconds=30).call(
        nav.sessions,
        token=pair.token,
        client_id=pair.pairing_id,
        project_id=nav.projects[key].id,
        operation="list_node_types",
        arguments={"limit": 1},
    )


async def test_explicit_grants_disconnect_and_legacy_isolation(managed, test_user):
    nav, pair = managed
    a, b = (nav.projects[k].id for k in "AB")
    with pytest.raises(InspectionAccessDenied):
        await read(nav, pair, "A")
    async with nav.sessions.begin() as db:
        first = await grant_inspection_project(db, test_user, pair.pairing_id, a)
        second = await grant_inspection_project(db, test_user, pair.pairing_id, b, project_summaries=True)
        other = await pair_inspection_client(db, test_user, "Claude")
        await grant_inspection_project(db, test_user, other.pairing_id, a)
    assert not first.project_summaries and second.project_summaries
    assert await read(nav, pair, "A") and await read(nav, pair, "B")
    for client, key in [(pair, "C"), (other, "B")]:
        with pytest.raises(InspectionAccessDenied):
            await read(nav, client, key)
    legacy = nav.grants["ClaudeA"]
    async with nav.sessions.begin() as db:
        for token, client_id, project in [
            (legacy.token, pair.pairing_id, a),
            (legacy.token, legacy.identity.client_id, b),
            (pair.token, first.client_id, a),
            (pair.token, other.pairing_id, a),
        ]:
            with pytest.raises(InspectionAccessDenied):
                await authenticate_inspection_client(db, token, client_id=client_id, project_id=project)
        with pytest.raises(InspectionAccessDenied):
            await grant_inspection_project(db, test_user, pair.pairing_id, a)
        await revoke_inspection_credential(db, test_user, first.client_id)
    with pytest.raises(InspectionAccessDenied):
        await read(nav, pair, "A")
    assert await read(nav, pair, "B")
    async with nav.sessions.begin() as db:
        await disconnect_inspection_client(db, test_user, pair.pairing_id)
    with pytest.raises(InspectionAccessDenied):
        await read(nav, pair, "B")
    async with nav.sessions.begin() as db:
        with pytest.raises(InspectionAccessDenied):
            await renew_inspection_credential(db, test_user, b, second.client_id, 60)
        with pytest.raises(InspectionAccessDenied):
            await grant_inspection_project(db, test_user, pair.pairing_id, a)
    assert await read(nav, other, "A")
    assert await nav.read("ClaudeA", "list_node_types", limit=1)


async def test_expiry_actor_egress_and_rollback(managed, test_user):
    nav, pair = managed
    a = nav.projects["A"].id
    stranger = SimpleNamespace(id=test_user.id + 100, is_active=True)
    async with nav.sessions() as db:
        abandoned = await pair_inspection_client(db, test_user, "ChatGPT")
        await db.rollback()
    async with nav.sessions.begin() as db:
        assert await db.get(InspectionPairing, abandoned.pairing_id) is None
        with pytest.raises(InspectionAccessDenied):
            await grant_inspection_project(db, stranger, pair.pairing_id, a)
        with pytest.raises(InspectionAccessDenied):
            await disconnect_inspection_client(db, stranger, pair.pairing_id)
        first = await grant_inspection_project(db, test_user, pair.pairing_id, a)
        row = await db.get(InspectionGrant, first.client_id)
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    with pytest.raises(InspectionAccessDenied):
        await read(nav, pair, "A")
    async with nav.sessions.begin() as db:
        await renew_inspection_credential(db, test_user, a, first.client_id, 300)
    assert await read(nav, pair, "A")
    async with nav.sessions.begin() as db:
        await db.execute(
            sa.update(UserEgressDefaults)
            .where(UserEgressDefaults.user_id == test_user.id)
            .values(allow_external_mcp=False)
        )
    with pytest.raises(InspectionAccessDenied):
        await read(nav, pair, "A")
    async with nav.sessions.begin() as db:
        await disconnect_inspection_client(db, test_user, pair.pairing_id)


async def test_regrant_during_read_keeps_original_audit_and_denies_result(managed, test_user, monkeypatch):
    nav, pair = managed
    a = nav.projects["A"].id
    async with nav.sessions.begin() as db:
        first = await grant_inspection_project(db, test_user, pair.pairing_id, a)
    original = bridge.read_inspection

    async def replace(*args):
        result = await original(*args)
        async with nav.sessions.begin() as db:
            await revoke_inspection_credential(db, test_user, first.client_id)
            await grant_inspection_project(db, test_user, pair.pairing_id, a)
        return result

    monkeypatch.setattr(bridge, "read_inspection", replace)
    with pytest.raises(InspectionAccessDenied):
        await read(nav, pair, "A")
    async with nav.sessions() as db:
        receipt = await db.scalar(sa.select(InspectionCall).where(InspectionCall.client_id == first.client_id))
        assert receipt.outcome == "access_denied" and receipt.response_bytes == 0
    monkeypatch.setattr(bridge, "read_inspection", original)
    assert await read(nav, pair, "A")


def test_empty_upgrade_and_reversible_empty_schema(tmp_path):
    path = tmp_path / "managed.db"
    url = f"sqlite+aiosqlite:///{path}"
    _run_upgrade(url, "a92ba18d32c1")
    _run_upgrade(url, "b137f649a271")
    engine = sa.create_engine(f"sqlite:///{path}")
    try:
        with engine.connect() as db:
            assert db.scalar(sa.text("SELECT COUNT(*) FROM inspection_project_link")) == 0
        _run_downgrade(url, "a92ba18d32c1")
        assert not sa.inspect(engine).has_table("inspection_pairing")
    finally:
        engine.dispose()


@pytest.mark.parametrize("change", ["revoke", "replace", "expire", "disable", "privacy"])
@pytest.mark.parametrize("operation", ["get_results", "list_runs"])
async def test_grant_change_during_final_verification(managed, test_user, monkeypatch, change, operation):
    nav, pair = managed
    project = nav.projects["A"].id
    async with nav.sessions.begin() as db:
        first = await grant_inspection_project(
            db, test_user, pair.pairing_id, project, project_summaries=True, retained_results=True
        )
    arguments = {"run_id": nav.runs["ABaseline"].id} if operation == "get_results" else {"limit": 1}
    original = bridge.authorize_inspection_result

    async def verify(*args):
        await original(*args)
        async with nav.sessions.begin() as db:
            if change == "privacy":
                db.add(
                    DataEgressPermission(
                        user_id=test_user.id, data_type="models", destination="llm_context", allowed=False
                    )
                )
            elif change == "disable":
                prefs = await db.scalar(sa.select(UserEgressDefaults).where(UserEgressDefaults.user_id == test_user.id))
                prefs.allow_external_mcp = False
            elif change == "expire":
                grant = await db.get(InspectionGrant, first.client_id)
                grant.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            else:
                await revoke_inspection_credential(db, test_user, first.client_id)
                if change == "replace":
                    await grant_inspection_project(db, test_user, pair.pairing_id, project, project_summaries=True)

    monkeypatch.setattr(bridge, "authorize_inspection_result", verify)
    expected = "privacy_denied" if change == "privacy" else "access_denied"
    with pytest.raises(bridge.InspectionRefused if change == "privacy" else InspectionAccessDenied):
        await bridge.InspectionBridge(timeout_seconds=30).call(
            nav.sessions,
            token=pair.token,
            client_id=pair.pairing_id,
            project_id=project,
            operation=operation,
            arguments=arguments,
            routed=True,
        )
    async with nav.sessions() as db:
        receipt = (await db.scalars(sa.select(InspectionCall).where(InspectionCall.client_id == first.client_id))).one()
        assert (receipt.operation, receipt.outcome, receipt.response_bytes) == (operation, expected, 0)
