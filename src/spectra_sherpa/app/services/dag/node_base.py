"""
Base classes for DAG workflow nodes.

Each node represents a single operation in a spectral analysis workflow.
Nodes can be connected to form directed acyclic graphs (DAGs).
"""

from __future__ import annotations

import hashlib
import inspect
import logging
import math
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Mapping, Optional, Type

from spectra_sherpa.core.execution_runtime import ExecutionRuntime
from spectra_sherpa.core.node_identity import canonical_node_type
from spectra_sherpa.core.pack_manifest import PackManifest

from .transport import reject_spectrochempy_transport

logger = logging.getLogger(__name__)


@dataclass
class NodeResult:
    """
    Structured result from node execution.

    Wraps node outputs with optional diagnostic measurements.
    Diagnostics are ephemeral — recomputed on every run, not saved
    with the workflow definition.
    """

    outputs: Dict[str, Any] = field(default_factory=dict)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def wrap(raw: Any) -> "NodeResult":
        """Wrap a legacy execute() return value into NodeResult.

        - Already a NodeResult → return as-is
        - dict with string keys → treat as named outputs
        - anything else → wrap as ``{"default": raw}``
        """
        if isinstance(raw, NodeResult):
            return raw
        if isinstance(raw, dict):
            return NodeResult(outputs=raw)
        return NodeResult(outputs={"default": raw})


@dataclass
class SalientFeature:
    """A single feature identified as important by an analysis node.

    Used by any node that selects, ranks, or detects notable variables —
    peak finding, SPA, CARS, VIP scores, PCA loadings, etc.
    """

    position: float  # Feature position (wavenumber, variable index, etc.)
    importance: float = 1.0  # 0-1 normalized or raw score
    label: str = ""  # Human-readable label (e.g., "consensus peak")


@dataclass
class SalientFeatures:
    """Generic contract for nodes that identify important features.

    Any node that produces a ranked or detected set of notable variables
    should emit a ``SalientFeatures`` instance (serialized via ``asdict``)
    under the ``"salient_features"`` key in its output dict.  The chat /
    LLM layer consumes this contract to provide chemistry-aware reasoning.
    """

    method: str  # "peak_finding", "spa", "cars", "vip", "pca_loadings"
    features: List[SalientFeature] = field(default_factory=list)
    x_units: str = "cm-1"
    x_title: str = ""
    n_total_variables: int = 0  # Total variables in original data
    selection_context: Dict[str, Any] = field(default_factory=dict)


