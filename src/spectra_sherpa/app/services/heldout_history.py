"""Record development and held-out specimen use per run, and label reuse.

Every completed run with a train/test split records which specimen tokens it
used for development and which it held out. Before recording, the run is
labelled from earlier runs in the same project, by any collaborator:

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

from sqlalchemy import or_, select, tuple_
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


async def prior_use(
    session: AsyncSession,
    *,
    tokens: Iterable[Token],
    actor_id: int | None = None,
    project_id: int | None = None,
) -> list[Any]:
    """Recorded rows for ``tokens`` used by ``actor_id`` anywhere or by anyone in ``project_id``.

    The Workbench label passes only the project, so collaborators' use counts.
    Governed channels pass both: an actor's own use elsewhere counts too.
    """
    from spectra_sherpa.app.models.heldout_member_use import HeldoutMemberUse as Use

    scopes = []
    if actor_id is not None:
        scopes.append(Use.actor_id == actor_id)
    if project_id is not None:
        scopes.append(Use.project_id == project_id)
    if not scopes:
        raise ValueError("Held-out history lookup requires an actor or a project")
    wanted = sorted(tokens)
    rows = []
    for offset in range(0, len(wanted), _BATCH):
        query = select(Use).where(
            or_(*scopes),
            tuple_(Use.domain, Use.field, Use.digest).in_(wanted[offset : offset + _BATCH]),
        )
        rows.extend((await session.scalars(query)).all())
    return rows


def assess(held_out: set[Token], development: set[Token], rows: Iterable[Any]) -> dict[str, Any]:
    """Label the current run from earlier rows, before it is recorded."""
    rows = list(rows)
    developed = {(row.domain, row.field, row.digest) for row in rows if row.role == "development"}
    assessments: dict[Token, int] = {}
    for row in rows:
        if row.role == "held_out":
            token = (row.domain, row.field, row.digest)
            assessments[token] = assessments.get(token, 0) + row.run_count
    recycled = len(held_out & developed)
    repeated = len(held_out & set(assessments))
    status = "recycled" if recycled else "previously_assessed" if repeated else "no_prior_recorded_use"
    return {
        "schema": SCHEMA,
        "status": status,
        "held_out_specimens": len(held_out),
        "held_out_previously_developed": recycled,
        "held_out_previously_assessed": repeated,
        "prior_assessments": max((assessments.get(token, 0) for token in held_out), default=0),
        "development_previously_held_out": len(development & set(assessments)),
        "prior_history": "recorded_runs_only",
    }


async def _channel(session: AsyncSession, run_id: int) -> str:
    from spectra_sherpa.app.models.execution_run import ExecutionRunSnapshot

    snapshot = await session.get(ExecutionRunSnapshot, run_id)
    return snapshot.started_via if snapshot is not None else "unrecorded"


def _upsert(session: AsyncSession):
    dialect = session.bind.dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        raise ValueError(f"Held-out history does not support {dialect}")
    return insert


def _run_key(run: Any) -> str:
    executed = getattr(run, "executed_at", None)
    return f"{run.id}:{executed.isoformat() if executed is not None else ''}"[:64]


async def _record(session: AsyncSession, run: Any, channel: str, uses: list[tuple[str, Token]]) -> None:
    """Count each (role, token) once per run, atomically under concurrent runs."""
    from spectra_sherpa.app.models.heldout_member_use import HeldoutMemberUse as Use

    insert = _upsert(session)
    now = datetime.now(timezone.utc)
    values = [
        {
            "actor_id": run.user_id,
            "project_id": run.project_id,
            "domain": domain,
            "field": field,
            "digest": digest,
            "role": role,
            "channel": channel,
            "first_run_id": run.id,
            "last_run_id": run.id,
            "last_run_key": _run_key(run),
            "run_count": 1,
            "created_at": now,
            "updated_at": now,
        }
        for role, (domain, field, digest) in uses
    ]
    for offset in range(0, len(values), _BATCH):
        statement = insert(Use).values(values[offset : offset + _BATCH])
        excluded = statement.excluded
        statement = statement.on_conflict_do_update(
            index_elements=["actor_id", "project_id", "domain", "field", "digest", "role", "channel"],
            set_={
                "run_count": Use.run_count + 1,
                "last_run_id": excluded.last_run_id,
                "last_run_key": excluded.last_run_key,
                "updated_at": excluded.updated_at,
            },
            # Re-recording the same run is a no-op, so a retry never double counts.
            where=Use.last_run_key != excluded.last_run_key,
        )
        await session.execute(statement)


async def _governed_elsewhere(session: AsyncSession, run: Any) -> bool:
    from spectra_sherpa.app.core.config import app_config

    return app_config.site_profile == "demo" or (run.id is not None and await _channel(session, run.id) == "mcp")


async def _label_and_record(
    session: AsyncSession, run: Any, development: set[Token], held_out: set[Token]
) -> dict[str, Any]:
    if run.project_id is None or run.id is None:
        return {"schema": SCHEMA, "status": "not_recorded", "reason": "run_scope_unavailable"}
    rows = await prior_use(session, tokens=development | held_out, project_id=run.project_id)
    key = _run_key(run)
    history = assess(held_out, development, (row for row in rows if row.last_run_key != key))
    channel = await _channel(session, run.id)
    uses = [("development", token) for token in sorted(development)] + [
        ("held_out", token) for token in sorted(held_out)
    ]
    await _record(session, run, channel, uses)
    history["channel"] = channel
    return history


async def record_run_heldout_history(
    session: AsyncSession,
    run: Any,
    raw_outputs: Mapping[str, Any] | None,
    definition: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Label and record one run in the caller's transaction; ``None`` if it has no split.

    The label counts everyone's earlier use in the project, so a collaborator's
    development or assessment of the same specimens is visible. Two runs that
    finish at the same moment may each be labelled without seeing the other,
    but both are always recorded. Runs dispatched over MCP and runs on the Demo
    site are governed by their own ledgers, which refuse reuse; they are not
    recorded here twice.
    """
    if await _governed_elsewhere(session, run):
        return None
    try:
        populations = split_populations(raw_outputs, definition)
    except LookupError:
        return {"schema": SCHEMA, "status": "not_recorded", "reason": "specimen_identity_unavailable"}
    if populations is None:
        return None
    development, held_out = populations
    return await _label_and_record(session, run, development, held_out)


