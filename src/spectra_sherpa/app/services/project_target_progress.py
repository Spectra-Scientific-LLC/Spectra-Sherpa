"""Dashboard milestones from retained actor-owned project evidence."""

from asyncio import to_thread
from collections import defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from spectra_sherpa.app.models.execution_run import ExecutionRun
from spectra_sherpa.app.models.experiment import Experiment
from spectra_sherpa.app.models.model_artifact import ModelArtifact
from spectra_sherpa.app.models.report_export import ReportExport
from spectra_sherpa.app.schemas.projects import TargetProgress
from spectra_sherpa.app.services.experiments import read_metadata, resolve_data_path
from spectra_sherpa.app.services.model_store import get_model_store
from spectra_sherpa.app.services.run_lineage import project_run_lineage

_RECENT_RECORDS = 25


def _model_targets(artifact: ModelArtifact) -> list[tuple[str, str | None]]:
    try:
        manifest = get_model_store().load_manifest(artifact.artifact_uid)
    except (OSError, RuntimeError, ValueError):
        return []
    if manifest.get("integrity_hash") != artifact.integrity_hash:
        return []
    identity = manifest.get("response_identity")
    if isinstance(identity, dict):
        names, units = identity.get("names"), identity.get("units")
        if isinstance(names, list) and isinstance(units, list) and len(names) == len(units):
            return [
                (name, unit)
                for name, unit in zip(names, units, strict=True)
                if isinstance(name, str) and name and (unit is None or isinstance(unit, str))
            ]
    name = manifest.get("selected_target")
    units = manifest.get("target_units")
    return [(name, units if isinstance(units, str) else None)] if isinstance(name, str) and name else []


def _chosen_targets(experiments: list[Experiment]) -> set[str]:
    names = set()
    for experiment in experiments:
        path = resolve_data_path(experiment.metadata_path)
        try:
            choice = read_metadata(path).get("analysis_selection")
        except (OSError, ValueError):
            continue
        if isinstance(choice, dict) and isinstance(choice.get("selected_target"), str) and choice["selected_target"]:
            names.add(choice["selected_target"])
    return names


def _bounded_by_project(statement: Any, entity: Any):
    ranked = statement.add_columns(
        func.row_number().over(partition_by=entity.project_id, order_by=entity.id.desc()).label("project_rank")
    ).subquery()
    return select(entity).join(ranked, ranked.c.id == entity.id).where(ranked.c.project_rank <= _RECENT_RECORDS)


async def recent_target_progress(
    session: AsyncSession, actor_id: int, project_ids: list[int]
) -> dict[int, list[TargetProgress]]:
    if not project_ids:
        return {}
    source = await session.execute(
        select(ModelArtifact, ExecutionRun)
        .join(ExecutionRun, ExecutionRun.id == ModelArtifact.source_run_id)
        .where(
            ModelArtifact.user_id == actor_id,
            ModelArtifact.is_active.is_(True),
            ModelArtifact.project_id.in_(project_ids),
            ExecutionRun.user_id == actor_id,
            ExecutionRun.project_id == ModelArtifact.project_id,
            ExecutionRun.status == "completed",
            ModelArtifact.id.in_(
                _bounded_by_project(
                    select(ModelArtifact.id).where(
                        ModelArtifact.user_id == actor_id,
                        ModelArtifact.project_id.in_(project_ids),
                        ModelArtifact.is_active.is_(True),
                        ModelArtifact.source_run_id.is_not(None),
                    ),
                    ModelArtifact,
                ).with_only_columns(ModelArtifact.id)
            ),
        )
    )
    by_project = defaultdict(list)
    for artifact, run in source.all():
        by_project[artifact.project_id].append((artifact, run))
    selected = await session.scalars(
        _bounded_by_project(
            select(Experiment.id).where(Experiment.user_id == actor_id, Experiment.project_id.in_(project_ids)),
            Experiment,
        )
    )
    experiments = defaultdict(list)
    for experiment in selected.all():
        experiments[experiment.project_id].append(experiment)
    applications = defaultdict(dict)
    application_rows = await session.execute(
        _bounded_by_project(
            select(ExecutionRun.id).where(
                ExecutionRun.user_id == actor_id,
                ExecutionRun.project_id.in_(by_project),
                ExecutionRun.run_kind == "batch_inference",
                ExecutionRun.status == "completed",
            ),
            ExecutionRun,
        ).with_only_columns(ExecutionRun.project_id, ExecutionRun.id, ExecutionRun.succeeded_artifact_uids)
    )
    for project_id, run_id, uids in application_rows.all():
        for uid in uids or []:
            if uid:
                applications[project_id].setdefault(uid, set()).add(run_id)
    reported = defaultdict(set)
    report_rows = await session.execute(
        _bounded_by_project(
            select(ReportExport.id).where(
                ReportExport.user_id == actor_id,
                ReportExport.project_id.in_(by_project),
            ),
            ReportExport,
        ).with_only_columns(ReportExport.project_id, ReportExport.run_ids)
    )
    for project_id, run_ids in report_rows.all():
        reported[project_id].update(run_ids)

    result = {}
    for project_id in project_ids:
        progress = {}
        rows = by_project[project_id]
        roles = await project_run_lineage(session, actor_id, project_id, [run for _, run in rows])
        for artifact, run in rows:
            targets = await to_thread(_model_targets, artifact)
            links = roles.get(run.id)
            evaluated = set(links.held_out_run_ids if links else [])
            development = links.development_run_id if links and links.is_held_out_evaluation else run.id
            if links and links.is_held_out_evaluation:
                evaluated.add(run.id)
            applied = applications[project_id].get(artifact.artifact_uid, set())
            known = {run.id} | evaluated | applied | ({development} if development else set())
            for name, units in targets:
                target = progress.setdefault((name, units), TargetProgress(target=name, units=units))
                target.development |= development is not None
                target.held_out |= bool(evaluated)
                target.applied |= bool(applied)
                target.reported |= bool(reported[project_id] & known)
        names = {name for name, _ in progress}
        for name in await to_thread(_chosen_targets, experiments[project_id]):
            if name not in names:
                progress[(name, None)] = TargetProgress(target=name)
        result[project_id] = sorted(progress.values(), key=lambda row: (row.target.casefold(), row.units or ""))
    return result
