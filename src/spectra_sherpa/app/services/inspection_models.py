"""Bounded, project-local saved model metadata. Never fit or apply a model."""

import asyncio
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Load

from spectra_sherpa.app.models.data_egress import DataType
from spectra_sherpa.app.models.dataset_view import DatasetView
from spectra_sherpa.app.models.execution_run import ExecutionRun
from spectra_sherpa.app.models.experiment import Experiment
from spectra_sherpa.app.models.model_artifact import ModelArtifact
from spectra_sherpa.app.models.saved_model_qualification import SavedModelQualificationRecord
from spectra_sherpa.app.models.workflow import Workflow
from spectra_sherpa.app.models.workflow_version import WorkflowVersion
from spectra_sherpa.app.services.inspection_navigation import (
    ARTIFACT_UID_PATTERN,
    PAGE_SIZE,
    ArtifactUid,
    Label,
    ModelSummary,
    NavigationPage,
    NodeRef,
    RecordId,
    RevisionRef,
    WorkflowRef,
)
from spectra_sherpa.app.services.inspection_readers import authorize_policy
from spectra_sherpa.app.services.inspection_workbook import workbook_query
from spectra_sherpa.app.services.model_store import verified_model_manifest
from spectra_sherpa.app.services.saved_model_overview import _response_identity, verified_run_definition


class ModelListArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    workflow_id: RecordId | None = None
    run_id: RecordId | None = None
    offset: int = Field(default=0, ge=0, le=2**31 - 1)
    limit: int = Field(default=10, ge=1, le=PAGE_SIZE)


class ModelArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    artifact_uid: ArtifactUid


class Response(BaseModel):
    name: Label
    unit: Label | None


class ModelDetail(ModelSummary):
    model_type: Label
    storage_verified: bool
    responses: list[Response] | None = Field(max_length=32)
    latest_qualification_event: Literal["assessment", "decision"] | None = Field(
        description="Historical event only. This does not establish current qualification or permission to apply."
    )


def _summary(model, run, version):
    project = model.project_id
    sheet = WorkflowRef(project_id=project, workflow_id=model.workflow_id) if model.workflow_id else None
    training = revision = None
    if run is not None and sheet and model.node_id and model.artifact_uid in (run.produced_artifact_uids or []):
        output = (run.results_summary or {}).get(model.node_id)
        if isinstance(output, dict) and output.get("model_id") == model.artifact_uid:
            training = NodeRef(project_id=project, run_id=run.id, node_id=model.node_id)
            # A saved sheet can reuse a training node ID across different graphs.
            definition = verified_run_definition(version.snapshot, run.integrity_hash) if version is not None else None
            if definition and sum(n["node_id"] == model.node_id for n in definition["nodes"]) == 1:
                revision = RevisionRef(**sheet.model_dump(), workflow_version_id=version.id)
    return ModelSummary(
        project_id=project,
        artifact_uid=model.artifact_uid,
        name=model.display_name or model.name,
        workflow=sheet,
        training=training,
        revision=revision,
    )


async def _detail(session, model, summary):
    verified = False
    responses = event = None
    try:
        manifest = await asyncio.to_thread(verified_model_manifest, model)
        verified = all(manifest.get(k) == getattr(model, k) for k in ("artifact_uid", "node_id", "model_type"))
    except (OSError, RuntimeError, ValueError):
        pass
    if verified:
        names, units = _response_identity(manifest, {})
        if names and len(names) <= 32 and all(len(v) <= 255 for v in names + units if v is not None):
            responses = [Response(name=name, unit=unit) for name, unit in zip(names, units, strict=True)]
        record = SavedModelQualificationRecord
        event = await session.scalar(
            select(record.kind)
            .join(DatasetView, DatasetView.id == record.validation_view_id)
            .where(
                DatasetView.project_id == model.project_id,
                DatasetView.deleted_at.is_(None),
                record.user_id == model.user_id,
                record.project_id == model.project_id,
                record.artifact_uid == model.artifact_uid,
                record.model_integrity_hash == model.integrity_hash,
                record.kind.in_(["assessment", "decision"]),
            )
            .order_by(record.id.desc())
            .limit(1)
        )
    return ModelDetail(
        **summary.model_dump(),
        model_type=model.model_type,
        storage_verified=verified,
        responses=responses,
        latest_qualification_event=event,
    ).model_dump(mode="json")


