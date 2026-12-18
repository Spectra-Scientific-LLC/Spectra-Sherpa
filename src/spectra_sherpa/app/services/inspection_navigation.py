"""Version 1 of the local read-only navigation contract.

References describe evidence within one authenticated Workbench. They are
never authorization. Readers must join the recorded IDs under a live grant.
"""

from typing import Annotated, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

RecordId = Annotated[int, Field(gt=0, le=2**53 - 1)]
Label = Annotated[str, Field(max_length=255)]
NodeId = Annotated[str, Field(min_length=1, max_length=255)]
ARTIFACT_UID_PATTERN = r"^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$"
ArtifactUid = Annotated[str, Field(pattern=ARTIFACT_UID_PATTERN, max_length=36)]
PAGE_SIZE = 25


class Reference(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    project_id: RecordId


class WorkflowRef(Reference):
    workflow_id: RecordId


class RevisionRef(WorkflowRef):
    workflow_version_id: RecordId


class RunRef(Reference):
    run_id: RecordId


class NodeRef(RunRef):
    """Node names repeat across graphs. The retained run anchors the node."""

    node_id: NodeId


class ModelRef(Reference):
    artifact_uid: ArtifactUid


class ProjectSummary(Reference):
    name: Label


class WorkflowSummary(WorkflowRef):
    name: Label
    sheet_order: int
    # Never substitute the latest executed revision for an unsaved graph.
    revision: RevisionRef | None

    @model_validator(mode="after")
    def check_revision(self) -> "WorkflowSummary":
        if self.revision is not None and (
            self.project_id != self.revision.project_id or self.workflow_id != self.revision.workflow_id
        ):
            raise ValueError("Revision does not belong to this sheet")
        return self


class ModelSummary(ModelRef):
    name: Label
    # Missing historical links stay missing. These fields do not imply qualification.
    training: NodeRef | None
    workflow: WorkflowRef | None
    revision: RevisionRef | None

    @model_validator(mode="after")
    def check_lineage(self) -> "ModelSummary":
        for link in (self.training, self.workflow, self.revision):
            if link is not None and link.project_id != self.project_id:
                raise ValueError("Cross-project model link")
        if self.revision and (not self.workflow or self.revision.workflow_id != self.workflow.workflow_id):
            raise ValueError("Model revision needs its matching sheet")
        return self


Item = TypeVar("Item", ProjectSummary, WorkflowSummary, ModelSummary)


class NavigationPage(BaseModel, Generic[Item]):
    """Live discovery only. The bridge also enforces the encoded response limit."""

    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal["sherpa-navigation/1"]
    items: list[Item] = Field(max_length=PAGE_SIZE)
    next_offset: RecordId | None
