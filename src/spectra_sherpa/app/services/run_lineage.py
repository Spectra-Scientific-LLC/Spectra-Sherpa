"""Read saved lifecycle links without inferring relationships from names or scores."""

from collections.abc import Awaitable, Callable, Sequence

from sqlalchemy import Select, false, select
from sqlalchemy.ext.asyncio import AsyncSession

from spectra_sherpa.app.models.execution_run import ExecutionRun
from spectra_sherpa.app.models.model_artifact import ModelArtifact
from spectra_sherpa.app.schemas.execution_runs import RunLineage

HostedLinks = Callable[[AsyncSession, int, int, set[int]], Awaitable[Sequence[tuple[int | None, int]]]]
HostedEvaluationIds = Callable[[int, int], Select[tuple[int]]]
_hosted_links: HostedLinks | None = None
_hosted_evaluations: HostedEvaluationIds | None = None


def set_hosted_run_lineage(provider: HostedLinks | None, evaluation_ids: HostedEvaluationIds | None = None) -> None:
    global _hosted_links, _hosted_evaluations
    _hosted_links = provider
    _hosted_evaluations = evaluation_ids


def held_out_evaluation_ids(actor_id: int, project_id: int) -> Select[tuple[int]]:
    if _hosted_evaluations:
        return _hosted_evaluations(actor_id, project_id)
    return select(ExecutionRun.id).where(false())


async def project_run_lineage(
    session: AsyncSession, actor_id: int, project_id: int, runs: Sequence[ExecutionRun]
) -> dict[int, RunLineage]:
    run_ids = {run.id for run in runs}
    if project_id is None or not run_ids:
        return {}

    applications = {
        run.id: {uid for uid in run.succeeded_artifact_uids or () if uid}
        for run in runs
        if run.run_kind == "batch_inference" and run.status == "completed"
    }
    artifact_uids = set().union(*applications.values())
    lineage: dict[int, RunLineage] = {}
    if artifact_uids:
        sources = dict(
            (
                await session.execute(
                    select(ModelArtifact.artifact_uid, ModelArtifact.source_run_id)
                    .join(ExecutionRun, ExecutionRun.id == ModelArtifact.source_run_id)
                    .where(
                        ModelArtifact.artifact_uid.in_(artifact_uids),
                        ModelArtifact.user_id == actor_id,
                        ModelArtifact.project_id == project_id,
                        ExecutionRun.user_id == actor_id,
                        ExecutionRun.project_id == project_id,
                        ExecutionRun.status == "completed",
                    )
                )
            )
            .tuples()
            .all()
        )
        for run_id, uids in applications.items():
            parents = {sources.get(uid) for uid in uids}
            if len(parents) == 1:
                parent_id = parents.pop()
                if parent_id is not None and parent_id < run_id:
                    lineage[run_id] = RunLineage(application_of_run_id=parent_id)

    if _hosted_links:
        for development_id, evaluation_id in await _hosted_links(session, actor_id, project_id, run_ids):
            if evaluation_id in run_ids:
                lineage[evaluation_id] = RunLineage(
                    is_held_out_evaluation=True,
                    development_run_id=development_id,
                )
            if development_id in run_ids:
                lineage.setdefault(development_id, RunLineage()).held_out_run_ids.append(evaluation_id)
    for links in lineage.values():
        links.held_out_run_ids = sorted(set(links.held_out_run_ids))
    return lineage