class AssessmentInputs:
    """Held-out specimens of a batch application, collected one input at a time.

    An input with reference values assesses the applied model on its specimens.
    A prediction-only input makes no accuracy claim and is not recorded.
    """

    def __init__(self) -> None:
        self.held_out: set[Token] = set()
        self.assessed = 0
        self.unidentified = 0

    def add(self, dataset: object) -> None:
        if getattr(dataset, "target", None) is None:
            return
        tokens = specimen_tokens(dataset)
        if tokens is None:
            self.unidentified += 1
            return
        self.assessed += 1
        self.held_out.update(tokens)


async def record_assessment_heldout_history(
    session: AsyncSession, run: Any, inputs: AssessmentInputs
) -> dict[str, Any] | None:
    """Label and record a model applied to inputs with reference values; ``None`` if none had any.

    The applied model's development specimens were recorded by the run that
    trained it, so applying it to them is labelled ``recycled``.
    """
    if await _governed_elsewhere(session, run):
        return None
    if inputs.unidentified and not inputs.assessed:
        return {"schema": SCHEMA, "status": "not_recorded", "reason": "specimen_identity_unavailable"}
    if not inputs.assessed:
        return None
    history = await _label_and_record(session, run, set(), inputs.held_out)
    if inputs.unidentified:
        history["unidentified_inputs"] = inputs.unidentified
    return history
