"""Linear discriminant analysis with a rank-aware SVD solver."""

from __future__ import annotations

from typing import Any

import numpy as np
import sklearn
from packaging.version import Version
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
from sklearn.metrics import confusion_matrix

from spectra_sherpa.app.lib import lda
from spectra_sherpa.execution_contract_vocabulary import (
    LifecycleKind,
    ManagedOptimizationEligibility,
    RuntimeFamily,
    TargetAccess,
    WorkerCapability,
)

from ... import fitted_input_identity as identity
from ... import io_contracts, meta_helpers
from ...node_base import Node, NodeMetadata, NodeParameter, NodePolicy, NodeResult, PortMetadata, register_node
from ...presentation_contract import NodePresentationContract, ScientificPresentation
from ...stable_execution_contract import bind_stable_execution_contract
from ..modeling import _artifact_builder, create_spectral_dataset, score_basis
from . import core_utils
from .application_nodes import _bind_application, _ClassifierApplicationNode, _metadata

_CITATIONS = (
    "Fisher, The use of multiple measurements in taxonomic problems (1936), DOI 10.1111/j.1469-1809.1936.tb02137.x",
    "scikit-learn LinearDiscriminantAnalysis, SVD solver",
)
_REQUIREMENTS = (("numpy", "1.26.4"), ("scipy", "1.17.1"), ("scikit-learn", "1.9.0"))
_SCOPE = "calibration_fit_diagnostics_not_validation_evidence"
_SCOPE_LABEL = "Training results only"
_NO_FEATURE_AXIS = (
    "This LDA model was trained on a matrix without a feature axis, so Sherpa cannot check which features new "
    "data carries. Train it on a dataset with a feature axis, such as scores from Apply Fitted PLS or "
    "Apply Fitted PLS-DA."
)


def _has_feature_identity(input_identity: dict) -> bool:
    return any(digest is not None for digest in input_identity["axis"][:2])


def _parameters(values: dict[str, Any]) -> dict[str, Any]:
    if set(values) != {"priors", "tol"} or values["priors"] not in ("empirical", "equal"):
        raise ValueError("LDA requires empirical or equal priors and tol")
    tol = values["tol"]
    if type(tol) not in (float, int) or not 0 < tol < 1:
        raise ValueError("LDA tol must be strictly between zero and one")
    return dict(values)


def apply_lda_fitted_state(input_data: Any, state: Any) -> tuple[np.ndarray, np.ndarray]:
    if (
        not isinstance(state, dict)
        or set(state) != {"serializer", "metadata", "arrays", "input_identity", "score_basis"}
        or state["serializer"] != lda.SERIALIZER
    ):
        raise ValueError("Expected a closed LDA fitted state")
    meta = state["metadata"]
    if (
        not isinstance(meta, dict)
        or set(meta) != {"model_type", "classes", "serializer", "feature_count"}
        or not isinstance(state["arrays"], dict)
    ):
        raise ValueError("Invalid LDA fitted metadata or arrays")
    model = lda.LDAExtract.from_artifact(meta, state["arrays"])
    data = io_contracts.bind_X(input_data, allow_array=True)
    if len(data.shape) != 2:
        raise ValueError("LDA application requires a matrix")
    if not _has_feature_identity(identity.validate_fitted_input_identity(state["input_identity"])):
        raise ValueError(_NO_FEATURE_AXIS)
    identity.require_fitted_input_identity(data, state["input_identity"], features=data.shape[1])
    # LV names are shared by every PLS-DA model; the projection digest is not.
    score_basis.require_matching_basis(state["score_basis"], score_basis.score_basis(data))
    return model.predict(data.X)