async def read_models(session, identity, arguments):
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    if not identity.project_summaries or not identity.retained_results:
        raise InspectionRefused("model_consent_required")
    await authorize_policy(session, identity, [DataType.METADATA, DataType.WORKFLOWS, DataType.MODELS])
    m, r, v = ModelArtifact, ExecutionRun, WorkflowVersion
    sheets = workbook_query(identity.actor_id, identity.project_id).with_only_columns(Workflow.id)
    query = (
        select(m, r, v)
        .options(
            Load(r).load_only(r.id, r.integrity_hash, r.produced_artifact_uids, r.results_summary),
            Load(v).load_only(v.id, v.snapshot),
        )
        .outerjoin(
            r,
            and_(
                r.id == m.source_run_id,
                r.user_id == m.user_id,
                r.project_id == m.project_id,
                r.workflow_id == m.workflow_id,
                r.workflow_version_id.is_not_distinct_from(m.workflow_version_id),
            ),
        )
        .outerjoin(v, and_(v.id == m.workflow_version_id, v.workflow_id == m.workflow_id))
        .where(
            m.user_id == identity.actor_id,
            m.project_id == identity.project_id,
            m.is_active.is_(True),
            m.artifact_uid.regexp_match(ARTIFACT_UID_PATTERN),
            or_(
                m.training_dataset_id.is_(None),
                m.training_dataset_id.in_(
                    select(Experiment.id).where(
                        Experiment.user_id == identity.actor_id, Experiment.project_id == identity.project_id
                    )
                ),
            ),
            or_(m.workflow_id.is_(None), m.workflow_id.in_(sheets)),
            or_(m.source_run_id.is_(None), r.id.is_not(None)),
            or_(m.workflow_version_id.is_(None), v.id.is_not(None)),
        )
    )
    if isinstance(arguments, ModelArguments):
        row = (await session.execute(query.where(m.artifact_uid == arguments.artifact_uid))).one_or_none()
        if row is None:
            raise InspectionRefused("object_unavailable")
        return await _detail(session, row[0], _summary(*row))
    query = query.options(
        Load(m).load_only(m.id, m.project_id, m.workflow_id, m.node_id, m.artifact_uid, m.display_name, m.name)
    )
    if arguments.workflow_id is not None:
        query = query.where(m.workflow_id == arguments.workflow_id)
    if arguments.run_id is not None:
        query = query.where(r.id == arguments.run_id)
    rows = (await session.execute(query.order_by(m.id).offset(arguments.offset).limit(arguments.limit + 1))).all()
    items = [_summary(*row) for row in rows]
    if arguments.run_id is not None and any(item.training is None for item in items):
        raise InspectionRefused("object_unavailable")
    return NavigationPage[ModelSummary](
        schema_version="sherpa-navigation/1",
        items=items[: arguments.limit],
        next_offset=arguments.offset + arguments.limit if len(items) > arguments.limit else None,
    ).model_dump(mode="json")


def register_model_catalog(registry):
    from spectra_sherpa.app.services.tools.schemas import ToolCategory, ToolDefinition

    for name, args, output, description in (
        (
            "list_models",
            ModelListArguments,
            NavigationPage[ModelSummary],
            "List saved models in this project, optionally by workflow_id or producing run_id. "
            "Names repeat. Use artifact_uid for inspect_model. Null links mean unavailable evidence.",
        ),
        (
            "inspect_model",
            ModelArguments,
            ModelDetail,
            "Read a saved model's retained origin and verified response metadata. "
            "A qualification event is historical only. Never infer approval, refit or apply.",
        ),
    ):
        registry.register(
            ToolDefinition(
                name=name,
                mcp_name=name,
                description=description,
                category=ToolCategory.workflow,
                requires_user=True,
                requires_session=True,
                version="1.0",
                mutation="read",
                distribution="oss",
                disclosure=["metadata"],
                parameters=args.model_json_schema(),
                output_schema=output.model_json_schema(),
            ),
            read_models,
        )
