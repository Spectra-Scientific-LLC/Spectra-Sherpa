"""Admission for existing retained-run facts, without private interpretation."""

from sqlalchemy import select

from spectra_sherpa.app.models.data_egress import DataType
from spectra_sherpa.app.models.execution_run import ExecutionRun
from spectra_sherpa.app.models.workflow import Workflow
from spectra_sherpa.app.services.inspection_readers import authorize_policy
from spectra_sherpa.app.services.tools.builtin.runs import RunArguments, RunListArguments, get_run, list_runs


async def authorize_run_reader(session, identity, arguments, result=None):
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    if not identity.retained_results:
        raise InspectionRefused("retained_result_consent_required")
    user = await authorize_policy(session, identity, [DataType.METADATA, DataType.WORKFLOWS, DataType.MODELS])
    if result is None:
        if isinstance(arguments, RunArguments):
            run = await session.scalar(
                select(ExecutionRun.id).where(
                    ExecutionRun.id == arguments.run_id,
                    ExecutionRun.user_id == identity.actor_id,
                    ExecutionRun.project_id == identity.project_id,
                )
            )
            if run is None:
                raise InspectionRefused("object_unavailable")
        return user

    if isinstance(arguments, RunListArguments) and arguments.workflow_id is not None:
        if result["runs"] or identity.routed:
            from spectra_sherpa.app.services.inspection_workbook import workbook_query

            sheet = await session.scalar(
                workbook_query(identity.actor_id, identity.project_id).where(Workflow.id == arguments.workflow_id)
            )
            if sheet is None:
                raise InspectionRefused("object_unavailable")

    # Re-read the bounded projection, including the lookahead that decides next_offset.
    # Checking returned IDs alone misses renamed records and changes outside the page.
    try:
        current = await _navigation(session, user, identity.project_id, arguments)
    except (ValueError, TypeError) as exc:
        raise InspectionRefused("object_unavailable") from exc
    if current != result:
        raise InspectionRefused("object_unavailable")
    return user


async def _navigation(session, user, project_id, arguments):
    context = dict(session=session, user=user, project_id=project_id)
    if isinstance(arguments, RunArguments):
        return await get_run(arguments.run_id, **context)
    return await list_runs(arguments.offset, arguments.limit, workflow_id=arguments.workflow_id, **context)


async def read_run_facts(sessions, identity, arguments):
    async with sessions() as session:
        user = await authorize_run_reader(session, identity, arguments)
        return await _navigation(session, user, identity.project_id, arguments)
