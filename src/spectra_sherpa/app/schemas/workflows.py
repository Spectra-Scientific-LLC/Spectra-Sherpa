"""
Pydantic schemas for workflow API requests/responses.
"""

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

from spectra_sherpa.app.lib.workflow_purpose import ANALYSIS_WORKFLOW, WorkflowPurpose
from spectra_sherpa.app.schemas.retained_workflow import RetainedWorkflowInspection
from spectra_sherpa.core.node_identity import canonical_node_type, canonicalize_serialized_workflow
from spectra_sherpa.core.pack_requirements import PackGraphBinding
from spectra_sherpa.core.target_authority import TargetAuthority


# Node schemas
class WorkflowNodeBase(BaseModel):
    """Base schema for workflow nodes."""

    node_id: str = Field(..., description="Unique node ID within workflow")
    node_type: str = Field(..., description="Node type (e.g., 'model.pca')")
    label: str | None = Field(None, description="Custom node label")
    parameters: dict[str, Any] = Field(default_factory=dict, description="Node parameters")
    annotation: str | None = Field(None, description="Markdown annotation/comment for node")
    position_x: float | None = Field(None, description="Canvas X coordinate")
    position_y: float | None = Field(None, description="Canvas Y coordinate")

    @field_validator("node_type", mode="before")
    @classmethod
    def resolve_serialized_node_type(cls, value: object) -> object:
        return canonical_node_type(value) if isinstance(value, str) else value


class WorkflowNodeCreate(WorkflowNodeBase):
    """Schema for creating a workflow node."""

    pass


class WorkflowNodeOut(WorkflowNodeBase):
    """Schema for workflow node response."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    workflow_id: int
    execution_order: int | None
    status: str
    created_at: datetime
    updated_at: datetime


# Edge schemas
class WorkflowEdgeBase(BaseModel):
    """Base schema for workflow edges."""

    from_node_id: str = Field(..., description="Source node ID")
    to_node_id: str = Field(..., description="Target node ID")
    from_output: str = Field(default="default", description="Output port name")
    to_input: str = Field(default="default", description="Input port name")


class WorkflowEdgeCreate(WorkflowEdgeBase):
    """Schema for creating a workflow edge."""

    pass


class WorkflowEdgeOut(WorkflowEdgeBase):
    """Schema for workflow edge response."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    workflow_id: int
    created_at: datetime


# Workflow tag schemas (defined before workflows to avoid forward reference)
class WorkflowTagBase(BaseModel):
    """Base schema for workflow tags."""

    name: str = Field(..., min_length=1, max_length=100)
    color: str | None = Field(None, description="Hex color code (e.g., #FF5733)")


class WorkflowTagCreate(WorkflowTagBase):
    """Schema for creating a workflow tag."""

    pass


class WorkflowTagUpdate(BaseModel):
    """Schema for updating a workflow tag."""

    name: str | None = Field(None, min_length=1, max_length=100)
    color: str | None = Field(None)


class WorkflowTagOut(WorkflowTagBase):
    """Schema for workflow tag response."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    created_at: datetime


# Workflow folder schemas (defined before workflows to avoid forward reference)
class WorkflowFolderBase(BaseModel):
    """Base schema for workflow folders."""

    name: str = Field(..., min_length=1, max_length=255)
    parent_id: int | None = Field(None, description="Parent folder ID for nesting")


class WorkflowFolderCreate(WorkflowFolderBase):
    """Schema for creating a workflow folder."""

    pass


class WorkflowFolderUpdate(BaseModel):
    """Schema for updating a workflow folder."""

    name: str | None = Field(None, min_length=1, max_length=255)
    parent_id: int | None = Field(None)


class WorkflowFolderOut(WorkflowFolderBase):
    """Schema for workflow folder response."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    created_at: datetime
    updated_at: datetime