def fit_lda(X: Any, y: Any, *, parameters: dict[str, Any], node_id: str) -> NodeResult:
    params = _parameters(parameters)
    source = io_contracts.bind_X(X, allow_array=True)
    core_utils.require_active_calibration_cohort(source, model_label="LDA")
    if len(source.shape) != 2 or min(source.shape) < 1:
        raise ValueError("LDA requires a sample by feature matrix")
    matrix = io_contracts.to_numpy_2d(source, name="X", dtype=np.float64)
    if not np.isfinite(matrix).all():
        raise ValueError("LDA requires finite features")
    raw = io_contracts.bind_y(y, X=source, required=True, infer_from_X=True, target_type="categorical")
    labels = core_utils.prepare_class_labels(raw, len(matrix))
    if y is not None:
        # Bind the actual calibration labels, not any unrelated embedded response.
        source = source.copy()
        source.target = labels.copy()
        if hasattr(y, "target_context"):
            source.target_context = y.target_context
        elif X is not None and getattr(X, "target", None) is not None and not np.array_equal(X.target, raw):
            source.target_context = None
    classes, counts = np.unique(labels, return_counts=True)
    if len(classes) < 2 or counts.min() < 2:
        raise ValueError("LDA requires two or more classes with at least two training observations each")
    priors = np.full(len(classes), 1 / len(classes)) if params["priors"] == "equal" else None
    # Rank of the within-class matrix in the solver's standardized coordinates.
    within = np.concatenate([matrix[labels == label] - matrix[labels == label].mean(0) for label in classes])
    std = within.std(0)
    normalized = within / np.where(std == 0, 1.0, std) * np.sqrt(1 / (len(matrix) - len(classes)))
    rank = int(np.linalg.matrix_rank(normalized, tol=params["tol"]))
    if not rank:
        raise ValueError("LDA has no resolved within-class variation")
    # sklearn 1.10 divides the within-class sum of squares by n. Keep Sherpa's
    # pooled covariance (n - classes) for the rank cutoff, scores and logits.
    tol = params["tol"]
    uses_mle = Version(sklearn.__version__).release[:2] >= (1, 10)
    factor = np.sqrt((len(matrix) - len(classes)) / len(matrix)) if uses_mle else 1.0
    estimator = LinearDiscriminantAnalysis(solver="svd", priors=priors, tol=tol * factor).fit(matrix, labels)
    if uses_mle:
        # The second SVD uses a relative tolerance. Restore that cutoff before
        # rebuilding discriminants, keeping the prior term unscaled.
        ratios = estimator.explained_variance_ratio_
        keep = int(np.count_nonzero(ratios > tol**2 * ratios[0])) if ratios.size else 0
        axes = estimator.scalings_[:, :keep] * factor
        scores = (matrix - estimator.xbar_) @ axes
        centers = (estimator.means_ - estimator.xbar_) @ axes
        coef = centers @ axes.T
        intercept = np.log(estimator.priors_) - 0.5 * np.sum(centers**2, axis=1) - coef @ estimator.xbar_
        if len(classes) == 2:
            coef, intercept = np.diff(coef, axis=0), np.diff(intercept)
    else:
        scores = estimator.transform(matrix)
        coef, intercept = estimator.coef_, estimator.intercept_
    if not scores.shape[1] or not np.isfinite(scores).all():
        raise ValueError("LDA has no resolved discriminant direction")
    model = lda.LDAExtract(estimator.classes_.tolist(), coef, intercept, estimator.priors_)
    basis = score_basis.score_basis(source)
    meta, arrays = model.to_artifact()
    state = {
        "serializer": lda.SERIALIZER,
        "metadata": meta,
        "arrays": {k: v.tolist() for k, v in arrays.items()},
        "input_identity": identity.fitted_input_identity(source, features=matrix.shape[1]),
        "score_basis": basis,
    }
    pred, probabilities = model.predict(matrix)
    train = core_utils.classification_scalar_metrics(labels, pred, classes, prefix="train_")
    diagnostics = {
        "scope": _SCOPE_LABEL,
        "evidence_scope": _SCOPE,
        "classes": model.classes,
        "class_counts": counts.tolist(),
        "priors": model.priors.tolist(),
        "within_class_rank": rank,
        "feature_count": matrix.shape[1],
        "discriminant_count": scores.shape[1],
        "rank_deficient": rank < matrix.shape[1],
        "solver": "svd",
    }
    warnings = []
    if rank < matrix.shape[1]:
        warnings.append("Within-class rank is below feature count. Validate on independent specimens.")
    if not _has_feature_identity(state["input_identity"]):
        warnings.append(
            "Trained on a matrix without a feature axis. This model cannot be applied. "
            "Train on a dataset with a feature axis to reuse it."
        )
    if basis == score_basis.UNVERIFIED:
        warnings.append(
            "Trained on PLS-DA training scores, which do not identify their projection. "
            "This model cannot be applied. Use scores from Apply Fitted PLS-DA to train a reusable model."
        )
    if warnings:
        diagnostics["warning"] = " ".join(warnings)
    metrics = core_utils.classification_metrics_contract(
        classes=classes,
        train_metrics=train,
        primary_split="train",
        method="lda",
        confusion_matrices={"train": confusion_matrix(labels, pred, labels=classes).tolist()},
        extra=diagnostics,
    )
    artifact = _artifact_builder.build_model_artifact(
        model, source, node_id=node_id, metrics={**train, "classification_metrics": metrics, "scope": _SCOPE}
    )
    artifact["metadata"].update(
        fitted_parameters=params, metrics_scope=_SCOPE, input_identity=state["input_identity"], score_basis=basis
    )
    if basis is not None:
        # The model's input is the score matrix. The spectral steps before PLS belong to the PLS model,
        # which must be applied upstream; replaying them on scores would be wrong.
        artifact["metadata"].pop("preprocessing_chain", None)
        artifact["metadata"].pop("pack_preprocessing_binding", None)
    score_data = create_spectral_dataset(
        data=scores,
        x_coord=core_utils.make_labeled_coord([f"LD{i + 1}" for i in range(scores.shape[1])], "Discriminant"),
        y_coord=source.sample_axis,
        units="score",
        title="LDA training scores",
        data_role="X_features",
    )
    meta_helpers.copy_processing_history(source, score_data)
    meta_helpers.inherit_origin_flags(source, score_data)
    meta_helpers.inherit_sample_flags(source, score_data)
    meta_helpers.add_processing_step(
        score_data, "classification.lda", params, node_id=node_id, input_shape=source.shape
    )
    return NodeResult(
        outputs={
            "default": score_data,
            "fitted_state": state,
            "predictions": pred.tolist(),
            "class_probabilities": probabilities.tolist(),
            "metrics": metrics,
            "_model_artifact": artifact,
        },
        diagnostics=diagnostics,
    )