class NodeStatus(str, Enum):
    """Node execution status."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    ERROR = "error"


@dataclass
class NodeParameter:
    """Definition of a node parameter."""

    name: str
    label: str
    param_type: str  # "number", "boolean", "select", "text", "string_list"
    default: Any = None
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    # A hard maximum changes the admitted scientific/computational domain.
    # Built-in nodes must publish the reason instead of presenting an
    # unexplained UI clamp as if it were an algorithmic fact.
    max_value_reason: Optional[str] = None
    step: Optional[float] = None
    options: Optional[List[str] | List[Dict[str, Any]]] = None
    description: Optional[str] = None
    required: bool = True
    category: Optional[str] = "basic"  # "basic", "advanced", or "internal" (not scientist-editable)
    # Conditional visibility: {param_name: [allowed_values]}
    # When set, this parameter is only shown when the controlling param has one of the listed values.
    # Example: visible_when={"method": ["whittaker"]} → only show when method is "whittaker"
    visible_when: Optional[Dict[str, List[str]]] = None
    # Static advisory hint rendered by the Inspector (e.g. info-icon tooltip).
    # Use for constraints that depend on runtime data and cannot be checked at
    # parameter-edit time (e.g. n_components <= min(n_samples, n_features)).
    hint: Optional[str] = None


@dataclass
class PortMetadata:
    """
    Definition of an input or output port for nodes.

    Each port declares a ``type_ref`` — a URI from the type registry
    (e.g. ``spectrasherpa://types/SpectralDataset/1.0``).  The registry
    resolves URIs and checks subtype / version compatibility at connection
    time.
    """

    name: str  # Port identifier (e.g., "X_train", "y_class", "model")
    type_ref: str  # "spectrasherpa://types/SpectralDataset/1.0"
    required: bool = True
    label: str = ""  # Display label (e.g., "Training Spectra")
    description: Optional[str] = None
    variadic: bool = False  # True = always receives a list, even for single edge
    accepted_data_roles: Optional[List[str]] = None  # e.g. ["X_spectra"], ["X_spectra", "X_features"]

    def __post_init__(self):
        """Set label to name if not provided."""
        if not self.label:
            self.label = self.name


@dataclass
class NodePolicy:
    """Per-node safety and automation metadata.

    Used by the advisor to decide which operations can be applied
    automatically vs. requiring human review.
    """

    safe_for_auto_apply: bool = False
    requires_human_review: bool = True
    data_egress_risk: str = "none"  # "none", "metadata", "full_data"
    offload_to_pool: bool = True
    # Closed worker capabilities are checked at the child-process boundary.
    # They are trusted application configuration, never workflow parameters.
    required_worker_capabilities: List[str] = field(default_factory=list)


def validate_explicit_node_policy(metadata: "NodeMetadata") -> list[str]:
    """Validate the closed safety policy required on every registered node."""

    policy = metadata.policy
    if policy is None:
        return [f"{metadata.node_type} must declare an explicit NodePolicy"]

    errors: list[str] = []
    for field_name in ("safe_for_auto_apply", "requires_human_review", "offload_to_pool"):
        if type(getattr(policy, field_name)) is not bool:
            errors.append(f"{metadata.node_type} policy {field_name} must be boolean")
    if policy.data_egress_risk not in {"none", "metadata", "full_data"}:
        errors.append(f"{metadata.node_type} policy uses unknown data_egress_risk {policy.data_egress_risk!r}")
    capabilities = policy.required_worker_capabilities
    capabilities_are_closed = isinstance(capabilities, list) and all(
        isinstance(capability, str) and capability for capability in capabilities
    )
    if not capabilities_are_closed:
        errors.append(f"{metadata.node_type} policy worker capabilities must be non-empty strings")
    elif len(set(capabilities)) != len(capabilities):
        errors.append(f"{metadata.node_type} policy worker capabilities may not repeat")
    return errors


@dataclass
class NodeMetadata:
    """Metadata about a node type."""

    node_type: str
    category: str  # "preprocessing", "modeling", "diagnostics", "export"
    label: str
    description: str
    parameters: List[NodeParameter] = field(default_factory=list)
    input_types: List[str] = field(default_factory=lambda: ["SherpaDataset"])
    output_type: str = "SherpaDataset"
    # Named input ports. Empty list = source node (no inputs).
    # Executor passes inputs as kwargs: execute(X=data1, y=data2)
    input_ports: List[PortMetadata] = field(default_factory=list)
    # Named output ports for multi-output nodes (e.g., train/test split)
    # If None, single output on "default" port
    output_ports: Optional[List[PortMetadata]] = None
    # Diagnostic keys this node emits during execution
    diagnostics: List[str] = field(default_factory=list)
    # Per-node safety and automation policy
    policy: Optional[NodePolicy] = None
    # Optional URL linking to external documentation (e.g., SpectroChemPy API docs)
    help_url: Optional[str] = None
    # The sole immutable execution identity. This is deliberately typed as
    # ``Any`` to avoid a type-level dependency from the base registry. The
    # leaf execution-contract core validates the object at its consumer.
    execution_contract: Any = None
    # Renderer-neutral scientist-facing views over the declared output ports.
    # Kept separate from execution identity so presentation can be verified
    # and persisted independently without becoming numerical authority.
    presentation_contract: Any = None
    # Exact input-axis relationships for default per-output presentations.
    presentation_inputs: dict[str, tuple[str, str]] = field(default_factory=dict)
    # Exact relationships to a sibling output's retained scientific context.
    presentation_outputs: dict[str, tuple[str, str]] = field(default_factory=dict)
    # A node-owned refinement of the generic parameter grammar. The callable
    # is part of the registered implementation closure, not a second
    # operation-name dispatch table.
    canonical_parameter_validator: Optional[Callable[[dict[str, object]], dict[str, object]]] = None
    # Persistence-only validation for nodes with conditional source requirements.
    # Execution always uses the canonical validator, never this draft hook.
    draft_parameter_validator: Optional[Callable[[dict[str, object]], dict[str, object]]] = None
    # Optional managed-profile refinement owned by the same node module.  The
    # local canonical grammar may be broader than the bounded settings a
    # hosted campaign can safely admit.  Keeping this callable beside the
    # node prevents the managed executor from growing a second operation map.
    managed_parameter_validator: Optional[Callable[[dict[str, object]], dict[str, object]]] = None
    # Installed product ownership, independent of current execution entitlement.
    distribution: str = "oss"

    def resolved_execution_contract(self):
        """Return the immutable M4 contract, or ``None`` for an uncontracted node.

        C2 removes or contracts every remaining uncontracted built-in. Keeping
        the lookup here makes the live registry the only node-to-contract
        authority while that family-by-family conversion is in progress.
        """

        if self.execution_contract is None:
            return None
        # See the field comment above for why this import is intentionally
        # delayed until a contract consumer asks for it.
        from spectra_sherpa.execution_contract_vocabulary import NodeExecutionContract

        if not isinstance(self.execution_contract, NodeExecutionContract):
            raise ValueError("node execution contract must be a NodeExecutionContract")
        return self.execution_contract

    def resolved_presentation_contract(self):
        """Return the explicit or registry-derived presentation contract."""

        from spectra_sherpa.app.services.dag.presentation_contract import derive_node_presentation_contract

        return derive_node_presentation_contract(self)

    @property
    def requires_scp(self) -> bool:
        """Project SpectroChemPy availability from the immutable contract.

        This compatibility-named value is deliberately not constructor state.
        Runtime dependency authority belongs only to the execution contract,
        so catalog projection, generated-code guards, and live execution cannot
        disagree with the distributions bound into the operation identity.
        """

        contract = self.resolved_execution_contract()
        if contract is None:
            return False
        return any(
            requirement["distribution"] == "spectrochempy" for requirement in contract.payload["runtime_requirements"]
        )

    def resolved_required_worker_capabilities(self) -> tuple[str, ...]:
        """Return contract authority, or local policy until C2 contracts the node."""

        contract = self.resolved_execution_contract()
        if contract is not None:
            return tuple(str(value) for value in contract.payload["required_worker_capabilities"])
        if self.policy is None:
            return ()
        return tuple(str(value) for value in self.policy.required_worker_capabilities)

    def canonicalize_parameters(self, raw: Mapping[str, object]) -> dict[str, object]:
        """Project parameters through this registered node's closed grammar."""

        expected = {parameter.name for parameter in self.parameters}
        extra = set(raw) - expected
        if extra:
            rendered = ", ".join(sorted(repr(name) for name in extra))
            raise ValueError(f"parameters contain undeclared fields: {rendered}")
        projected: dict[str, object] = {}
        for parameter in self.parameters:
            value = raw.get(parameter.name, parameter.default)
            if value is None and not parameter.required:
                projected[parameter.name] = None
                continue
            if parameter.param_type == "number":
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                    raise ValueError(f"parameter {parameter.name} must be a finite number")
                if parameter.min_value is not None and value < parameter.min_value:
                    raise ValueError(f"parameter {parameter.name} is below its admitted minimum")
                if parameter.max_value is not None and value > parameter.max_value:
                    raise ValueError(f"parameter {parameter.name} is above its admitted maximum")
            elif parameter.param_type == "boolean":
                if not isinstance(value, bool):
                    raise ValueError(f"parameter {parameter.name} must be boolean")
            elif parameter.param_type == "select":
                options = parameter.options or []
                if (
                    isinstance(value, bool)
                    or not isinstance(value, (str, int, float))
                    or (isinstance(value, float) and not math.isfinite(value))
                ):
                    raise ValueError(f"parameter {parameter.name} must be a finite scalar option")
                admitted = [option.get("value") if isinstance(option, dict) else option for option in options]
                if not any(value == option for option in admitted):
                    raise ValueError(f"parameter {parameter.name} is not an admitted option")
            elif parameter.param_type in {"text", "model_select"}:
                if not isinstance(value, str):
                    raise ValueError(f"parameter {parameter.name} must be text")
            elif parameter.param_type == "string_list":
                if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                    raise ValueError(f"parameter {parameter.name} must be a list of strings")
                if len(set(value)) != len(value):
                    raise ValueError(f"parameter {parameter.name} may not contain duplicates")
            elif parameter.param_type == "json" and self.canonical_parameter_validator is not None:
                # JSON has no useful generic scientific grammar.  A node may
                # admit it only when a node-specific validator immediately
                # projects it into a closed canonical value below.
                pass
            else:
                raise ValueError(f"parameter {parameter.name} uses an unsupported canonical parameter type")
            projected[parameter.name] = value
        if self.canonical_parameter_validator is not None:
            projected = self.canonical_parameter_validator(projected)
        return projected

    def canonicalize_managed_parameters(self, raw: Mapping[str, object]) -> dict[str, object]:
        """Project one hosted candidate through the node-owned managed envelope."""

        projected = self.canonicalize_parameters(raw)
        if self.managed_parameter_validator is not None:
            projected = self.managed_parameter_validator(projected)
        return projected


def validate_execute_port_contract(node_class: Type["Node"]) -> list[str]:
    """Validate that ``execute()`` can accept the ports declared in metadata.

    This is intentionally limited to signature-level checks only. Runtime type
    compatibility remains the executor's responsibility.
    """
    meta = node_class.get_metadata()
    if not meta.input_ports:
        return []

    sig = inspect.signature(node_class.execute)
    exec_params = list(sig.parameters.values())[1:]  # Drop ``self``.
    errors: list[str] = []

    has_var_positional = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in exec_params)
    has_var_keyword = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in exec_params)
    named_params = {
        p.name
        for p in exec_params
        if p.kind
        in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        )
    }

    def _accepts_default_positionally() -> bool:
        for param in exec_params:
            if param.kind in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.VAR_POSITIONAL,
            ):
                return True
            if param.kind in (inspect.Parameter.KEYWORD_ONLY, inspect.Parameter.VAR_KEYWORD):
                return False
        return False

    port_names = [port.name for port in meta.input_ports]
    if "default" in port_names and not _accepts_default_positionally():
        errors.append(
            f"{meta.node_type} declares a 'default' input port, but execute() cannot accept "
            "that input positionally. The first execute() parameter after self must be positional "
            "or the signature must accept *args."
        )

    missing_named_ports = [
        port.name
        for port in meta.input_ports
        if port.name != "default" and port.name not in named_params and not has_var_keyword
    ]
    if missing_named_ports:
        errors.append(
            f"{meta.node_type} declares named input ports not accepted by execute(): "
            f"{', '.join(missing_named_ports)}. Add matching keyword parameters or **kwargs."
        )

    if "default" in port_names and len(port_names) > 1 and not (has_var_positional or _accepts_default_positionally()):
        errors.append(
            f"{meta.node_type} uses a multi-port 'default' input but execute() lacks a positional default receiver."
        )

    return errors