# Workflow schemas
class WorkflowBase(BaseModel):
    """Base schema for workflows."""

    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = Field(None)
    status: str = Field(default="draft", description="draft, active, or archived")
    purpose: WorkflowPurpose = Field(
        default=ANALYSIS_WORKFLOW,
        description="Closed execution purpose: analysis or managed_candidate_authority",
    )
    canvas_state: dict[str, Any] | None = Field(None, description="UI state (zoom, pan, etc.)")
    notes: str | None = Field(None, description="Markdown notes/documentation for workflow")
    technique: str | None = Field(
        None, max_length=50, description="Spectral technique (e.g. FTIR, Raman, NMR, UV-Vis, NIR)"
    )
    sample_type: str | None = Field(
        None, max_length=100, description="Sample type (e.g. polymer blend, pharmaceutical tablet, wine)"
    )


class WorkflowCreate(WorkflowBase):
    """Schema for creating a workflow."""

    nodes: list[WorkflowNodeCreate] = Field(default_factory=list)
    edges: list[WorkflowEdgeCreate] = Field(default_factory=list)
    project_id: int | None = Field(None, description="Project that owns this workflow sheet")
    tab_color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$", description="Hex color for sheet tab")
    color_source: str | None = Field(None, description="Sheet color rule: blank, ai, data, or manual")
    primary_data_source_id: int | None = Field(None, description="Primary project data source for this workflow")


class SavedPCRRequest(BaseModel):
    """Bind the one permitted method change to the selected saved definition."""

    model_config = ConfigDict(extra="forbid", strict=True)
    project_id: int = Field(gt=0)
    run_id: int = Field(gt=0)
    model_node_id: str = Field(min_length=1, max_length=255)
    definition_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class PLSVariantRequest(SavedPCRRequest):
    method: Literal["manual_pls"]


class PersonalPCRRequest(SavedPCRRequest):
    """A new dataset and explicit independent holdout for an unfitted PCR sheet."""

    name: str = Field(min_length=1, max_length=255, pattern=r"\S")
    experiment_id: int = Field(gt=0)
    file_id: int = Field(gt=0)
    target_authority: TargetAuthority
    dataset_view_id: int | None = Field(None, gt=0)
    dataset_view_sha256: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")
    split_method: Literal["random"]
    test_size: float = Field(ge=0.01, le=0.99)
    random_seed: int = Field(ge=0, le=4294967295)

    @model_validator(mode="after")
    def require_view_identity(self) -> "PersonalPCRRequest":
        if (self.dataset_view_id is None) != (self.dataset_view_sha256 is None):
            raise ValueError("Provide the saved dataset ID and digest together.")
        return self


class WorkflowUpdate(BaseModel):
    """Schema for updating a workflow."""

    name: str | None = Field(None, min_length=1, max_length=255)
    description: str | None = Field(None)
    status: str | None = Field(None)
    canvas_state: dict[str, Any] | None = Field(None)
    notes: str | None = Field(None, description="Markdown notes/documentation for workflow")
    technique: str | None = Field(None, max_length=50)
    sample_type: str | None = Field(None, max_length=100)
    folder_id: int | None = Field(None, description="Folder ID to organize workflow")
    tab_color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$", description="Hex color for sheet tab")
    tab_color_override: str | None = Field(
        None, pattern=r"^#[0-9a-fA-F]{6}$", description="Manual sheet tab color override"
    )
    color_source: str | None = Field(None, description="Sheet color rule: blank, ai, data, or manual")
    primary_data_source_id: int | None = Field(None, description="Primary project data source for this workflow")
    create_version: bool = Field(True, description="Whether to create a version snapshot on save")
    nodes: list[WorkflowNodeCreate] | None = Field(None)
    edges: list[WorkflowEdgeCreate] | None = Field(None)
    tag_ids: list[int] | None = Field(None, description="Tag IDs to apply to workflow")
    change_description: str | None = Field(None, description="Optional description of changes for version history")


class WorkflowDataSourcesUpdate(BaseModel):
    """Schema for explicitly associating project data sources with a workflow."""

    data_source_ids: list[int] = Field(default_factory=list, description="Project data sources used by this workflow")
    primary_data_source_id: int | None = Field(None, description="Primary data source for sheet color/context")


class WorkflowPrimaryDataSourceUpdate(BaseModel):
    """Schema for changing the primary project data source for a workflow."""

    primary_data_source_id: int | None = Field(None, description="Primary project data source, or null for none")