@register_node
class LDANode(Node):
    metadata = NodeMetadata(
        node_type="classification.lda",
        category="classification",
        label="Train LDA Classifier",
        description="Linear discriminant analysis using the SVD solver. Evaluate on separate held-out specimens.",
        presentation_contract=NodePresentationContract(
            default_presentation="default",
            presentations=(
                ScientificPresentation(
                    "default",
                    "LDA training scores",
                    "score_matrix",
                    ("default",),
                    ("table",),
                    "Training coordinates in discriminant space.",
                ),
                ScientificPresentation(
                    "metrics",
                    "Training metrics",
                    "metric_record",
                    ("metrics",),
                    ("table",),
                    "Use independent specimens for validation.",
                ),
                ScientificPresentation(
                    "class_probabilities",
                    "Training probabilities",
                    "numeric_matrix",
                    ("class_probabilities",),
                    ("table",),
                    "Posterior probabilities in recorded class order.",
                ),
            ),
        ),
        policy=NodePolicy(),
        canonical_parameter_validator=_parameters,
        parameters=[
            NodeParameter(
                name="priors",
                label="Class Priors",
                param_type="select",
                options=["empirical", "equal"],
                default="empirical",
                description="Use training frequencies or assign equal probability to every class.",
            ),
            NodeParameter(
                name="tol",
                label="Rank Tolerance",
                param_type="number",
                default=0.0001,
                min_value=1e-12,
                max_value=0.999999,
                max_value_reason="Relative rank cutoff must stay strictly between zero and one.",
                description="Positive SVD tolerance below one.",
                hint="Strictly between 0 and 1.",
            ),
        ],
        input_types=["SherpaDataset", "array"],
        output_type="dict",
        input_ports=[
            PortMetadata(
                name="X",
                type_ref="spectrasherpa://types/Array2D/1.0",
                required=True,
                label="Features",
                accepted_data_roles=["X_spectra", "X_features"],
            ),
            PortMetadata(
                name="y", type_ref="spectrasherpa://types/TargetMatrix/1.0", required=False, label="Class Labels"
            ),
        ],
        output_ports=[
            PortMetadata(
                name=name,
                type_ref=f"spectrasherpa://types/{kind}/1.0",
                label=label,
                required=True,
                description=description,
            )
            for name, kind, label, description in [
                ("default", "ScoreMatrix", "Training Scores", "Discriminant coordinates of the calibration cohort"),
                (
                    "fitted_state",
                    "ClassificationModel",
                    "Fitted LDA State",
                    "Class order, decision coefficients, intercepts, priors and input identity",
                ),
                ("predictions", "Categorical", "Training Predictions", "Calibration predictions only"),
                ("class_probabilities", "Array2D", "Training Probabilities", "Columns follow the saved class order"),
                ("metrics", "StatisticsSummary", "Training Metrics", "Calibration diagnostics only"),
            ]
        ],
    )

    def _settings(self) -> dict[str, Any]:
        return _parameters({**self._resolve_params(), **self.parameters})

    def fit_fitted_state(self, input_data: Any, target: Any) -> dict[str, object]:
        return fit_lda(input_data, target, parameters=self._settings(), node_id=self.node_id).outputs["fitted_state"]

    def apply_fitted_state(self, input_data: Any, state: Any) -> np.ndarray:
        return apply_lda_fitted_state(input_data, state)[1]

    def predict_fitted_labels(self, input_data: Any, state: Any) -> np.ndarray:
        return apply_lda_fitted_state(input_data, state)[0]

    async def execute(self, X: Any = None, y: Any = None, **kwargs: Any) -> NodeResult:
        return fit_lda(X, y, parameters=self._settings(), node_id=self.node_id)

    def generate_python(self, inputs: dict[str, str], indent: str = "    ", use_scp: bool = True) -> list[str]:
        x = inputs.get("X", inputs.get("default", "input_data"))
        return [
            f"{indent}from spectra_sherpa.app.services.dag.nodes.classification.lda_node import fit_lda",
            f"{indent}results[{self.node_id!r}] = fit_lda({x}, {inputs.get('y', 'None')}, "
            f"parameters={self._settings()!r}, node_id={self.node_id!r}).outputs",
        ]