def _format_value(value: Any) -> str:
    """Format a Python value as a code literal for codegen."""
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, str):
        return repr(value)
    if isinstance(value, float):
        # Use scientific notation for very large/small values
        if value != 0 and (abs(value) >= 1e6 or abs(value) < 1e-3):
            return f"{value:.0e}" if value == int(value) else f"{value:e}"
        return repr(value)
    return repr(value)


class Node(ABC):
    """
    Base class for all workflow nodes.

    Each node implements a single operation on spectral data.
    Nodes can be connected to form a workflow graph.
    """

    # Class-level metadata (must be overridden in subclasses)
    metadata: NodeMetadata | None = None

    # --- Python export support (override in subclasses) ---
    # Additional import lines needed by generated code.
    python_extra_imports: List[str] = []

    def __init__(self, node_id: str, parameters: Optional[Dict[str, Any]] = None):
        """
        Initialize a node.

        Args:
            node_id: Unique identifier for this node instance
            parameters: Dictionary of parameter values
        """
        self.node_id = node_id
        raw_parameters = dict(parameters or {})
        if self.metadata is not None and self.metadata.resolved_execution_contract() is not None:
            raw_parameters = self.metadata.canonicalize_parameters(raw_parameters)
        self.parameters = raw_parameters
        self.status = NodeStatus.PENDING
        self.error_message: Optional[str] = None
        self.result: Optional[Any] = None
        self._execution_runtime: ExecutionRuntime | None = None

    def bind_execution_runtime(self, runtime: ExecutionRuntime) -> None:
        """Bind the immutable authority selected by this node's executor."""

        if not isinstance(runtime, ExecutionRuntime):
            raise TypeError("node execution runtime must be an ExecutionRuntime")
        self._execution_runtime = runtime

    def require_execution_runtime(self) -> ExecutionRuntime:
        """Return explicit runtime authority, never a process-global fallback."""

        if self._execution_runtime is None:
            raise RuntimeError("node execution runtime is unavailable")
        return self._execution_runtime

    @abstractmethod
    async def execute(self, *inputs: Any, **kwargs: Any) -> Any:
        """
        Execute the node's operation.

        Signature varies by node type:
        - Source nodes: ``execute()`` (no inputs)
        - Single-input: ``execute(input_data)``
        - Multi-input: ``execute(X=..., y=...)`` (kwargs by port name)

        Returns:
            Output data (typically a SherpaDataset)

        Raises:
            ValueError: If inputs are invalid
            RuntimeError: If execution fails
        """
        pass

    def validate_parameters(self) -> None:
        """
        Validate node parameters against metadata.

        Raises:
            ValueError: If parameters are invalid
        """
        if not self.metadata:
            return

        for param_def in self.metadata.parameters:
            if param_def.required and param_def.name not in self.parameters and param_def.default is None:
                raise ValueError(f"Missing required parameter: {param_def.name}")

            value = self.parameters.get(param_def.name)
            if value is None:
                continue

            # Type validation
            if param_def.param_type == "number":
                if not isinstance(value, (int, float)):
                    raise ValueError(f"Parameter {param_def.name} must be a number, got {type(value)}")
                if param_def.min_value is not None and value < param_def.min_value:
                    raise ValueError(f"Parameter {param_def.name} must be >= {param_def.min_value}")
                if param_def.max_value is not None and value > param_def.max_value:
                    raise ValueError(f"Parameter {param_def.name} must be <= {param_def.max_value}")

            elif param_def.param_type == "boolean":
                if not isinstance(value, bool):
                    raise ValueError(f"Parameter {param_def.name} must be a boolean, got {type(value)}")

    def uses_named_ports(self) -> bool:
        """Return True if this node declares explicit named input ports."""
        return bool(self.metadata and self.metadata.input_ports)

    def requires_worker_capability_at_runtime(self, capability: str) -> bool:
        """Return whether this invocation needs one statically admitted capability.

        Contracts remain the maximum authority. A node may narrow that static
        declaration for an explicit execution mode, but can never request a
        capability absent from its immutable contract.
        """

        admitted = self.metadata.resolved_required_worker_capabilities() if self.metadata else ()
        return capability in admitted

    # ------------------------------------------------------------------
    # Python export / code generation
    # ------------------------------------------------------------------

    def _resolve_params(self) -> Dict[str, Any]:
        """
        Merge metadata defaults with instance parameters.

        Returns a dict of all parameter values with defaults filled in.
        This is the single source of truth for parameter values used by
        both execute() and generate_python().
        """
        resolved: Dict[str, Any] = {}
        if self.metadata:
            for p in self.metadata.parameters:
                resolved[p.name] = self.parameters.get(p.name, p.default)
        return resolved

    def supports_python_export(self) -> bool:
        """Return True if this node can generate Python export code."""
        return type(self).generate_python is not Node.generate_python

    def exported_output_ports(self) -> set[str] | None:
        """Return port names emitted as dict keys by ``generate_python()``.

        Returns ``None`` when the node emits a bare (non-dict) value.
        Returns a ``set`` of port names when it emits a dict.

        The default implementation infers from metadata: nodes that declare
        more than one ``output_port`` always emit dicts in their export code.
        Override in subclasses whose codegen shape differs from metadata.
        """
        if self.metadata and self.metadata.output_ports and len(self.metadata.output_ports) > 1:
            return {p.name for p in self.metadata.output_ports}
        return None

    def generate_python(
        self,
        inputs: Dict[str, str],
        indent: str = "    ",
        use_scp: bool = True,
    ) -> List[str]:
        """
        Generate Python code lines for this node.

        Nodes with an admitted export path override this method. The base class
        fails explicitly so a node cannot acquire an unreviewed scientific
        implementation through a generic method-name hook.

        Args:
            inputs: Mapping of input name -> Python expression
                (e.g. ``{"input": "results['node_1']"}``)
            indent: Whitespace prefix for each line
            use_scp: Whether optional-runtime export paths are allowed. Only
                the three contracted optional nodes consume this flag.

        Returns:
            List of Python code lines (already indented)
        """
        assert self.metadata is not None
        del inputs, use_scp
        return [
            f"{indent}# TODO: {self.metadata.node_type} does not support Python export yet",
            f"{indent}raise NotImplementedError('{self.metadata.node_type} export not implemented')",
        ]

    async def run(self, *inputs: Any, **kwargs: Any) -> NodeResult:
        """
        Run the node with error handling.

        The executor always calls via kwargs (named ports).
        Positional *inputs are accepted for direct test calls.

        Args:
            *inputs: Positional input data (convenience for tests)
            **kwargs: Input data by port name (executor path)

        Returns:
            NodeResult wrapping outputs and diagnostics
        """
        try:
            self.status = NodeStatus.RUNNING
            reject_spectrochempy_transport(inputs, boundary=f"node {self.node_id!r} input")
            reject_spectrochempy_transport(kwargs, boundary=f"node {self.node_id!r} input")
            self._validate_dataset_rank(inputs, kwargs)
            self._validate_axis_semantics(inputs, kwargs)
            # Per-node SCP gate
            if self.metadata and self.metadata.requires_scp:
                from spectra_sherpa.app.services.dag.runtime_dependencies import distribution_is_installed

                if not distribution_is_installed("spectrochempy"):
                    raise ImportError(
                        f"{self.metadata.label} requires SpectroChemPy. Install with: pip install spectra-sherpa[scp]"
                    )
            self.validate_parameters()
            from spectra_sherpa.core.pack_execution_context import recording_pack_producer

            binding = None
            if self.metadata and self.metadata.distribution == "pro":
                from .pack_requirements import capture_pack_graph_binding

                binding = capture_pack_graph_binding(
                    [{"node_id": self.node_id, "node_type": self.metadata.node_type}]
                ).nodes[0]
            with recording_pack_producer(binding):
                if kwargs:
                    # Single "default" port → pass as first positional arg
                    if list(kwargs.keys()) == ["default"]:
                        raw = await self.execute(kwargs["default"])
                    elif "default" in kwargs and len(kwargs) > 1:
                        # Multi-port call with a "default" port: the "default" port
                        # maps to the first positional parameter of execute() (e.g.
                        # ``input_data``), while the remaining ports match by name.
                        default_val = kwargs.pop("default")
                        raw = await self.execute(default_val, **kwargs)
                    else:
                        raw = await self.execute(**kwargs)
                elif inputs:
                    raw = await self.execute(*inputs)
                else:
                    # Source nodes (no inputs)
                    raw = await self.execute()
            self.result = NodeResult.wrap(raw)
            reject_spectrochempy_transport(self.result, boundary=f"node {self.node_id!r} output")
            self.status = NodeStatus.COMPLETED
            return self.result
        except Exception as e:
            self.status = NodeStatus.ERROR
            self.error_message = str(e)
            raise

    def _validate_dataset_rank(self, inputs: Any, kwargs: Any) -> None:
        """Enforce the immutable rank policy before any scientific kernel runs."""

        if self.metadata is None:
            return
        contract = self.metadata.resolved_execution_contract()
        if contract is None:
            return
        from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset
        from spectra_sherpa.execution_contract_vocabulary import DatasetRankPolicy

        policy = DatasetRankPolicy(str(contract.payload["input_rank_policy"]))
        if policy is DatasetRankPolicy.PRESERVES_ND:
            return

        def datasets(value: Any):
            if isinstance(value, SherpaDataset):
                yield value
            elif isinstance(value, dict):
                for nested in value.values():
                    yield from datasets(nested)
            elif isinstance(value, (list, tuple)):
                for nested in value:
                    yield from datasets(nested)

        for dataset in datasets((inputs, kwargs)):
            if policy is DatasetRankPolicy.REQUIRES_2D and dataset.ndim != 2:
                raise ValueError(
                    f"{self.metadata.label} requires a two-dimensional dataset; "
                    "use Dimension Projection to select or reduce inner dimensions explicitly"
                )
            if policy is DatasetRankPolicy.PROJECTS_TO_2D and dataset.ndim < 2:
                raise ValueError(f"{self.metadata.label} requires a dataset with at least two dimensions")

    def _validate_axis_semantics(self, inputs: Any, kwargs: Any) -> None:
        """Enforce declared multi-input unit compatibility at the node edge."""

        if self.metadata is None:
            return
        contract = self.metadata.resolved_execution_contract()
        if contract is None or contract.payload.get("unit_effect") != "requires_compatible_units":
            return

        from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset
        from spectra_sherpa.core.axis_semantics import axis_semantics, require_compatible_axis_semantics

        def datasets(value: Any):
            if isinstance(value, SherpaDataset):
                yield value
            elif isinstance(value, dict):
                for nested in value.values():
                    yield from datasets(nested)
            elif isinstance(value, (list, tuple)):
                for nested in value:
                    yield from datasets(nested)

        admitted = list(datasets((inputs, kwargs)))
        if len(admitted) < 2:
            return
        reference = admitted[0].feature_axis
        if reference is None:
            raise ValueError(f"{self.metadata.label} requires explicit feature-axis semantics")
        reference_semantics = axis_semantics(
            axis_class=type(reference).__name__,
            title=reference.title,
            units=reference.units,
            quantity=reference.quantity,
        )
        for candidate_dataset in admitted[1:]:
            candidate = candidate_dataset.feature_axis
            if candidate is None:
                raise ValueError(f"{self.metadata.label} requires explicit feature-axis semantics")
            candidate_semantics = axis_semantics(
                axis_class=type(candidate).__name__,
                title=candidate.title,
                units=candidate.units,
                quantity=candidate.quantity,
            )
            require_compatible_axis_semantics(
                reference_semantics,
                candidate_semantics,
                context=self.metadata.label,
                require_quantity=any(
                    value is not None
                    for value in (
                        reference_semantics.quantity,
                        reference_semantics.units,
                        candidate_semantics.quantity,
                        candidate_semantics.units,
                    )
                ),
            )

    @classmethod
    def get_metadata(cls) -> NodeMetadata:
        """Get node metadata."""
        if not cls.metadata:
            raise NotImplementedError("Node metadata not defined")
        return cls.metadata

    def to_dict(self) -> Dict[str, Any]:
        """Serialize node to dictionary."""
        return {
            "node_id": self.node_id,
            "node_type": self.metadata.node_type if self.metadata else None,
            "parameters": self.parameters,
            "status": self.status.value,
            "error_message": self.error_message,
        }


