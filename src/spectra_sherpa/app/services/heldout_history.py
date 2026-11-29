"""Record development and held-out specimen use per run, and label reuse.

Every completed run with a train/test split records which specimen tokens it
used for development and which it held out. Before recording, the run is
labelled from earlier runs in the same project by the same actor:

* ``recycled``: held-out specimens were used for development in an earlier run,
  so held-out metrics are optimistic;
* ``previously_assessed``: the held-out specimens were already assessed in an
  earlier run, so this is a repeated assessment of the same held-out set;
* ``no_prior_recorded_use``: nothing earlier is recorded. This is not a claim
  that the specimens are untouched: use outside recorded runs is unknown.

Human runs are labelled, not refused. Channels that admit AI or delegated work
apply their own refusal rules and read these records as prior use.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from spectra_sherpa.app.services.heldout_members import specimen_tokens

SCHEMA = "spectrasherpa-heldout-history/1"
_BATCH = 250

Token = tuple[str, str, str]


_HELD_OUT_PORTS = frozenset({"X_test", "y_test"})


def _consumed_held_out(definition: Mapping[str, Any] | None) -> set[str] | None:
    """Split nodes whose held-out output feeds another node; ``None`` if unknown."""
    edges = definition.get("edges") if isinstance(definition, Mapping) else None
    if not isinstance(edges, list):
        return None
    return {
        str(edge.get("from_node_id"))
        for edge in edges
        if isinstance(edge, Mapping) and edge.get("from_output") in _HELD_OUT_PORTS
    }


def split_populations(
    raw_outputs: Mapping[str, Any] | None, definition: Mapping[str, Any] | None = None
) -> tuple[set[Token], set[Token]] | None:
    """Development and held-out specimen tokens from every split in the run.

    A held-out side counts only when the workflow uses it downstream; with no
    definition, every held-out side counts. Returns ``None`` when the run has
    no split, and raises ``LookupError`` when a split exists but its specimens
    cannot be identified.
    """
    if not isinstance(raw_outputs, Mapping):
        return None
    consumed = _consumed_held_out(definition)
    development: set[Token] = set()
    held_out: set[Token] = set()
    found = False
    for node_id, outputs in raw_outputs.items():
        if not isinstance(outputs, Mapping) or "X_train" not in outputs or "X_test" not in outputs:
            continue
        found = True
        train = specimen_tokens(outputs["X_train"])
        test = specimen_tokens(outputs["X_test"])
        if train is None or test is None:
            raise LookupError("held-out specimens cannot be identified")
        development.update(train)
        if consumed is None or str(node_id) in consumed:
            held_out.update(test)
    return (development, held_out) if found else None


async def _rows(session: AsyncSession, model, actor_id: int, project_id: int | None, tokens: Iterable[Token]):
    wanted = sorted(tokens)
    rows = []
    for offset in range(0, len(wanted), _BATCH):
        query = select(model).where(
            model.actor_id == actor_id,
            tuple_(model.domain, model.field, model.digest).in_(wanted[offset : offset + _BATCH]),
        )
        if project_id is not None:
            query = query.where(model.project_id == project_id)
        rows.extend((await session.scalars(query)).all())
    return rows


async def prior_use(
    session: AsyncSession, *, actor_id: int, tokens: Iterable[Token], project_id: int | None = None
) -> list[Any]:
    """Recorded rows for ``tokens``; actor-wide when ``project_id`` is ``None``."""
    from spectra_sherpa.app.models.heldout_member_use import HeldoutMemberUse

    return await _rows(session, HeldoutMemberUse, actor_id, project_id, tokens)


def assess(held_out: set[Token], development: set[Token], rows: Iterable[Any]) -> dict[str, Any]:
    """Label the current run from earlier rows, before it is recorded."""
    developed = {(row.domain, row.field, row.digest) for row in rows if row.role == "development"}
    assessed = [row for row in rows if row.role == "held_out"]
    assessed_tokens = {(row.domain, row.field, row.digest) for row in assessed}
    recycled = len(held_out & developed)
    repeated = len(held_out & assessed_tokens)
    status = "recycled" if recycled else "previously_assessed" if repeated else "no_prior_recorded_use"
    return {
        "schema": SCHEMA,
        "status": status,
        "held_out_specimens": len(held_out),
        "held_out_previously_developed": recycled,
        "held_out_previously_assessed": repeated,
        "prior_assessments": max(
            (row.run_count for row in assessed if (row.domain, row.field, row.digest) in held_out), default=0
        ),
        "development_previously_held_out": len(development & assessed_tokens),
        "prior_history": "recorded_runs_only",
    }


async def _channel(session: AsyncSession, run_id: int) -> str:
    from spectra_sherpa.app.models.execution_run import ExecutionRunSnapshot

    snapshot = await session.get(ExecutionRunSnapshot, run_id)
    return snapshot.started_via if snapshot is not None else "unrecorded"


async def record_run_heldout_history(
    session: AsyncSession,
    run: Any,
    raw_outputs: Mapping[str, Any] | None,
    definition: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Label and record one run in the caller's transaction; ``None`` if it has no split.

    Runs dispatched over MCP and runs on the Demo site are governed by their own
    held-out ledgers, which refuse reuse; they are not recorded here twice.
    """
    from spectra_sherpa.app.core.config import app_config
    from spectra_sherpa.app.models.heldout_member_use import HeldoutMemberUse

    if app_config.site_profile == "demo" or (run.id is not None and await _channel(session, run.id) == "mcp"):
        return None
    try:
        populations = split_populations(raw_outputs, definition)
    except LookupError:
        return {"schema": SCHEMA, "status": "not_recorded", "reason": "specimen_identity_unavailable"}
    if populations is None:
        return None
    development, held_out = populations
    if run.project_id is None or run.id is None:
        return {"schema": SCHEMA, "status": "not_recorded", "reason": "run_scope_unavailable"}
    rows = await _rows(session, HeldoutMemberUse, run.user_id, run.project_id, development | held_out)
    history = assess(held_out, development, rows)
    channel = await _channel(session, run.id)
    now = datetime.now(timezone.utc)
    existing = {(row.domain, row.field, row.digest, row.role): row for row in rows}
    for role, tokens in (("development", development), ("held_out", held_out)):
        for domain, field, digest in sorted(tokens):
            row = existing.get((domain, field, digest, role))
            if row is None:
                session.add(
                    HeldoutMemberUse(
                        actor_id=run.user_id,
                        project_id=run.project_id,
                        domain=domain,
                        field=field,
                        digest=digest,
                        role=role,
                        first_run_id=run.id,
                        last_run_id=run.id,
                        run_count=1,
                        channels=[channel],
                        created_at=now,
                        updated_at=now,
                    )
                )
            elif row.last_run_id != run.id:
                row.last_run_id = run.id
                row.run_count += 1
                if channel not in row.channels:
                    row.channels = [*row.channels, channel]
                row.updated_at = now
    await session.flush()
    history["channel"] = channel
    return history