class WorkflowTabColorUpdate(BaseModel):
    """Schema for setting or clearing a manual workflow tab color override."""

    tab_color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$", description="Manual hex color override")


class WorkflowSummary(WorkflowBase):
    """Schema for workflow list response."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    project_id: int | None = Field(None, description="Project owning this workflow")
    folder_id: int | None
    tab_color: str | None = Field(None, description="Hex color for sheet tab")
    tab_color_override: str | None = Field(None, description="Manual sheet tab color override")
    color_source: str = Field("blank", description="Sheet color rule: blank, ai, data, or manual")
    primary_data_source_id: int | None = Field(None, description="Primary project data source")
    primary_data_source_name: str | None = Field(None, description="Human-readable primary data identity")
    data_origin: Literal["current", "example"] | None = Field(
        None, description="Whether this sheet uses current project data or a bundled example"
    )
    data_source_ids: list[int] = Field(default_factory=list, description="All data sources used by this workflow")
    advisor_channel_id: int | None = Field(None, description="Sheet-scoped Sherpa Advisor channel")
    created_from_template_name: str | None = Field(None, description="Template provenance display name")
    created_from_template_version: str | None = Field(None, description="Template provenance version")
    created_from_workflow_id: int | None = Field(None, description="ID of the workflow this was generated from")
    fold_validation_plan: dict | None = Field(
        None, description="Campaign cross-validation scope this sheet's evaluator is scored with, if any"
    )
    sheet_order: int = Field(0, description="Position in workbook tab order")
    created_at: datetime
    updated_at: datetime
    last_executed_at: datetime | None
    integrity_hash: str | None = Field(None, description="SHA-256 integrity hash of workflow definition")
    node_count: int = Field(0, description="Number of nodes in workflow")
    edge_count: int = Field(0, description="Number of edges in workflow")
    tags: list[WorkflowTagOut] = Field(default_factory=list, description="Tags applied to workflow")
    folder: WorkflowFolderOut | None = Field(None, description="Folder containing workflow")

    @field_validator("created_at", "updated_at", "last_executed_at")
    @classmethod
    def explicit_timestamp_zone(cls, value: datetime | None) -> datetime | None:
        # SQLite drops timezone information from UTC database timestamps.
        # Emit an explicit offset so browsers cannot reinterpret UTC as local time.
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value


class WorkflowDetail(WorkflowSummary):
    """Schema for detailed workflow response."""

    pack_binding: PackGraphBinding | None = None
    retained_inspection: RetainedWorkflowInspection | None = None

    @field_validator("pack_binding", mode="before")
    @classmethod
    def parse_retained_pack_binding(cls, value):
        if value is None or isinstance(value, PackGraphBinding):
            return value
        import json

        from spectra_sherpa.core.pack_requirements import parse_pack_graph_binding

        return parse_pack_graph_binding(
            json.dumps(value, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        )

    proposal_receipt: dict[str, Any] | None = None

    @computed_field
    @property
    def warnings(self) -> list[str]:
        """Expose retained upgrade notices through the canvas warning surface."""
        marker = "[Classifier validation migration l1m3n5o7p159]"
        if self.notes and marker in self.notes:
            return [self.notes.split(marker, 1)[1].strip()]
        return []

    nodes: list[WorkflowNodeOut] = Field(default_factory=list)
    edges: list[WorkflowEdgeOut] = Field(default_factory=list)


# Validation schemas
class WorkflowValidationIssue(BaseModel):
    """A single validation issue."""

    level: Literal["error", "warning"] = Field(..., description="'error' or 'warning'")
    code: str | None = Field(None, description="Stable machine-readable validation code when available")
    node_id: str | None = Field(None, description="Node ID (null for graph-level)")
    port: str | None = Field(None, description="Port name if applicable")
    message: str = Field(..., description="Human-readable description")


class WorkflowPreflightEdge(BaseModel):
    """Authoritative semantic compatibility result for one graph edge."""

    from_node_id: str
    from_output: str
    to_node_id: str
    to_input: str
    status: Literal["typed_valid", "invalid"] = Field(
        ...,
        description="One of typed_valid or invalid",
    )
    reason: str | None = None


class WorkflowValidationResponse(BaseModel):
    """Response from workflow validation endpoint."""

    workflow_id: int = Field(..., description="Persisted workflow evaluated by this report")
    is_valid: bool = Field(..., description="True if no errors (warnings OK)")
    issues: list[WorkflowValidationIssue] = Field(default_factory=list, description="Validation issues")
    semantic_edges: list[WorkflowPreflightEdge] = Field(
        default_factory=list,
        description="Backend-authoritative semantic compatibility for every saved edge",
    )
    error_count: int = Field(0, description="Number of errors")
    warning_count: int = Field(0, description="Number of warnings")


# Execution schemas
class ExpectedWorkflowDefinition(BaseModel):
    """Request-bound saved graph, excluding cosmetic state from its comparison."""

    nodes: list[WorkflowNodeCreate]
    edges: list[WorkflowEdgeCreate]


class WorkflowExecuteRequest(BaseModel):
    """Schema for workflow execution request."""

    expected_definition: ExpectedWorkflowDefinition | None = Field(
        None, description="Refuse execution if the persisted graph differs from this caller snapshot."
    )
    initial_data: dict[str, Any] | None = Field(None, description="Initial data for source nodes (node_id -> data)")
    node_id: str | None = Field(None, description="Execute specific node only")


class CanonicalProjectSourceBindingRequest(BaseModel):
    """The one local data binding for an imported canonical application path."""

    experiment_id: int = Field(..., ge=1, description="Owned experiment in the imported project")
    file_id: int = Field(..., ge=1, description="Owned file from that experiment")
    stage: Literal["raw", "preprocessed", "synthetic"] = Field(
        "raw", description="Persisted experiment-file stage to apply"
    )
    asset_id: str | None = Field(
        None,
        min_length=1,
        max_length=255,
        description="Exact scientific asset identity for a multi-asset source",
    )


class WorkflowExecuteResponse(BaseModel):
    """Schema for workflow execution response."""

    workflow_id: int
    run_id: int | None = Field(None, description="Auto-persisted execution run id, when persistence succeeded")
    params_snapshot: dict[str, dict[str, Any]] = Field(
        default_factory=dict, description="Recorded effective execution parameters"
    )
    status: str = Field(..., description="Execution status")
    results: dict[str, Any] = Field(default_factory=dict, description="Node results (node_id -> result)")
    result_descriptors: dict[str, dict[str, Any]] = Field(
        default_factory=dict,
        description="Canonical scientific value descriptions (node_id -> output port -> descriptor)",
    )
    result_presentations: dict[str, dict[str, Any]] = Field(
        default_factory=dict,
        description="Execution-bound scientific presentation records (node_id -> presentation authority)",
    )
    diagnostics: dict[str, dict[str, Any]] = Field(
        default_factory=dict, description="Per-node diagnostic measurements (node_id -> metrics)"
    )
    node_statuses: dict[str, str] = Field(default_factory=dict, description="Individual node statuses")
    executed_at: datetime
    error: str | None = Field(None, description="Error message if execution failed")
    integrity_hash: str | None = Field(None, description="SHA-256 integrity hash of executed workflow")
    results_truncated: bool = Field(
        False,
        description="True when replayed results are the compact run-history summary rather than the live payload",
    )
    diagnostics_truncated: bool = Field(
        False,
        description="True when replayed diagnostics are the compact run-history summary rather than the live payload",
    )


class WorkflowPythonExportResponse(BaseModel):
    """Schema for workflow Python export response."""

    workflow_id: int
    workflow_name: str
    python_code: str
    filename: str
    saved_path: str
    export_mode: Literal["canonical_dag"] = "canonical_dag"


# Node library schemas
class NodeParameterInfo(BaseModel):
    """Schema for node parameter metadata."""

    name: str
    label: str
    param_type: str
    default: Any | None
    min_value: float | None = None
    max_value: float | None = None
    max_value_reason: str | None = None
    step: float | None = None
    options: list[str] | list[dict[str, Any]] | None = None  # Supports both string lists and {label, value} dicts
    description: str | None = None
    required: bool = False
    category: str | None = "basic"  # "basic", "advanced", or "internal" - controls Inspector display
    visible_when: dict[str, list[str]] | None = None  # Conditional visibility rules


class NodePortInfo(BaseModel):
    """Schema for node port metadata (input/output connectors)."""

    name: str = Field(..., description="Port identifier (e.g., 'X_train', 'y_class')")
    type_ref: str = Field(..., description="Type registry URI (e.g., 'spectrasherpa://types/SpectralDataset/1.0')")
    required: bool = Field(True, description="Whether this port must be connected")
    label: str = Field(..., description="Display label for UI")
    description: str | None = Field(None, description="Port description")
    variadic: bool = Field(False, description="True if port accepts multiple edges (list input)")
    accepted_data_roles: list[str] | None = Field(
        None,
        description="Accepted dataset roles for this port, e.g. X_spectra or X_features",
    )


class NodeExecutionContractInfo(BaseModel):
    """The exact immutable contract registered for a node."""

    digest: str
    payload: dict[str, Any]


class NodePresentationContractInfo(BaseModel):
    """Renderer-neutral presentation identity supplied by the node registry."""

    digest: str
    payload: dict[str, Any]


class NodeDependencyReadinessInfo(BaseModel):
    """Safe dependency state and exact remediation displayed before Run."""

    ready: bool
    blockers: list[str] = Field(default_factory=list)
    remediation: list[str] = Field(default_factory=list)


class NodeCatalogClassificationInfo(BaseModel):
    """Registry-derived scientist-facing catalog classification."""

    contract_status: str
    runtime_family: str
    lifecycle_kind: str
    typed_port_status: str
    managed_optimization_eligible: bool
    reason: str


class NodeManagedOptimizationProfileInfo(BaseModel):
    """Exact relationship between one node and the managed profile."""

    profile_id: str
    profile_version: str
    profile_digest: str
    eligible: bool
    reason: str


class NodeMetadataInfo(BaseModel):
    """Schema for node metadata."""

    node_type: str
    category: str
    label: str
    description: str
    parameters: list[NodeParameterInfo]
    input_types: list[str]  # Legacy - for backwards compatibility
    output_type: str  # Legacy - for backwards compatibility
    input_ports: list[NodePortInfo] | None = Field(None, description="Named input ports")
    output_ports: list[NodePortInfo] | None = Field(None, description="Named output ports")
    diagnostics: list[str] = Field(
        default_factory=list,
        description="Diagnostic metric keys emitted by this node at execution time",
    )
    help_url: str | None = Field(None, description="Link to external documentation")
    execution_contract: NodeExecutionContractInfo | None = None
    presentation_contract: NodePresentationContractInfo | None = None
    dependency_readiness: NodeDependencyReadinessInfo
    requires_scp: bool = Field(
        ...,
        description="Derived from the canonical execution contract; never independent mutable metadata",
    )
    catalog_classification: NodeCatalogClassificationInfo
    managed_optimization_profile: NodeManagedOptimizationProfileInfo


class NodeLibraryResponse(BaseModel):
    """Schema for node library response."""

    nodes: list[NodeMetadataInfo] = Field(..., description="Available node types")
    total: int = Field(..., description="Total number of nodes")
    version: str = Field(default="1.0.0", description="Backend API version for cache invalidation")
    contract_schema_version: str = Field(..., description="Node-library contract wire version")
    registry_digest: str = Field(..., description="Canonical digest of the live node contract census")
    cache_identity: str = Field(..., description="Contract-sensitive frontend cache identity")


# Trial execution schemas (for DetailView independent execution)
class TrialNodeDefinition(BaseModel):
    """Schema for a node in trial execution."""

    node_id: str = Field(..., description="Unique node ID")
    node_type: str = Field(..., description="Node type (e.g., 'model.pca')")
    parameters: dict[str, Any] = Field(default_factory=dict, description="Node parameters")

    @field_validator("node_type", mode="before")
    @classmethod
    def resolve_serialized_node_type(cls, value: object) -> object:
        return canonical_node_type(value) if isinstance(value, str) else value


class TrialEdgeDefinition(BaseModel):
    """Schema for an edge in trial execution."""

    from_node_id: str = Field(..., description="Source node ID")
    to_node_id: str = Field(..., description="Target node ID")
    from_output: str = Field(default="default", description="Output port name")
    to_input: str = Field(default="default", description="Input port name")


class TrialExecuteRequest(BaseModel):
    """
    Schema for trial execution request.

    Trial execution runs a node with trial parameters without persisting
    anything to the database. Used by DetailView for "Run Trial" functionality.
    """

    target_node_id: str = Field(..., description="The node to execute (with trial params)")
    trial_params: dict[str, Any] = Field(..., description="Trial parameters for target node")
    nodes: list[TrialNodeDefinition] = Field(..., description="All workflow nodes")
    edges: list[TrialEdgeDefinition] = Field(default_factory=list, description="Workflow edges")
    initial_data: dict[str, Any] | None = Field(None, description="Initial data for source nodes (node_id -> data)")
    project_id: int | None = Field(None, description="Project scope for experiment-backed trial data")
    workflow_id: int | None = Field(None, gt=0, description="Saved workflow open in the editor, if any")


class TrialExecuteResponse(BaseModel):
    """Schema for trial execution response."""

    target_node_id: str
    status: str = Field(..., description="Execution status: completed or error")
    result: dict[str, Any] | None = Field(None, description="Execution result for target node")
    result_descriptor: dict[str, Any] | None = Field(
        None,
        description="Canonical scientific value descriptions for the target node's output ports",
    )
    result_presentation: dict[str, Any] | None = Field(
        None,
        description="Execution-bound presentation authority for the target node",
    )
    diagnostics: dict[str, Any] = Field(default_factory=dict, description="Execution diagnostics of the target node")
    error: str | None = Field(None, description="Error message if execution failed")


# Sheet tabs / workbook schemas
class ReorderSheetsRequest(BaseModel):
    """Schema for reordering sheets within a workbook (project)."""

    ordered_ids: list[int] = Field(..., min_length=1, description="Workflow IDs in new tab order")


# Workflow version history schemas
class WorkflowVersionSummary(BaseModel):
    """Schema for workflow version list item."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    workflow_id: int
    version_number: int
    created_at: datetime
    created_by: int
    change_description: str | None