def resolved_runtime_worker_capabilities(node: Node) -> tuple[str, ...]:
    """Intersect an invocation's request with its immutable admitted authority.

    The intersection is calculated outside the overrideable node method so a
    node can narrow its authority but cannot manufacture a capability omitted
    from its stable execution contract.
    """

    admitted = node.metadata.resolved_required_worker_capabilities() if node.metadata else ()
    return tuple(capability for capability in admitted if node.requires_worker_capability_at_runtime(capability))


class NodeRegistry:
    """Registry for available node types.

    Explicit built-in imports populate the managed registry without sealing it.
    Trusted bootstrap or the first ordinary read seals one exact composition.
    Isolated registries remain available for contract construction and tests.
    """

    def __init__(self, *, managed_startup: bool = False):
        self._managed_startup = managed_startup
        self._startup_state = "loading" if managed_startup else "isolated"
        self._startup_owner = threading.get_ident()
        self._lean_builtin_imports = False
        self._builtin_active = 0
        self._composition: tuple[tuple[Any, ...], ...] = ()
        self._pack_manifests: tuple[PackManifest, ...] = ()
        self._pack_tools: tuple[Any, ...] = ()
        self._custom_sources: tuple[dict[str, Any], ...] = ()
        self._composition_digest: str | None = None
        self._nodes: Dict[str, Type[Node]] = {}
        self._builtin_types: set[str] = set()
        self._frozen: bool = False
        self._lock = threading.RLock()

    @property
    def pack_manifests(self) -> tuple[PackManifest, ...]:
        self._ensure_ready()
        return self._pack_manifests

    @property
    def custom_sources(self) -> tuple[dict[str, Any], ...]:
        """Identity of a local user's custom-node sources composed at startup."""
        self._ensure_ready()
        return self._custom_sources

    def compose_local_custom_nodes(self, node_classes: tuple[Type[Node], ...], sources: list[dict[str, Any]]) -> None:
        """Seal built-ins plus a local user's ``user.`` custom nodes, once, before any read.

        Validation is staged; a refusal leaves the built-in catalog unsealed and
        usable. Custom nodes can never replace a built-in operation.
        """
        import json

        with self._lock:
            if not self._managed_startup or self._startup_state != "pending" or self._builtin_active:
                raise ValueError("Custom nodes must be composed at startup, before the catalog is read")
            self._startup_state = "composing"
            builtin_nodes = dict(self._nodes)
        try:
            staged = NodeRegistry()
            for node_class in node_classes:
                metadata = node_class.get_metadata()
                if metadata.distribution != "user" or not metadata.node_type.startswith("user."):
                    raise ValueError("Custom nodes must use the user distribution and user. operations")
                staged.register(node_class)
            if set(staged._nodes) & set(builtin_nodes):
                raise ValueError("A custom node collides with an installed built-in")
            identity = tuple(sources)
            digest = hashlib.sha256(
                json.dumps({"custom_nodes": list(identity)}, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            with self._lock:
                self._nodes = {**builtin_nodes, **staged._nodes}
                self._builtin_types = set(builtin_nodes)
                self._custom_sources = identity
                self._composition_digest = digest
                self._frozen = True
                self._startup_state = "frozen"
        except BaseException:
            with self._lock:
                self._nodes = builtin_nodes
                self._startup_state = "pending"
            raise

    @property
    def composition_digest(self) -> str:
        self._ensure_ready()
        return self._composition_digest or hashlib.sha256(b"[]").hexdigest()

    def _finish_builtin_imports(self, *, lean: bool = False) -> None:
        with self._lock:
            if self._startup_state != "loading":
                raise ValueError("Built-in startup is not active")
            self._lean_builtin_imports = lean
            self._startup_state = "pending"

    def _ensure_ready(self) -> None:
        if not self._managed_startup:
            return
        with self._lock:
            if self._startup_state == "pending":
                if self._builtin_active:
                    raise ValueError("Node catalog is unavailable during built-in registration")
                self._builtin_types = set(self._nodes)
                self._frozen = True
                self._startup_state = "frozen"
            elif self._startup_state != "frozen":
                raise ValueError("Node catalog is unavailable during or after failed startup")

    def _register_builtin(self, node_class: Type[Node]) -> None:
        with self._lock:
            permitted = self._startup_state == "loading" or (
                self._startup_state == "pending" and self._lean_builtin_imports
            )
            if not permitted or threading.get_ident() != self._startup_owner:
                raise ValueError("Node registry is frozen; runtime node registration is disabled")
            if not node_class.__module__.startswith("spectra_sherpa.app.services.dag.nodes."):
                raise ValueError("Built-in registration requires an explicit installed node module")
            self._builtin_active += 1
        try:
            self._register_validated(node_class)
        finally:
            with self._lock:
                self._builtin_active -= 1

    @property
    def is_frozen(self) -> bool:
        """Whether startup has sealed the canonical operation vocabulary."""
        with self._lock:
            return self._frozen

    def freeze_builtins(self) -> None:
        """Mark all currently registered nodes as built-in.

        Call this once after all built-in nodes have been imported.
        After freezing, no code may add, replace, or remove a node type.
        """
        if self._managed_startup:
            self._ensure_ready()
            return
        with self._lock:
            self._builtin_types = set(self._nodes.keys())
            self._frozen = True
            logger.info("Node registry frozen: %d built-in types", len(self._builtin_types))

    def register(self, node_class: Type[Node]) -> None:
        """
        Register a node type.

        Registration is a startup construction operation. After
        ``freeze_builtins()`` it fails before inspecting the candidate class,
        preventing a workflow, plugin, or remote caller from expanding the
        installed release's canonical operation vocabulary.

        Args:
            node_class: Node class to register

        Raises:
            ValueError: If the registry is frozen or the node contract is invalid
        """
        if self._managed_startup:
            self._ensure_ready()
            raise ValueError("Node registry is frozen; runtime node registration is disabled")
        self._register_validated(node_class)

    def _register_validated(self, node_class: Type[Node]) -> None:
        with self._lock:
            if self._frozen:
                raise ValueError("Node registry is frozen; runtime node registration is disabled")
        # Class metadata may import modules. Never hold the catalog lock while
        # calling installed Python: Python import locks have separate ownership.
        metadata = node_class.get_metadata()
        node_type = metadata.node_type
        if self._managed_startup and metadata.distribution != "oss":
            raise ValueError("Built-in nodes must declare OSS distribution")
        policy_errors = validate_explicit_node_policy(metadata)
        if policy_errors:
            raise ValueError("\n".join(policy_errors))
        contract_errors = validate_execute_port_contract(node_class)
        if contract_errors:
            raise ValueError("\n".join(contract_errors))
        with self._lock:
            if self._frozen:
                raise ValueError("Node registry is frozen; runtime node registration is disabled")
            if node_type in self._nodes:
                raise ValueError(f"Duplicate node type: {node_type}")
            self._nodes[node_type] = node_class

    def __contains__(self, node_type: str) -> bool:
        """Check if a node type is registered."""
        self._ensure_ready()
        with self._lock:
            return canonical_node_type(node_type) in self._nodes

    def unregister(self, node_type: str) -> bool:
        """Remove a non-builtin node type from the registry.

        Returns True if the type was found and removed, False if it
        was not registered.

        Raises:
            ValueError: If attempting to unregister a built-in node type.
        """
        self._ensure_ready()
        with self._lock:
            node_type = canonical_node_type(node_type)
            if self._frozen and node_type in self._nodes:
                raise ValueError("Cannot unregister a frozen node type")
            if node_type in self._builtin_types:
                raise ValueError(f"Cannot unregister built-in node type {node_type!r}")
            return self._nodes.pop(node_type, None) is not None

    def create_node(self, node_type: str, node_id: str, parameters: Optional[Dict[str, Any]] = None) -> Node:
        """
        Create a node instance.

        Args:
            node_type: Type of node to create (e.g., "baseline.als")
            node_id: Unique ID for the instance
            parameters: Node parameters

        Returns:
            Node instance

        Raises:
            KeyError: If node type is not registered
        """
        self._ensure_ready()
        with self._lock:
            node_type = canonical_node_type(node_type)
            if node_type not in self._nodes:
                raise KeyError(f"Unknown node type: {node_type}")

            node_class = self._nodes[node_type]

        return node_class(node_id, dict(parameters or {}))

    def get_metadata(self, node_type: str) -> NodeMetadata:
        """Get metadata for a node type."""
        self._ensure_ready()
        with self._lock:
            node_type = canonical_node_type(node_type)
            if node_type not in self._nodes:
                raise KeyError(f"Unknown node type: {node_type}")
            implementation = self._nodes[node_type]
        return implementation.get_metadata()

    def get_catalog_metadata(self, node_type: str) -> NodeMetadata:
        """Get scientist-facing catalog metadata without changing execution metadata."""
        from .catalog_presentation import project_catalog_metadata

        return project_catalog_metadata(self.get_metadata(node_type))

    def get_node_class(self, node_type: str) -> Type[Node]:
        """Get the registered Node class for a node type."""
        self._ensure_ready()
        with self._lock:
            node_type = canonical_node_type(node_type)
            if node_type not in self._nodes:
                raise KeyError(f"Unknown node type: {node_type}")
            return self._nodes[node_type]

    def list_nodes(self) -> List[NodeMetadata]:
        """List all registered node types (deduplicated by class identity)."""
        self._ensure_ready()
        with self._lock:
            implementations = tuple(dict.fromkeys(self._nodes.values()))
        return [implementation.get_metadata() for implementation in implementations]

    def list_catalog_nodes(self) -> List[NodeMetadata]:
        """List the scientist-facing projection of every registered node."""
        from .catalog_presentation import project_catalog_metadata

        return [
            project_catalog_metadata(metadata)
            for metadata in self.list_nodes()
            if metadata.node_type != "diagnostics.calibration_cv"
        ]

    def list_by_category(self, category: str) -> List[NodeMetadata]:
        """List nodes in a specific category."""
        self._ensure_ready()
        return [metadata for metadata in self.list_nodes() if metadata.category == category]


# Global registry instance
node_registry = NodeRegistry(managed_startup=True)


def register_node(node_class: Type[Node]) -> Type[Node]:
    """
    Decorator to register a node type.

    Usage:
        @register_node
        class MyNode(Node):
            ...
    """
    node_registry._register_builtin(node_class)
    return node_class
