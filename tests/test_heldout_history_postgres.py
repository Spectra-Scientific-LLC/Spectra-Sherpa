"""Concurrent held-out history writes on real PostgreSQL; opt-in like the publication proofs.

PUBLICATION_TEST_POSTGRES_URL names an administrative disposable cluster. Each
test owns a new database and drops it afterwards.
"""

import asyncio
import os
from datetime import datetime, timezone
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import spectra_sherpa.app.models  # noqa: F401
from spectra_sherpa.app.db.base import Base
from spectra_sherpa.app.models.execution_run import ExecutionRun
from spectra_sherpa.app.models.heldout_member_use import HeldoutMemberUse
from spectra_sherpa.app.models.project import Project
from spectra_sherpa.app.models.user import User
from spectra_sherpa.app.services.heldout_history import record_run_heldout_history
from tests.test_heldout_history import split

URL = os.environ.get("PUBLICATION_TEST_POSTGRES_URL", "")
if os.environ.get("REQUIRE_PUBLICATION_POSTGRES") == "1" and not URL:
    raise RuntimeError("PUBLICATION_TEST_POSTGRES_URL required")
pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def factory():
    if not URL:
        pytest.skip("Disposable PostgreSQL not configured")
    name = "heldout_history_" + uuid4().hex
    admin = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    async with admin.connect() as connection:
        await connection.execute(text(f'CREATE DATABASE "{name}"'))
    engine = create_async_engine(make_url(URL).set(database=name).render_as_string(hide_password=False))
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        async with admin.connect() as connection:
            await connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await admin.dispose()


async def scope(factory):
    async with factory.begin() as session:
        owner, collaborator = User(username="owner"), User(username="collaborator")
        session.add_all([owner, collaborator])
        await session.flush()
        project = Project(user_id=owner.id, name="Shared", description="")
        session.add(project)
        await session.flush()
        return owner.id, collaborator.id, project.id


async def new_run(factory, user_id, project_id):
    async with factory.begin() as session:
        run = ExecutionRun(
            user_id=user_id,
            project_id=project_id,
            name="Split run",
            status="completed",
            params_snapshot={},
            results_summary={},
            executed_at=datetime.now(timezone.utc),
        )
        session.add(run)
        await session.flush()
        return run


async def overlapping_records(factory, runs):
    """Both transactions write before either commits, so the upserts truly contend."""
    written = asyncio.Barrier(len(runs))
    labels = []

    async def record(run):
        async with factory.begin() as session:
            labels.append(await record_run_heldout_history(session, run, split(["A", "B"], ["C"])))
            await written.wait()  # the second writer blocks on the first one's row locks

    await asyncio.wait_for(asyncio.gather(*(record(run) for run in runs)), timeout=30)
    return labels


async def test_concurrent_runs_by_one_actor_both_count(factory):
    owner, _, project = await scope(factory)
    runs = [await new_run(factory, owner, project), await new_run(factory, owner, project)]
    labels = await asyncio.wait_for(contended_records(factory, runs), timeout=40)
    assert all(label["status"] in {"no_prior_recorded_use", "previously_assessed"} for label in labels)
    async with factory() as session:
        uses = (await session.scalars(select(HeldoutMemberUse))).all()
    assert sorted((use.role, use.run_count) for use in uses) == [
        ("development", 2),
        ("development", 2),
        ("held_out", 2),
    ]


async def contended_records(factory, runs):
    """The second writer upserts the same rows while the first transaction is still open.

    It must wait on the first writer's row locks and then increment, never fail on
    the unique key or overwrite the first count.
    """
    first_written = asyncio.Event()
    labels = []

    async def first(run):
        async with factory.begin() as session:
            labels.append(await record_run_heldout_history(session, run, split(["A", "B"], ["C"])))
            first_written.set()
            await asyncio.sleep(0.5)  # hold the transaction open while the second writer contends

    async def second(run):
        await first_written.wait()
        async with factory.begin() as session:
            labels.append(await record_run_heldout_history(session, run, split(["A", "B"], ["C"])))

    await asyncio.gather(first(runs[0]), second(runs[1]))
    return labels


async def test_collaborators_recording_together_are_both_kept_and_visible(factory):
    owner, collaborator, project = await scope(factory)
    runs = [await new_run(factory, owner, project), await new_run(factory, collaborator, project)]
    await overlapping_records(factory, runs)
    async with factory() as session:
        uses = (await session.scalars(select(HeldoutMemberUse))).all()
    assert {use.actor_id for use in uses} == {owner, collaborator}
    assert all(use.run_count == 1 for use in uses)
    later = await new_run(factory, owner, project)
    async with factory.begin() as session:
        label = await record_run_heldout_history(session, later, split(["A", "B"], ["C"]))
    assert label["status"] == "previously_assessed" and label["prior_assessments"] == 2