class WorkflowVersionDetail(WorkflowVersionSummary):
    """Schema for detailed workflow version with full snapshot."""

    snapshot: dict[str, Any] = Field(..., description="Complete workflow state snapshot")

    @field_validator("snapshot", mode="before")
    @classmethod
    def resolve_snapshot_node_types(cls, value: object) -> object:
        return canonicalize_serialized_workflow(value)


class WorkflowVersionListResponse(BaseModel):
    """Schema for list of workflow versions."""

    versions: list[WorkflowVersionSummary] = Field(..., description="Version history")
    total: int = Field(..., description="Total number of versions")


# Agentic Workflow Generation schemas
class Position(BaseModel):
    x: float
    y: float


class WorkflowDagSpecNode(BaseModel):
    id: str
    type: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    position: Position | None = None

    @field_validator("type", mode="before")
    @classmethod
    def resolve_serialized_node_type(cls, value: object) -> object:
        return canonical_node_type(value) if isinstance(value, str) else value


class WorkflowDagSpecEdge(BaseModel):
    source: str  # node id
    target: str
    from_output: str = "default"
    to_input: str = "default"


class WorkflowDagSpec(BaseModel):
    nodes: list[WorkflowDagSpecNode]
    edges: list[WorkflowDagSpecEdge]


class AIForkRequest(BaseModel):
    expected_source_bindings: dict[str, str] | None = None
    expected_parent_definition_hash: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")
    dag_spec: WorkflowDagSpec
    new_conversation_id: str
    suggested_name: str | None = None
    sheet_name: str | None = None


class AIForkResponse(BaseModel):
    new_workflow_id: int
    new_channel_id: int