bind_stable_execution_contract(
    LDANode,
    runtime_family=RuntimeFamily.SHERPA_NATIVE,
    lifecycle_kind=LifecycleKind.FITTED_MODEL,
    implementation_id="spectrasherpa.classification.lda",
    implementation_version="1.0.0",
    required_worker_capabilities=(WorkerCapability.READ_DATASET,),
    managed_optimization_eligibility=(ManagedOptimizationEligibility.LOCAL,),
    sample_effect="preserves_samples",
    feature_effect="generates_features",
    axis_effect="changes_axis",
    unit_effect="changes_units",
    resource_hints={"timeout_seconds": 60, "cpu_seconds": 60, "memory_bytes": 1_073_741_824},
    license_id="BSD-3-Clause",
    help_reference="docs/nodes/classification.md",
    implementation_modules=(lda, identity, io_contracts, meta_helpers, core_utils, _artifact_builder, score_basis),
    implementation_distributions=("numpy", "scipy", "scikit-learn"),
    runtime_requirements=_REQUIREMENTS,
    citations=_CITATIONS,
    fitted_state_serializer=lda.SERIALIZER,
    deterministic=True,
    target_access=TargetAccess.FIT_ONLY,
    group_access="none",
    supervised_task="classification",
)


@register_node
class ApplyLDANode(_ClassifierApplicationNode):
    METHOD = "lda"
    SERIALIZER = lda.SERIALIZER
    NUMERIC_PORT = "y_prob"
    NUMERIC_SEMANTICS = "class_probabilities"
    APPLY = staticmethod(apply_lda_fitted_state)
    SOURCE_OPERATION = "classification.lda"
    metadata = _metadata(
        "classification.apply_lda",
        "Apply Fitted LDA",
        "Fitted LDA State",
        PortMetadata(
            name="y_prob", type_ref="spectrasherpa://types/Array2D/1.0", required=True, label="Class Probabilities"
        ),
        canonical_artifact_binding=True,
        local_input_alias=True,
    )


_bind_application(
    ApplyLDANode,
    implementation_id="spectrasherpa.classification.apply_lda",
    source_module=lda,
    serializer=lda.SERIALIZER,
    runtime_family=RuntimeFamily.SHERPA_NATIVE,
    distributions=("numpy", "scipy", "scikit-learn"),
    requirements=_REQUIREMENTS,
    citations=_CITATIONS,
    extra_modules=(score_basis,),
)
