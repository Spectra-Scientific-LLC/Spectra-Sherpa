"""
Plot visualization node.
"""

from __future__ import annotations

from typing import Any, Dict, List, Sequence

import numpy as np

import spectra_sherpa.app.services.dag.regression_comparison as regression_comparison_contract
import spectra_sherpa.sdk.plot_spec as plot_spec_contract
from spectra_sherpa.app.lib import comparison_identity, sample_identity
from spectra_sherpa.app.lib.data_roles import get_dataset_data_role
from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset
from spectra_sherpa.app.services.dag import presentation_limits, sheet_cv_presentation
from spectra_sherpa.app.services.dag.stable_execution_contract import bind_stable_execution_contract
from spectra_sherpa.core import target_units
from spectra_sherpa.execution_contract_vocabulary import (
    LifecycleKind,
    ManagedOptimizationEligibility,
    RuntimeFamily,
    WorkerCapability,
)
from spectra_sherpa.sdk.plot_spec import canonical_plot_spec_from_projection

from ...node_base import Node, NodeMetadata, NodeParameter, NodePolicy, PortMetadata, register_node
from . import stats_summary_node as stats_summary_contract
from ._helpers import get_axis_display_info


def _observation_trace_metadata(
    dataset: Any, rows: Sequence[int], *, whole_observation: bool = False
) -> dict[str, Any]:
    """Project this dataset's typed navigation axis through the plotted rows.

    These are workflow references, never specimen IDs. A whole-observation
    spectrum carries one scalar reference, not a copy for every wavelength. No axis means no
    selection authority; labels, sibling ports and equal lengths cannot supply it.
    """
    if not isinstance(dataset, SherpaDataset):
        return {}
    axis = dataset.sample_axis
    refs = None if axis is None else axis.workflow_observation_refs
    if refs is None or (not refs and dataset.n_samples == 0):
        return {}
    if len(refs) != dataset.n_samples:
        # Optional plot navigation cannot invalidate an otherwise plottable
        # numerical result. Refuse selection authority, not the visualization.
        return {}
    mask = axis.include_mask
    if mask is not None and len(mask) != dataset.n_samples:
        return {}
    if whole_observation:
        if len(rows) != 1:
            raise ValueError("A whole-observation plot trace requires exactly one source row")
        row = rows[0]
        return {
            "meta": {
                "workflow_observation_ref": refs[row],
                "workflow_included": bool(mask[row]) if mask is not None else True,
            }
        }
    return {
        "meta": {
            "workflow_observation_refs": [refs[row] for row in rows],
            "workflow_included": [bool(mask[row]) if mask is not None else True for row in rows],
        }
    }


def _is_numeric_array(arr: np.ndarray) -> bool:
    """Return True when an array can support numeric plotting."""
    return np.issubdtype(arr.dtype, np.number) or np.issubdtype(arr.dtype, np.bool_)


def _dataset_meta(dataset: Any) -> dict[str, Any]:
    meta = getattr(dataset, "meta", None)
    return meta if isinstance(meta, dict) else {}


def _is_score_dataset(dataset: SherpaDataset) -> bool:
    """Return True for PCA/PLS score matrices carried as feature tables."""
    meta = _dataset_meta(dataset)
    model_type = str(meta.get("type", "")).upper()
    title = str(getattr(dataset, "title", "") or "").lower()
    axis_title = str(getattr(getattr(dataset, "feature_axis", None), "title", "") or "").lower()
    if bool(meta.get("isPCA")) or model_type in {"PCA", "PLS", "PLS_DA", "SIMCA"}:
        if "score" in title or any(term in axis_title for term in ("principal component", "latent variable", "pc")):
            return True
    return "score" in title and any(term in axis_title for term in ("principal component", "latent variable", "pc"))


def _is_profile_dataset(dataset: SherpaDataset) -> bool:
    """Return True for sample-by-component profiles that should plot columns over samples."""
    meta = _dataset_meta(dataset)
    model_type = str(meta.get("type", "")).upper()
    title = str(getattr(dataset, "title", "") or "").lower()
    axis_title = str(getattr(getattr(dataset, "feature_axis", None), "title", "") or "").lower()
    return (
        "concentration profile" in title
        or "concentrations" in title
        or "eigenvalues" in title
        or (model_type.startswith("MCR") and "component" in axis_title)
        or (model_type == "EFA" and "component" in axis_title)
    )


def _looks_like_plot_payload(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    return bool(value.get("data")) and isinstance(value.get("data"), list) and isinstance(value.get("layout"), dict)


def _canonical_plot_parameters(raw: dict[str, object]) -> dict[str, object]:
    """Close the scientist-controlled presentation options."""

    allowed = {"plot_type", "colorscale", "x_axis", "y_axis", "plot_key"}
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise ValueError(f"output.plot received unknown parameters: {', '.join(unknown)}")

    plot_type = raw.get("plot_type", "spectra")
    if plot_type not in {
        "spectra",
        "contour",
        "heatmap",
        "scores",
        "biplot",
        "loadings",
        "scatter",
        "dendrogram",
        "explained_variance",
    }:
        raise ValueError("output.plot plot_type is not supported")
    colorscale = raw.get("colorscale", "Viridis")
    if colorscale not in {"Viridis", "Hot", "RdBu", "Blues", "Greys", "Jet", "Spectral"}:
        raise ValueError("output.plot colorscale is not supported")

    axes: dict[str, int] = {}
    for name, default in (("x_axis", 0), ("y_axis", 1)):
        value = raw.get(name, default)
        if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
            raise ValueError(f"output.plot {name} must be an integer")
        value = int(value)
        if not 0 <= value <= 63:
            raise ValueError(f"output.plot {name} must be between 0 and 63")
        axes[name] = value

    plot_key = raw.get("plot_key", "")
    if not isinstance(plot_key, str) or len(plot_key) > 128:
        raise ValueError("output.plot plot_key must be text no longer than 128 characters")
    return {
        "plot_type": plot_type,
        "colorscale": colorscale,
        **axes,
        "plot_key": plot_key,
    }


def _managed_plot_parameters(parameters: dict[str, object]) -> dict[str, object]:
    if parameters["plot_type"] not in {"spectra", "scores", "loadings", "explained_variance", "scatter", "dendrogram"}:
        raise ValueError("managed plots admit spectra, scores, loadings, explained variance, scatter, or dendrogram")
    if parameters["plot_key"]:
        raise ValueError("managed plots do not admit arbitrary structured plot-key selection")
    return parameters


@register_node
class PlotNode(Node):
    """
    Plot visualization node.

    Creates plot data for spectral visualization in the frontend.
    """

    metadata = NodeMetadata(
        policy=NodePolicy(
            safe_for_auto_apply=True,
            requires_human_review=False,
            data_egress_risk="none",
            offload_to_pool=False,
        ),
        node_type="output.plot",
        category="output",
        label="Plot",
        description="Create plot visualization for spectral data",
        parameters=[
            NodeParameter(
                name="plot_type",
                label="Plot Type",
                param_type="select",
                default="spectra",
                options=[
                    "spectra",
                    "contour",
                    "heatmap",
                    "scores",
                    "biplot",
                    "loadings",
                    "scatter",
                    "dendrogram",
                    "explained_variance",
                ],
                description=(
                    "Type of plot to generate. Hosted execution admits spectra, scores, loadings, explained variance, "
                    "or scatter. Plot input is bounded to 500,000 values and 2 MiB of text before expansion."
                ),
                required=False,
            ),
            NodeParameter(
                name="colorscale",
                label="Color Scale",
                param_type="select",
                default="Viridis",
                options=["Viridis", "Hot", "RdBu", "Blues", "Greys", "Jet", "Spectral"],
                description="Color scale for contour/heatmap plots",
                required=False,
            ),
            NodeParameter(
                name="x_axis",
                label="X Axis",
                param_type="number",
                default=0,
                min_value=0,
                max_value=63,
                max_value_reason="Bounds component selection to a practical visualization range.",
                description="Index or label for X axis",
                required=False,
            ),
            NodeParameter(
                name="y_axis",
                label="Y Axis",
                param_type="number",
                default=1,
                min_value=0,
                max_value=63,
                max_value_reason="Bounds component selection to a practical visualization range.",
                description="Index or label for Y axis",
                required=False,
            ),
            NodeParameter(
                name="plot_key",
                label="Structured Plot Key",
                param_type="text",
                default="",
                description=(
                    "Optional exact key selecting a plot payload from a structured input. "
                    "Hosted execution requires this field to remain blank."
                ),
                required=False,
                category="advanced",
            ),
        ],
        input_types=["SherpaDataset", "dict"],
        output_type="dict",
        input_ports=[
            PortMetadata(
                name="default",
                type_ref="spectrasherpa://types/Any/1.0",
                required=True,
                label="Input Data",
                description="Input data to process",
                variadic=True,
            ),
        ],
        output_ports=[
            PortMetadata(
                name="visualization",
                type_ref="spectrasherpa://types/Visualization/1.0",
                required=True,
                label="Plot Data",
                description="Plotly configuration and data",
            ),
        ],
        canonical_parameter_validator=_canonical_plot_parameters,
        managed_parameter_validator=_managed_plot_parameters,
    )

    def generate_python(
        self,
        inputs: Dict[str, str],
        indent: str = "    ",
        use_scp: bool = True,
    ) -> List[str]:
        """Generate a call to the same presentation authority used live."""
        input_expr = inputs.get("default", next(iter(inputs.values()), "input_data"))
        if isinstance(input_expr, list):
            input_expr = "[" + ", ".join(input_expr) + "]"
        parameters = self.metadata.canonicalize_parameters(self._resolve_params())
        return [
            f"{indent}# --- Plot ({self.node_id}) ---",
            (f"{indent}from spectra_sherpa.app.services.dag.nodes.output.plot_node import build_plot_result"),
            f"{indent}results[{self.node_id!r}] = build_plot_result(",
            f"{indent}    {input_expr}, parameters={parameters!r},",
            f"{indent})",
        ]

    async def execute(self, input_data: Any = None, default: Any = None, **kwargs: Any) -> Dict[str, Any]:
        """Generate a deterministic frontend payload through the shared authority."""
        del kwargs
        parameters = self.metadata.canonicalize_parameters(self._resolve_params())
        source = input_data if input_data is not None else default
        return build_plot_result(source, parameters=parameters)

    async def project_population(self, outputs: dict[str, Any], inputs: dict[str, Any]) -> dict[str, Any]:
        """Render one already projected observation dataset; never apply or fit a model.

        The normal visualization remains the computational result. This separate
        display companion retains the source mask, including excluded rows whose
        coordinates were explicitly supplied by an upstream projection.
        """
        if len(inputs) != 1 or next(iter(inputs)) not in {"default", "input_data"}:
            raise ValueError("Plot population projection requires one unambiguous dataset input")
        source = next(iter(inputs.values()))
        if not isinstance(source, SherpaDataset):
            raise ValueError("Plot population projection requires one typed dataset, not multiple cohorts")
        navigation = _observation_trace_metadata(source, range(source.n_samples)).get("meta")
        if navigation is None:
            raise ValueError("Plot population projection requires aligned observation references")
        included = {
            ref for ref, flag in zip(navigation["workflow_observation_refs"], navigation["workflow_included"]) if flag
        }
        # The optional dispatcher can see only a subset of incoming companion
        # ports. An aggregate/unidentified active result is not proof that this
        # single dataset owns it, even when its dimensions happen to match.
        active_refs: set[str] = set()
        for trace in outputs.get("visualization", {}).get("data", []):
            navigation_meta = trace.get("meta", {})
            if "workflow_observation_ref" in navigation_meta:
                active_refs.add(navigation_meta["workflow_observation_ref"])
            else:
                active_refs.update(navigation_meta.get("workflow_observation_refs", []))
        if not active_refs or not active_refs.issubset(included):
            raise ValueError("Plot population projection requires an aligned individual-observation result")
        return await self.execute(input_data=source)

    def _build(self, input_data: Any) -> Dict[str, Any]:
        if (
            isinstance(input_data, dict)
            and "fold_validation" in input_data
            and input_data.get("task_type") == "regression"
        ):
            return sheet_cv_presentation.plot(input_data)
        return self._build_supported(input_data)

    def _build_supported(self, input_data: Any) -> Dict[str, Any]:
        """Dispatch one supported scientific result to its presentation projection."""
        plot_type = self.parameters.get("plot_type", "spectra")
        x_axis = self.parameters.get("x_axis", 0)
        y_axis = self.parameters.get("y_axis", 1)

        if isinstance(input_data, (list, tuple)):
            if len(input_data) == 1 and isinstance(input_data[0], (SherpaDataset, dict, list, tuple, np.ndarray)):
                return self._build(input_data[0])
            if all(isinstance(item, SherpaDataset) for item in input_data):
                if plot_type != "spectra":
                    raise ValueError("multiple output.plot inputs are supported only for spectral comparison")
                return self._plot_spectral_comparison(input_data)
            if any(isinstance(item, SherpaDataset) for item in input_data):
                raise ValueError("spectral comparison inputs must all be SherpaDataset instances")

        # Handle the canonical scientific dataset directly.
        if isinstance(input_data, SherpaDataset):
            if plot_type == "biplot":
                return self._plot_biplot({"scores": input_data}, x_axis, y_axis)
            if plot_type == "scores" or (plot_type == "spectra" and _is_score_dataset(input_data)):
                return self._plot_scores({"scores": input_data}, x_axis, y_axis)
            if plot_type == "spectra" and _is_profile_dataset(input_data):
                return self._plot_profiles(input_data)
            if plot_type in ("contour", "heatmap"):
                colorscale = self.parameters.get("colorscale", "Viridis")
                return self._plot_contour(input_data, plot_type, colorscale)
            if plot_type == "scatter":
                return self._plot_scatter(input_data, x_axis, y_axis)
            return self._plot_spectra(input_data)

        # Handle dict input (e.g., from PCA node)
        if isinstance(input_data, dict):
            if input_data.get("schema_version") == regression_comparison_contract.REGRESSION_COMPARISON_SCHEMA:
                return self._plot_regression_comparison(input_data)
            plot_payload = self._select_plot_payload(input_data)
            if plot_payload is not None:
                return plot_payload
            if input_data.get("type") == "predicted_vs_actual":
                return self._plot_predicted_vs_actual(input_data)
            if input_data.get("type") == "confusion_matrix":
                return self._plot_confusion_matrix(input_data)
            if input_data.get("type") == "dendrogram":
                return self._plot_dendrogram_payload(input_data)
            if "per_feature_rmse" in input_data or "rmse_transfer" in input_data:
                return self._plot_transfer_error(input_data)
            if "scores" in input_data or "X_scores" in input_data:
                scores_payload = {
                    "scores": (
                        input_data.get("scores") if input_data.get("scores") is not None else input_data.get("X_scores")
                    ),
                    "loadings": (
                        input_data.get("loadings")
                        if input_data.get("loadings") is not None
                        else input_data.get("X_loadings")
                    ),
                }
                if plot_type == "biplot":
                    return self._plot_biplot(scores_payload, x_axis, y_axis)
                return self._plot_scores(scores_payload, x_axis, y_axis)
            if self._is_regression_cv_metrics(input_data):
                return self._plot_regression_cv_metrics(input_data)
            if "data" in input_data:
                if isinstance(input_data.get("layout"), dict):
                    return self._plot_generic(input_data)
                if isinstance(input_data.get("metadata"), dict) and input_data["metadata"].get("column_names"):
                    return self._plot_table_column(input_data)
                return self._plot_array(input_data["data"], plot_type, x_axis, y_axis)
            if isinstance(input_data.get("default"), SherpaDataset):
                return self._build(input_data["default"])
            if isinstance(input_data.get("default"), dict):
                return self._build(input_data["default"])
            for key in (
                "transformed",
                "result",
                "predictions",
                "labels",
                "cluster_assignment",
                "y_pred",
                "probabilities",
                "class_probabilities",
                "distances",
                "neighbor_indices",
                "class_distance_matrix",
            ):
                if key in input_data and input_data[key] is not None:
                    return self._plot_array(
                        input_data[key],
                        plot_type,
                        x_axis,
                        y_axis,
                        title=key.replace("_", " ").title(),
                    )

        if isinstance(input_data, (list, tuple, np.ndarray)):
            return self._plot_array(input_data, plot_type, x_axis, y_axis)

        raise ValueError("output.plot requires a supported canonical dataset or structured result payload")

    def _plot_regression_comparison(self, comparison: dict[str, Any]) -> Dict[str, Any]:
        """Render the canonical long-form regression comparison without guessing.

        A comparison is a table of row objects, not a categorical vector.  The
        former generic fallback stringified those objects and counted the
        resulting strings, producing a scientifically meaningless bar chart.
        This projection validates the closed comparison fields and preserves
        target identity, residuals, sample labels, and the 1:1 reference line.
        """

        expected_fields = {"sample", "target", "reference", "predicted", "residual", "role"}
        rows = comparison.get("data")
        if not isinstance(rows, list) or not rows:
            raise ValueError("output.plot regression comparison requires non-empty rows")

        normalized: list[dict[str, Any]] = []
        for index, row in enumerate(rows):
            if not isinstance(row, dict) or set(row) != expected_fields:
                raise ValueError(f"output.plot regression comparison row {index} has an invalid schema")
            if not all(isinstance(row[name], str) and row[name] for name in ("sample", "target", "role")):
                raise ValueError(f"output.plot regression comparison row {index} has invalid labels")
            numeric = {}
            for name in ("reference", "predicted", "residual"):
                value = row[name]
                if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
                    raise ValueError(f"output.plot regression comparison row {index} has invalid {name}")
                value = float(value)
                if not np.isfinite(value):
                    raise ValueError(f"output.plot regression comparison row {index} has non-finite {name}")
                numeric[name] = value
            normalized.append({**row, **numeric})

        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in normalized:
            grouped.setdefault(row["target"], []).append(row)
        count = len(grouped)
        if count * 2 > plot_spec_contract.MAX_CANONICAL_PLOT_TRACES:
            raise ValueError("Too many responses for a single plot. Select fewer responses.")
        meta = comparison.get("metadata") or {}
        if not isinstance(meta, dict):
            raise ValueError("Regression comparison metadata must be a mapping")
        roles = {row["role"] for row in normalized}
        role = next(iter(roles)) if len(roles) == 1 else "multiple_populations"
        context = role.replace("_", " ")
        if count == 1:
            context = f"{next(iter(grouped))} · {context}"
        layout: dict[str, Any] = {"title": f"Predicted vs Reference — {context}", "showlegend": False}
        if count > 1:
            layout["title"] = f"Predicted vs Reference<br>{context}"
            layout["height"] = 360 * count
        traces: list[dict[str, Any]] = []
        for index, (target, selected) in enumerate(grouped.items()):
            suffix = str(index + 1) if index else ""
            binding = {"xaxis": f"x{suffix}", "yaxis": f"y{suffix}"} if count > 1 else {}
            traces.append(
                {
                    **binding,
                    "x": [row["reference"] for row in selected],
                    "y": [row["predicted"] for row in selected],
                    "text": [row["sample"] for row in selected],
                    "customdata": [[row["residual"], row["role"]] for row in selected],
                    "type": "scatter",
                    "mode": "markers",
                    "marker": {"size": 8, "opacity": 0.75},
                    "name": target,
                    "hovertemplate": (
                        "Sample %{text}<br>Reference: %{x:.4f}<br>Predicted: %{y:.4f}<br>"
                        "Residual: %{customdata[0]:.4f}<br>Role: %{customdata[1]}<extra>%{fullData.name}</extra>"
                    ),
                }
            )

            values = [row[name] for row in selected for name in ("reference", "predicted")]
            low, high = min(values), max(values)
            padding = (high - low) * 0.05 or 0.1
            axis_range = [low - padding, high + padding]
            traces.append(
                {
                    **binding,
                    "x": axis_range,
                    "y": axis_range,
                    "type": "scatter",
                    "mode": "lines",
                    "line": {"color": "#94a3b8", "dash": "dash", "width": 1.5},
                    "name": "1:1 Line",
                    "showlegend": False,
                    "hoverinfo": "skip",
                }
            )
            unit = target_units.resolve_response_units(meta.get("target_names"), meta.get("target_units"), target)
            label = f"{target} ({unit.value})" if unit.value else target
            xaxis: dict[str, Any] = {"title": f"Reference — {label}", "range": axis_range, "constrain": "domain"}
            yaxis = {
                "title": f"Predicted — {label}",
                "range": axis_range,
                "scaleanchor": f"x{suffix}",
                "scaleratio": 1,
                "constrain": "domain",
            }
            if count > 1:
                # Reserve space between panels for tick labels and titles.
                step = 1 / (count - 0.25)
                xaxis.update(anchor=f"y{suffix}", automargin=True)
                yaxis.update(
                    anchor=f"x{suffix}", automargin=True, domain=[(count - index - 1) * step, 1 - index * step]
                )
            layout[f"xaxis{suffix}"] = xaxis
            layout[f"yaxis{suffix}"] = yaxis
        return {
            "visualization": {
                "plot_type": "scatter",
                "data": traces,
                "layout": layout,
                "metadata": {
                    "source_schema": regression_comparison_contract.REGRESSION_COMPARISON_SCHEMA,
                    "n_rows": len(normalized),
                    "n_targets": count,
                    "role": role,
                },
            }
        }

    def _select_plot_payload(self, input_data: dict[str, Any]) -> dict[str, Any] | None:
        """Pass through pre-built Plotly payloads from modeling/classification nodes."""
        if _looks_like_plot_payload(input_data):
            return {"visualization": self._normalize_plot_payload(input_data)}

        plots = input_data.get("plots")
        if isinstance(plots, dict):
            preferred_keys = (
                str(self.parameters.get("plot_key", "") or ""),
                "default",
                "simca_acceptance",
                "coomans",
                "t2_q",
                "scores",
                "confusion_matrix_cv",
                "confusion_matrix_train",
            )
            for key in preferred_keys:
                payload = plots.get(key) if key else None
                if _looks_like_plot_payload(payload):
                    return {"visualization": self._normalize_plot_payload(payload)}
            for payload in plots.values():
                if _looks_like_plot_payload(payload):
                    return {"visualization": self._normalize_plot_payload(payload)}

        # Some template edges pass the plots registry itself (for example
        # from_output: plots) instead of the full model dict. Treat that bare
        # registry the same way as a nested model["plots"] value.
        preferred_keys = (
            str(self.parameters.get("plot_key", "") or ""),
            "default",
            "simca_acceptance",
            "coomans",
            "t2_q",
            "scores",
            "confusion_matrix_cv",
            "confusion_matrix_train",
        )
        for key in preferred_keys:
            payload = input_data.get(key) if key else None
            if _looks_like_plot_payload(payload):
                return {"visualization": self._normalize_plot_payload(payload)}
        if any(_looks_like_plot_payload(payload) for payload in input_data.values()):
            for payload in input_data.values():
                if _looks_like_plot_payload(payload):
                    return {"visualization": self._normalize_plot_payload(payload)}

        for key in ("visualization", "plot", "figure"):
            payload = input_data.get(key)
            if _looks_like_plot_payload(payload):
                return {"visualization": self._normalize_plot_payload(payload)}

        return None

    def _normalize_plot_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(payload)
        if "plot_type" not in normalized:
            plot_type = self.parameters.get("plot_type", "plot")
            layout = normalized.get("layout")
            if plot_type == "spectra" and isinstance(layout, dict):
                title = str(layout.get("title", "")).lower()
                if "dendrogram" in title:
                    plot_type = "dendrogram"
            normalized["plot_type"] = plot_type
        return normalized

    def _plot_spectra(self, dataset: Any) -> Dict[str, Any]:
        """Generate spectra plot data, preserving axis titles from dataset."""
        from spectra_sherpa.app.lib.axes import SpectralAxis

        traces = []
        data_role = get_dataset_data_role(dataset)

        # Get x-axis data and display info from dataset (preferred property accessor)
        x_coord = dataset.feature_axis
        is_feature_table = data_role == "X_features" and not isinstance(x_coord, SpectralAxis)
        if x_coord is not None:
            axis_labels = getattr(x_coord, "labels", None)
            if is_feature_table and axis_labels is not None and len(axis_labels) == dataset.shape[-1]:
                x_data = [str(label) for label in axis_labels]
            elif x_coord.data is not None:
                x_data = x_coord.data.tolist()
            elif axis_labels is not None:
                x_data = [str(label) for label in axis_labels]
            else:
                x_data = list(range(dataset.shape[-1]))
            x_info = get_axis_display_info(x_coord)
            x_label = x_info["label"]
            should_reverse_x = False if is_feature_table else x_info["should_reverse"]
        else:
            x_data = list(range(dataset.shape[-1]))
            x_info = get_axis_display_info(None)
            x_label = "Feature" if is_feature_table else x_info["label"]
            should_reverse_x = False

        # Get y-axis title from dataset (data values title/units)
        if hasattr(dataset, "units") and dataset.units:
            y_label = str(dataset.units)
        elif hasattr(dataset, "title") and dataset.title:
            y_label = dataset.title
        else:
            y_label = "Value"

        # Configure x-axis with automatic reversal for appropriate axis types
        x_axis_config = {"title": x_label}
        if should_reverse_x:
            x_axis_config["autorange"] = "reversed"

        # Get spectral data
        data = np.array(dataset.data)
        if data.ndim == 1:
            data = data.reshape(1, -1)

        # Get sample labels from observation axis if available
        sample_labels = None
        obs_axis = dataset.get_observation_axis()
        if obs_axis is not None and getattr(obs_axis, "labels", None) is not None:
            sample_labels = list(obs_axis.labels)

        # Create trace for each spectrum/sample (cap at 50 to avoid browser overload)
        max_traces = 50
        n_samples = data.shape[0]
        if n_samples > max_traces:
            # Evenly-spaced subsample to keep representative coverage
            indices = np.linspace(0, n_samples - 1, max_traces, dtype=int)
            subsampling_warning = (
                f"Showing {max_traces} evenly spaced traces from {n_samples} samples. "
                "Use Data Table or export for the complete matrix."
            )
        else:
            indices = range(n_samples)
            subsampling_warning = None

        for i in indices:
            name = sample_labels[i] if sample_labels and i < len(sample_labels) else f"Sample {i + 1}"
            trace: dict[str, Any] = {
                "x": x_data,
                "y": data[i].tolist(),
                **_observation_trace_metadata(dataset, [int(i)], whole_observation=True),
                "type": "bar" if is_feature_table else "scatter",
                "name": name,
            }
            if not is_feature_table:
                trace["mode"] = "lines"
            traces.append(trace)

        layout: dict[str, Any] = {
            "title": dataset.title if hasattr(dataset, "title") and dataset.title else "Data Plot",
            "xaxis": x_axis_config,
            "yaxis": {"title": y_label},
        }
        if is_feature_table:
            layout["barmode"] = "group"

        metadata: dict[str, Any] = {
            "data_role": data_role,
            "n_samples": int(n_samples),
            "n_features": int(data.shape[1]),
            "shown_traces": int(len(list(indices)) if not isinstance(indices, range) else len(indices)),
        }
        if subsampling_warning:
            metadata["warning"] = subsampling_warning
            metadata["subsampled"] = True

        return {
            "visualization": {
                "plot_type": "features" if is_feature_table else "spectra",
                "data": traces,
                "layout": layout,
                "metadata": metadata,
            }
        }

    def _plot_spectral_comparison(self, sources: list[Any] | tuple[Any, ...]) -> Dict[str, Any]:
        """Compare independently bound spectral cohorts without pooling their rows."""

        datasets = list(sources)
        if not 2 <= len(datasets) <= 8:
            raise ValueError("spectral comparison requires between two and eight independent datasets")
        if not all(isinstance(dataset, SherpaDataset) for dataset in datasets):
            raise ValueError("spectral comparison inputs must all be SherpaDataset instances")
        if any(get_dataset_data_role(dataset) != "X_spectra" for dataset in datasets):
            raise ValueError("spectral comparison inputs must all have the X_spectra data role")

        first = datasets[0]
        first_axis = first.feature_axis
        if first_axis is None or first_axis.data is None:
            raise ValueError("spectral comparison requires explicit feature coordinates")
        coordinates = np.asarray(first_axis.data)
        if not np.issubdtype(coordinates.dtype, np.number) or not np.isfinite(coordinates).all():
            raise ValueError("spectral comparison feature coordinates must be finite and numeric")
        contexts: list[dict[str, Any]] = []
        labels: list[str] = []
        for index, dataset in enumerate(datasets):
            axis = dataset.feature_axis
            if axis is None or axis.data is None:
                raise ValueError(f"spectral comparison input {index} lacks feature coordinates")
            values = np.asarray(axis.data)
            if values.shape != coordinates.shape or not np.array_equal(values, coordinates):
                raise ValueError("spectral comparison inputs must have identical feature coordinates")
            if axis.units != first_axis.units or getattr(axis, "quantity", None) != getattr(
                first_axis, "quantity", None
            ):
                raise ValueError("spectral comparison inputs must have identical axis quantity and units")
            if dataset.units != first.units:
                raise ValueError("spectral comparison inputs must have identical signal units")
            matrix = np.asarray(dataset.X)
            if matrix.ndim != 2 or matrix.shape[0] < 2 or not np.isfinite(matrix).all():
                raise ValueError("each spectral comparison cohort requires at least two finite spectra")
            context = stats_summary_contract.build_dataset_source_context(dataset)
            reference = context["reference"]
            cohort = reference.get("reference.cohort")
            instrument = reference.get("reference.instrument_view")
            label_parts = [part for part in (cohort, instrument) if part]
            label = " / ".join(label_parts) or context.get("dataset_title")
            if not isinstance(label, str) or not label:
                raise ValueError(
                    "spectral comparison inputs require a bounded cohort, instrument, or dataset title label"
                )
            contexts.append(context)
            labels.append(label)

        if len(set(labels)) != len(labels):
            raise ValueError("spectral comparison inputs require distinct cohort labels")

        # Variadic port accumulation follows graph-edge order, while direct and
        # generated callers may supply a different list order. Bind presentation
        # order to scientist-visible cohort identity plus exact source identity so
        # trace colors and metadata remain stable across every execution path.
        ordered_sources = sorted(
            zip(datasets, labels, contexts, strict=True),
            key=lambda item: (
                item[1].casefold(),
                item[1],
                item[2].get("scientific_digest") or "",
                item[2]["data_fingerprint"],
            ),
        )
        datasets = [item[0] for item in ordered_sources]
        labels = [item[1] for item in ordered_sources]
        contexts = [item[2] for item in ordered_sources]

        colors = (
            (31, 119, 180),
            (255, 127, 14),
            (44, 160, 44),
            (214, 39, 40),
            (148, 103, 189),
            (140, 86, 75),
            (227, 119, 194),
            (127, 127, 127),
        )
        x_data = coordinates.tolist()
        traces: list[dict[str, Any]] = []
        cohort_metadata: list[dict[str, Any]] = []
        for index, (dataset, label, context) in enumerate(zip(datasets, labels, contexts, strict=True)):
            matrix = np.asarray(dataset.X, dtype=np.float64)
            lower = np.quantile(matrix, 0.25, axis=0)
            upper = np.quantile(matrix, 0.75, axis=0)
            mean = np.mean(matrix, axis=0)
            red, green, blue = colors[index]
            traces.extend(
                [
                    {
                        "x": x_data,
                        "y": lower.tolist(),
                        "type": "scatter",
                        "mode": "lines",
                        "line": {"color": f"rgba({red},{green},{blue},0)", "width": 0},
                        "name": f"{label} Q1",
                        "legendgroup": label,
                        "showlegend": False,
                    },
                    {
                        "x": x_data,
                        "y": upper.tolist(),
                        "type": "scatter",
                        "mode": "lines",
                        "line": {"color": f"rgba({red},{green},{blue},0)", "width": 0},
                        "fill": "tonexty",
                        "fillcolor": f"rgba({red},{green},{blue},0.18)",
                        "name": f"{label} interquartile envelope",
                        "legendgroup": label,
                        "showlegend": False,
                    },
                    {
                        "x": x_data,
                        "y": mean.tolist(),
                        "type": "scatter",
                        "mode": "lines",
                        "line": {"color": f"rgb({red},{green},{blue})", "width": 2},
                        "name": f"{label} mean",
                        "legendgroup": label,
                    },
                ]
            )
            cohort_metadata.append(
                {
                    "label": label,
                    "n_samples": dataset.n_samples,
                    "source_context": context,
                }
            )

        x_info = get_axis_display_info(first_axis)
        x_axis: dict[str, Any] = {"title": x_info["label"]}
        if x_info["should_reverse"]:
            x_axis["autorange"] = "reversed"
        return {
            "visualization": {
                "plot_type": "spectra",
                "data": traces,
                "layout": {
                    "title": "Cohort spectral comparison: mean and interquartile envelope",
                    "xaxis": x_axis,
                    "yaxis": {
                        "title": str(first.units) if first.units is not None else "Signal value (units not supplied)"
                    },
                },
                "metadata": {
                    "comparison_mode": "independent_cohort_distribution_overlay",
                    "distribution_summary": "mean_with_25th_to_75th_percentile_envelope",
                    "source_count": len(datasets),
                    "pooled_before_plot": False,
                    "signal_units": first.units,
                    "signal_units_present": first.units is not None,
                    "cohort_sources": cohort_metadata,
                },
            }
        }

    def _plot_contour(self, dataset: Any, plot_type: str, colorscale: str) -> Dict[str, Any]:
        """Generate contour/heatmap plot from SherpaDataset."""
        data = np.array(dataset.data)
        if data.ndim == 1:
            data = data.reshape(1, -1)

        # X-axis (feature axis -- wavelength, wavenumber, etc.)
        x_coord = dataset.feature_axis
        if x_coord is not None:
            x_data = x_coord.data.tolist()
            x_info = get_axis_display_info(x_coord)
            x_label = x_info["label"]
            should_reverse_x = x_info["should_reverse"]
        else:
            x_data = list(range(data.shape[1]))
            x_label = "Feature"
            should_reverse_x = False

        # Y-axis (sample axis)
        y_coord = dataset.get_observation_axis()
        if y_coord is not None and y_coord.data is not None:
            y_data = np.array(y_coord.data).tolist()
            y_info = get_axis_display_info(y_coord)
            y_label = y_info["label"]
        elif y_coord is not None and getattr(y_coord, "labels", None) is not None:
            y_data = list(range(len(y_coord.labels)))
            y_info = get_axis_display_info(y_coord)
            y_label = y_info["label"]
        else:
            y_data = list(range(data.shape[0]))
            y_label = "Sample"

        z_title = str(dataset.units) if dataset.units and str(dataset.units) != "dimensionless" else "Response"
        title = dataset.title if hasattr(dataset, "title") and dataset.title else "Data Plot"

        if plot_type == "contour":
            trace = {
                "x": x_data,
                "y": y_data,
                "z": data.tolist(),
                "type": "contour",
                "colorscale": colorscale,
                "contours": {"coloring": "heatmap", "showlabels": True},
                "colorbar": {"title": z_title},
            }
        else:
            trace = {
                "x": x_data,
                "y": y_data,
                "z": data.tolist(),
                "type": "heatmap",
                "colorscale": colorscale,
                "colorbar": {"title": z_title},
            }

        return {
            "visualization": {
                "plot_type": plot_type,
                "data": [trace],
                "layout": {
                    "title": title,
                    "xaxis": {
                        "title": x_label,
                        "autorange": "reversed" if should_reverse_x else True,
                    },
                    "yaxis": {"title": y_label},
                },
            }
        }

    def _plot_scores(self, model_data: dict, pc_x: int, pc_y: int) -> Dict[str, Any]:
        """Generate PCA scores plot data."""
        scores = model_data.get("scores")
        if scores is None:
            raise ValueError("output.plot scores presentation requires a scores payload")

        # Convert the canonical dataset payload to NumPy for plotting.
        title = "PCA Scores Plot"
        pc_labels: list[str] | None = None
        sample_labels: list[str] | None = None
        if isinstance(scores, SherpaDataset):
            title = str(getattr(scores, "title", "") or title)
            scores_array = np.array(scores.data)
            axis = scores.feature_axis
            if axis is not None:
                labels = getattr(axis, "labels", None)
                if labels is not None:
                    pc_labels = [str(v) for v in labels]
            obs_axis = scores.get_observation_axis()
            if obs_axis is not None:
                labels = getattr(obs_axis, "labels", None)
                if labels is not None:
                    sample_labels = [str(v) for v in labels]
        elif hasattr(scores, "data"):
            scores_array = np.array(scores.data)
        else:
            scores_array = np.array(scores)

        # Ensure 2D
        if scores_array.ndim == 1:
            scores_array = scores_array.reshape(-1, 1)

        n_components = scores_array.shape[1]
        pc_x = min(pc_x, n_components - 1)
        pc_y = min(pc_y, n_components - 1)
        x_label = pc_labels[pc_x] if pc_labels and len(pc_labels) > pc_x else f"PC{pc_x + 1}"
        y_label = pc_labels[pc_y] if pc_labels and len(pc_labels) > pc_y else f"PC{pc_y + 1}"

        traces: list[dict[str, Any]] = []
        target = np.asarray(scores.target) if isinstance(scores, SherpaDataset) and scores.target is not None else None
        target_context = scores.target_context if isinstance(scores, SherpaDataset) else None
        if target is not None and target.ndim == 1 and target.shape[0] == scores_array.shape[0]:
            if target_context is not None and target_context.target_type == "categorical":
                class_names = [str(value) for value in (target_context.class_names or [])]

                def _class_label(value: Any) -> str:
                    try:
                        index = int(value)
                    except (TypeError, ValueError):
                        return str(value)
                    return class_names[index] if 0 <= index < len(class_names) else str(value)

                labels = [_class_label(value) for value in target.tolist()]
                for label in dict.fromkeys(labels):
                    indices = [index for index, value in enumerate(labels) if value == label]
                    trace = {
                        **_observation_trace_metadata(scores, indices),
                        "x": scores_array[indices, pc_x].tolist(),
                        "y": scores_array[indices, pc_y].tolist(),
                        "type": "scatter",
                        "mode": "markers",
                        "marker": {"size": 8, "opacity": 0.8},
                        "name": label,
                    }
                    if sample_labels and len(sample_labels) == scores_array.shape[0]:
                        trace["text"] = [sample_labels[index] for index in indices]
                        trace["hovertemplate"] = "%{text}<br>%{x:.4g}, %{y:.4g}<extra>%{fullData.name}</extra>"
                    traces.append(trace)
            elif np.issubdtype(target.dtype, np.number) and np.isfinite(target.astype(np.float64)).all():
                target_name = str(getattr(target_context, "target_name", None) or "Response")
                trace = {
                    **_observation_trace_metadata(scores, range(scores_array.shape[0])),
                    "x": scores_array[:, pc_x].tolist(),
                    "y": scores_array[:, pc_y].tolist(),
                    "type": "scatter",
                    "mode": "markers",
                    "marker": {
                        "size": 8,
                        "color": target.astype(np.float64).tolist(),
                        "colorscale": "Viridis",
                        "showscale": True,
                        "colorbar": {"title": target_name},
                    },
                    "name": target_name,
                }
                if sample_labels and len(sample_labels) == scores_array.shape[0]:
                    trace["text"] = sample_labels
                    trace["hovertemplate"] = (
                        f"%{{text}}<br>%{{x:.4g}}, %{{y:.4g}}<br>{target_name}: %{{marker.color:.4g}}<extra></extra>"
                    )
                traces.append(trace)
        if not traces:
            trace = {
                **_observation_trace_metadata(scores, range(scores_array.shape[0])),
                "x": scores_array[:, pc_x].tolist(),
                "y": scores_array[:, pc_y].tolist(),
                "type": "scatter",
                "mode": "markers",
                "marker": {"size": 8, "color": "#3b82f6"},
                "name": "Scores",
            }
            if sample_labels and len(sample_labels) == scores_array.shape[0]:
                trace["text"] = sample_labels
                trace["hovertemplate"] = "%{text}<br>%{x:.4g}, %{y:.4g}<extra></extra>"
            traces.append(trace)

        return {
            "visualization": {
                "plot_type": "scores",
                "data": traces,
                "layout": {
                    "title": title,
                    "xaxis": {"title": x_label},
                    "yaxis": {"title": y_label},
                    "showlegend": len(traces) > 1,
                },
            }
        }

    def _plot_profiles(self, dataset: SherpaDataset) -> Dict[str, Any]:
        """Plot sample-by-component profiles with components as traces."""
        data = np.asarray(dataset.data, dtype=np.float64)
        if data.ndim == 1:
            data = data.reshape(-1, 1)

        obs_axis = dataset.get_observation_axis()
        if obs_axis is not None and getattr(obs_axis, "data", None) is not None:
            x_values = np.asarray(obs_axis.data).tolist()
            x_title = str(getattr(obs_axis, "title", "") or "Sample")
        elif obs_axis is not None and getattr(obs_axis, "labels", None) is not None:
            x_values = [str(v) for v in obs_axis.labels]
            x_title = str(getattr(obs_axis, "title", "") or "Sample")
        else:
            x_values = list(range(1, data.shape[0] + 1))
            x_title = "Sample"

        feature_axis = dataset.feature_axis
        labels = None
        if feature_axis is not None and getattr(feature_axis, "labels", None) is not None:
            labels = [str(v) for v in feature_axis.labels]
        elif feature_axis is not None and getattr(feature_axis, "data", None) is not None:
            labels = [str(v) for v in np.asarray(feature_axis.data).tolist()]

        traces: list[dict[str, Any]] = []
        for col in range(min(data.shape[1], 50)):
            name = labels[col] if labels and col < len(labels) else f"Component {col + 1}"
            traces.append(
                {
                    "x": x_values,
                    "y": data[:, col].tolist(),
                    **_observation_trace_metadata(dataset, range(data.shape[0])),
                    "type": "scatter",
                    "mode": "lines+markers" if data.shape[0] <= 100 else "lines",
                    "name": name,
                }
            )

        return {
            "visualization": {
                "plot_type": "profiles",
                "data": traces,
                "layout": {
                    "title": str(getattr(dataset, "title", "") or "Profiles"),
                    "xaxis": {"title": x_title},
                    "yaxis": self._profile_yaxis(dataset),
                },
                "metadata": {"n_samples": int(data.shape[0]), "n_profiles": int(data.shape[1])},
            }
        }

    def _profile_yaxis(self, dataset: SherpaDataset) -> dict[str, Any]:
        title = str(getattr(dataset, "units", "") or "Value")
        dataset_title = str(getattr(dataset, "title", "") or "").lower()
        meta_type = str(_dataset_meta(dataset).get("type", "")).upper()
        axis: dict[str, Any] = {"title": title}
        if meta_type == "EFA" or "eigenvalue" in dataset_title or "eigenvalue" in title.lower():
            axis["type"] = "log"
        return axis

    def _plot_table_column(self, table: dict[str, Any]) -> Dict[str, Any]:
        """Display one retained table column against original one-based row index."""
        names = table["metadata"]["column_names"]
        rows = table["data"]
        key = self.parameters.get("plot_key", "")
        name = key.removeprefix("column:") if key.startswith("column:") else names[0]
        if name not in names:
            raise ValueError(f"Table column {name!r} is not present")
        index = names.index(name)
        values = [row.get(name) if isinstance(row, dict) else row[index] for row in rows]
        structured = any(isinstance(value, (dict, list, tuple)) for value in values)
        categorical = any(isinstance(value, (str, bool)) for value in values)
        values = [
            (
                None
                if structured or value is None or (isinstance(value, (int, float)) and not np.isfinite(value))
                else str(value) if categorical else value
            )
            for value in values
        ]
        unit = table["metadata"].get("column_units", {}).get(name)
        title = f"{name} ({unit})" if unit else name
        notice = (
            "Nested records or lists cannot be plotted as scalar values; inspect Data Table."
            if structured
            else (
                "No observed values in this column (all values are missing)."
                if all(value is None for value in values)
                else None
            )
        )
        layout = {"title": title, "xaxis": {"title": "Row index"}, "yaxis": {"title": title}}
        if categorical:
            layout["yaxis"]["type"] = "category"
        if notice:
            layout["annotations"] = [
                {"text": notice, "xref": "paper", "yref": "paper", "x": 0.5, "y": 0.5, "showarrow": False}
            ]
        return {
            "visualization": {
                "plot_type": "scatter",
                "data": [
                    {
                        "type": "scatter",
                        "mode": "markers",
                        "name": name,
                        "x": list(range(1, len(rows) + 1)),
                        "y": values,
                        "connectgaps": False,
                    }
                ],
                "layout": layout,
            }
        }

    def _plot_array(
        self,
        values: Any,
        plot_type: str,
        x_axis: int,
        y_axis: int,
        title: str = "Array Output",
    ) -> Dict[str, Any]:
        """Plot generic numeric matrices or categorical vectors from model outputs."""
        arr = np.asarray(values)
        if arr.size == 0:
            raise ValueError("output.plot requires non-empty values")

        if not _is_numeric_array(arr):
            return self._plot_categorical_vector(arr, title=title)

        if plot_type == "explained_variance":
            return self._plot_explained_variance(arr)

        numeric = arr.astype(np.float64, copy=False)
        if numeric.ndim == 0:
            numeric = numeric.reshape(1, 1)
        elif numeric.ndim == 1:
            numeric = numeric.reshape(-1, 1)
        elif numeric.ndim != 2:
            raise ValueError("output.plot requires a scalar, vector, or two-dimensional numeric matrix")
        if not np.isfinite(numeric).all():
            raise ValueError("output.plot requires finite numeric values")

        if plot_type in ("contour", "heatmap") and numeric.shape[0] > 1 and numeric.shape[1] > 1:
            trace_type = "contour" if plot_type == "contour" else "heatmap"
            return {
                "visualization": {
                    "plot_type": trace_type,
                    "data": [
                        {
                            "x": list(range(numeric.shape[1])),
                            "y": list(range(numeric.shape[0])),
                            "z": numeric.tolist(),
                            "type": trace_type,
                            "colorscale": self.parameters.get("colorscale", "Viridis"),
                        }
                    ],
                    "layout": {
                        "title": title,
                        "xaxis": {"title": "Feature"},
                        "yaxis": {"title": "Sample"},
                    },
                }
            }

        if plot_type in ("scatter", "scores") and numeric.shape[1] > 1:
            x_idx = min(max(0, int(x_axis)), numeric.shape[1] - 1)
            y_idx = min(max(0, int(y_axis)), numeric.shape[1] - 1)
            return {
                "visualization": {
                    "plot_type": "scatter",
                    "data": [
                        {
                            "x": numeric[:, x_idx].tolist(),
                            "y": numeric[:, y_idx].tolist(),
                            "type": "scatter",
                            "mode": "markers",
                            "marker": {"size": 8, "color": "#3b82f6"},
                            "name": title,
                        }
                    ],
                    "layout": {
                        "title": title,
                        "xaxis": {"title": f"Column {x_idx + 1}"},
                        "yaxis": {"title": f"Column {y_idx + 1}"},
                    },
                }
            }

        traces: list[dict[str, Any]] = []
        x_values = list(range(numeric.shape[0]))
        for col in range(min(numeric.shape[1], 20)):
            traces.append(
                {
                    "x": x_values,
                    "y": numeric[:, col].tolist(),
                    "type": "scatter",
                    "mode": "lines+markers" if numeric.shape[0] <= 100 else "lines",
                    "name": "Value" if numeric.shape[1] == 1 else f"Column {col + 1}",
                }
            )
        return {
            "visualization": {
                "plot_type": "line",
                "data": traces,
                "layout": {
                    "title": title,
                    "xaxis": {"title": "Index"},
                    "yaxis": {"title": "Value"},
                },
            }
        }

    def _plot_explained_variance(self, values: Any) -> Dict[str, Any]:
        """Render individual and cumulative PCA variance as a scree plot."""

        variance = np.asarray(values, dtype=np.float64)
        if variance.ndim == 2 and 1 in variance.shape:
            variance = variance.reshape(-1)
        if variance.ndim != 1 or variance.size == 0 or not np.isfinite(variance).all():
            raise ValueError("explained variance requires one finite component vector")
        if np.any(variance < 0):
            raise ValueError("explained variance cannot contain negative values")
        percent = variance * 100.0 if float(np.max(variance)) <= 1.0 + 1e-12 else variance
        cumulative = np.cumsum(percent)
        labels = [f"PC{index + 1}" for index in range(variance.size)]
        return {
            "visualization": {
                "plot_type": "explained_variance",
                "data": [
                    {
                        "x": labels,
                        "y": percent.tolist(),
                        "type": "bar",
                        "name": "Individual variance",
                        "marker": {"color": "#2563eb"},
                        "hovertemplate": "%{x}: %{y:.1f}%<extra>Individual variance</extra>",
                    },
                    {
                        "x": labels,
                        "y": cumulative.tolist(),
                        "type": "scatter",
                        "mode": "lines+markers",
                        "name": "Cumulative variance",
                        "line": {"color": "#b45309", "width": 2},
                        "marker": {"size": 7},
                        "hovertemplate": "%{x}: %{y:.1f}%<extra>Cumulative variance</extra>",
                    },
                ],
                "layout": {
                    "title": "PCA Explained Variance",
                    "xaxis": {"title": "Principal Component"},
                    "yaxis": {"title": "Explained Variance (%)", "range": [0, 105]},
                    "barmode": "overlay",
                    "legend": {"orientation": "h"},
                },
            }
        }

    def _plot_transfer_error(self, diagnostics: dict[str, Any]) -> Dict[str, Any]:
        """Plot calibration-transfer RMSE diagnostics instead of a blank dict fallback."""
        per_feature = diagnostics.get("per_feature_rmse")
        traces: list[dict[str, Any]] = []
        if isinstance(per_feature, list) and per_feature:
            traces.append(
                {
                    "x": list(range(1, len(per_feature) + 1)),
                    "y": [float(value) for value in per_feature],
                    "type": "scatter",
                    "mode": "lines",
                    "name": "Per-feature RMSE",
                }
            )

        summary_values: list[float] = []
        summary_labels: list[str] = []
        for key, label in (
            ("rmse_transfer", "Transfer RMSE"),
            ("max_error", "Max Error"),
        ):
            value = diagnostics.get(key)
            if isinstance(value, (int, float, np.integer, np.floating)) and np.isfinite(float(value)):
                summary_labels.append(label)
                summary_values.append(float(value))
        if summary_values:
            traces.append(
                {
                    "x": summary_labels,
                    "y": summary_values,
                    "type": "bar",
                    "name": "Summary",
                    "yaxis": "y2" if per_feature else "y",
                }
            )

        layout: dict[str, Any] = {
            "title": "Calibration Transfer Error",
            "xaxis": {"title": "Feature"},
            "yaxis": {"title": "RMSE"},
        }
        if per_feature and summary_values:
            layout["yaxis2"] = {
                "title": "Summary Error",
                "overlaying": "y",
                "side": "right",
            }

        return {
            "visualization": {
                "plot_type": "transfer_error",
                "data": traces,
                "layout": layout,
                "metadata": {
                    "rmse_transfer": diagnostics.get("rmse_transfer"),
                    "max_error": diagnostics.get("max_error"),
                    "n_features": diagnostics.get("n_features"),
                    "n_transfer_samples": diagnostics.get("n_transfer_samples"),
                },
            }
        }

    def _plot_categorical_vector(self, values: np.ndarray, title: str = "Categorical Output") -> Dict[str, Any]:
        """Plot class/cluster labels as a count bar chart."""
        labels = [str(v) for v in values.reshape(-1).tolist()]
        uniques, counts = np.unique(np.asarray(labels, dtype=object), return_counts=True)
        order = np.argsort(counts)[::-1]
        x_values = [str(uniques[i]) for i in order]
        y_values = [int(counts[i]) for i in order]
        return {
            "visualization": {
                "plot_type": "bar",
                "data": [
                    {
                        "x": x_values,
                        "y": y_values,
                        "type": "bar",
                        "name": "Count",
                    }
                ],
                "layout": {
                    "title": title,
                    "xaxis": {"title": "Label"},
                    "yaxis": {"title": "Count"},
                },
            }
        }

    def _plot_biplot(self, model_data: dict, pc_x: int, pc_y: int) -> Dict[str, Any]:
        """Generate PCA biplot data (scores + scaled loading vectors)."""
        scores = model_data.get("scores")
        loadings = model_data.get("loadings")
        if scores is None:
            raise ValueError("output.plot biplot requires a scores payload")

        if isinstance(scores, SherpaDataset):
            scores_array = np.array(scores.data)
        else:
            scores_array = np.array(scores)
        if scores_array.ndim == 1:
            scores_array = scores_array.reshape(-1, 1)
        if scores_array.size == 0:
            raise ValueError("output.plot biplot requires non-empty scores")

        n_components = scores_array.shape[1]
        pc_x = min(max(0, pc_x), max(0, n_components - 1))
        pc_y = min(max(0, pc_y), max(0, n_components - 1))
        if n_components == 1:
            pc_y = pc_x

        scores_x = scores_array[:, pc_x].astype(float)
        scores_y = scores_array[:, pc_y].astype(float)
        traces: list[dict[str, Any]] = [
            {
                **_observation_trace_metadata(scores, range(scores_array.shape[0])),
                "x": scores_x.tolist(),
                "y": scores_y.tolist(),
                "type": "scatter",
                "mode": "markers",
                "marker": {"size": 8, "color": "#60a5fa", "opacity": 0.8, "line": {"width": 1, "color": "#1d4ed8"}},
                "name": "Scores",
            }
        ]

        if loadings is not None:
            if isinstance(loadings, SherpaDataset):
                loadings_array = np.array(loadings.data)
            else:
                loadings_array = np.array(loadings)

            if loadings_array.ndim == 2 and loadings_array.size > 0:
                # PCA loadings are typically [n_components, n_features].
                if loadings_array.shape[0] > loadings_array.shape[1]:
                    loadings_array = loadings_array.T

                if loadings_array.shape[0] > max(pc_x, pc_y):
                    vec_x = loadings_array[pc_x, :].astype(float)
                    vec_y = loadings_array[pc_y, :].astype(float)
                    norms = np.hypot(vec_x, vec_y)
                    valid = np.isfinite(vec_x) & np.isfinite(vec_y)
                    if np.any(valid):
                        valid_idx = np.where(valid)[0]
                        ranked = valid_idx[np.argsort(norms[valid_idx])[::-1]]
                        selected = ranked[: min(80, ranked.shape[0])]

                        if selected.size > 0:
                            max_score_x = max(float(np.max(np.abs(scores_x))), 1e-12)
                            max_score_y = max(float(np.max(np.abs(scores_y))), 1e-12)
                            max_load_x = max(float(np.max(np.abs(vec_x[selected]))), 1e-12)
                            max_load_y = max(float(np.max(np.abs(vec_y[selected]))), 1e-12)
                            scale = 0.82 * min(max_score_x / max_load_x, max_score_y / max_load_y)

                            lines_x: list[float | None] = []
                            lines_y: list[float | None] = []
                            points_x: list[float] = []
                            points_y: list[float] = []
                            labels: list[str] = []
                            customdata: list[list[float | str]] = []

                            labeled = set(selected[: min(24, selected.size)])
                            for idx in selected:
                                sx = float(vec_x[idx] * scale)
                                sy = float(vec_y[idx] * scale)
                                lines_x.extend([0.0, sx, None])
                                lines_y.extend([0.0, sy, None])
                                points_x.append(sx)
                                points_y.append(sy)
                                labels.append(f"F{idx + 1}" if idx in labeled else "")
                                customdata.append([f"Feature {idx + 1}", float(vec_x[idx]), float(vec_y[idx])])

                            traces.append(
                                {
                                    "x": lines_x,
                                    "y": lines_y,
                                    "type": "scatter",
                                    "mode": "lines",
                                    "line": {"color": "#f59e0b", "width": 1.6},
                                    "name": "Loadings",
                                    "hoverinfo": "skip",
                                }
                            )
                            traces.append(
                                {
                                    "x": points_x,
                                    "y": points_y,
                                    "type": "scatter",
                                    "mode": "markers+text",
                                    "text": labels,
                                    "textposition": "top center",
                                    "textfont": {"size": 10, "color": "#92400e"},
                                    "marker": {"size": 6, "color": "#f97316", "line": {"width": 1, "color": "#7c2d12"}},
                                    "customdata": customdata,
                                    "hovertemplate": (
                                        "%%{customdata[0]}<br>"
                                        "PC%d loading: %%{customdata[1]:.3f}<br>"
                                        "PC%d loading: %%{customdata[2]:.3f}"
                                        "<extra></extra>"
                                    )
                                    % (pc_x + 1, pc_y + 1),
                                    "showlegend": False,
                                }
                            )

        return {
            "visualization": {
                "plot_type": "biplot",
                "data": traces,
                "layout": {
                    "title": "PCA Biplot",
                    "xaxis": {"title": f"PC{pc_x + 1} (scores)", "zeroline": True, "zerolinecolor": "#94a3b8"},
                    "yaxis": {"title": f"PC{pc_y + 1} (scores)", "zeroline": True, "zerolinecolor": "#94a3b8"},
                    "hovermode": "closest",
                },
            }
        }

    def _plot_scatter(self, dataset: SherpaDataset, x_col: int, y_col: int) -> Dict[str, Any]:
        """Generate a scatter plot of two dataset columns (features).

        Uses ``x_axis`` and ``y_axis`` parameters to select which feature
        columns to plot.  When the dataset carries a target vector, each
        class is drawn as a separate trace with a distinct colour.
        """
        data = np.array(dataset.data, dtype=np.float64)
        n_features = data.shape[-1]

        x_col = min(int(x_col), n_features - 1)
        y_col = min(int(y_col), n_features - 1)

        # Resolve axis labels from feature_axis or fallback to index
        feature_axis = dataset.feature_axis
        if (
            feature_axis is not None
            and feature_axis.labels is not None
            and len(feature_axis.labels) > max(x_col, y_col)
        ):
            x_label = str(feature_axis.labels[x_col])
            y_label = str(feature_axis.labels[y_col])
        elif (
            feature_axis is not None
            and feature_axis.values is not None
            and len(feature_axis.values) > max(x_col, y_col)
        ):
            x_label = str(feature_axis.values[x_col])
            y_label = str(feature_axis.values[y_col])
        else:
            x_label = f"Feature {x_col}"
            y_label = f"Feature {y_col}"

        # Check for target-based coloring
        target = dataset.target
        traces: List[Dict[str, Any]] = []

        if target is not None:
            # Resolve class names
            tc = dataset.target_context
            class_names = tc.class_names if tc and tc.class_names else None
            target_names = tc.target_names if tc and tc.target_names else None

            unique_targets = np.unique(target)
            colors = [
                "#3b82f6",
                "#ef4444",
                "#22c55e",
                "#f59e0b",
                "#8b5cf6",
                "#ec4899",
                "#06b6d4",
                "#f97316",
                "#14b8a6",
                "#6366f1",
            ]

            for i, t_val in enumerate(unique_targets):
                mask = target == t_val
                # Determine label
                if class_names and int(t_val) < len(class_names):
                    label = class_names[int(t_val)]
                elif target_names and len(target_names) == 1:
                    label = f"{target_names[0]}={t_val}"
                else:
                    label = str(t_val)

                traces.append(
                    {
                        **_observation_trace_metadata(dataset, np.flatnonzero(mask).tolist()),
                        "x": data[mask, x_col].tolist(),
                        "y": data[mask, y_col].tolist(),
                        "type": "scatter",
                        "mode": "markers",
                        "marker": {"size": 8, "color": colors[i % len(colors)]},
                        "name": label,
                    }
                )
        else:
            traces.append(
                {
                    **_observation_trace_metadata(dataset, range(data.shape[0])),
                    "x": data[:, x_col].tolist(),
                    "y": data[:, y_col].tolist(),
                    "type": "scatter",
                    "mode": "markers",
                    "marker": {"size": 8, "color": "#3b82f6"},
                    "name": "Samples",
                }
            )

        return {
            "visualization": {
                "plot_type": "scatter",
                "data": traces,
                "layout": {
                    "title": f"Scatter: {x_label} vs {y_label}",
                    "xaxis": {"title": x_label},
                    "yaxis": {"title": y_label},
                    "hovermode": "closest",
                },
            }
        }

    def _plot_generic(self, data: dict) -> Dict[str, Any]:
        """Generate generic plot from data dict."""
        if not _looks_like_plot_payload(data):
            raise ValueError("output.plot pre-rendered payload requires non-empty data and a layout mapping")
        plot_type = data.get("plot_type") or data.get("type") or "generic"
        layout = data.get("layout", {})
        if plot_type == "generic" and isinstance(layout, dict) and "dendrogram" in str(layout.get("title", "")).lower():
            plot_type = "dendrogram"
        return {
            "visualization": {
                "plot_type": plot_type,
                "data": data.get("data", []),
                "layout": layout,
            }
        }

    def _plot_dendrogram_payload(self, data: dict) -> Dict[str, Any]:
        """Pass through an already-renderable dendrogram payload."""
        if "data" in data and "layout" in data:
            return self._plot_generic({**data, "plot_type": "dendrogram"})
        raise ValueError("output.plot dendrogram requires explicit data and layout")

    @staticmethod
    def _is_regression_cv_metrics(data: dict[str, Any]) -> bool:
        meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
        return meta.get("type") == "RegressionCV" or any(
            key in data for key in ("rmsecv", "r2_cv", "q2", "per_fold_n_selected", "per_fold_mse")
        )

    def _plot_regression_cv_metrics(self, data: dict[str, Any]) -> Dict[str, Any]:
        """Render fold behavior without putting incompatible metrics on one axis."""
        traces: list[dict[str, Any]] = []
        fold_mse = data.get("per_fold_mse")
        if isinstance(fold_mse, list) and fold_mse:
            fold_rmse = [float(np.sqrt(float(value))) for value in fold_mse]
            traces.append(
                {
                    "x": list(range(1, len(fold_rmse) + 1)),
                    "y": fold_rmse,
                    "type": "scatter",
                    "mode": "lines+markers",
                    "name": "Outer-fold RMSE",
                }
            )

        fold_selected = data.get("per_fold_n_selected")
        if isinstance(fold_selected, list) and fold_selected:
            traces.append(
                {
                    "x": list(range(1, len(fold_selected) + 1)),
                    "y": [float(v) for v in fold_selected],
                    "type": "scatter",
                    "mode": "lines+markers",
                    "name": "Variables Selected",
                    "yaxis": "y2",
                }
            )

        if not traces:
            error_keys = (("RMSECV", "rmsecv"), ("SEP", "sep"), ("Bias", "bias"))
            error_values = [
                (label, float(data[key]))
                for label, key in error_keys
                if isinstance(data.get(key), (int, float)) and np.isfinite(float(data[key]))
            ]
            if error_values:
                traces.append(
                    {
                        "x": [label for label, _ in error_values],
                        "y": [value for _, value in error_values],
                        "type": "bar",
                        "name": "Error statistics",
                    }
                )

        summary_labels = (
            ("RMSECV", "rmsecv"),
            ("R² CV", "r2_cv"),
            ("Q²", "q2"),
            ("SEP", "sep"),
            ("Bias", "bias"),
            ("RER", "rer"),
        )
        summary = [
            f"{label} {float(data[key]):.4g}"
            for label, key in summary_labels
            if isinstance(data.get(key), (int, float)) and np.isfinite(float(data[key]))
        ]

        layout: dict[str, Any] = {
            "title": f"Nested CV Metrics ({data.get('selection_method', 'selection')})",
            "xaxis": {"title": "Outer Fold", "dtick": 1},
            "yaxis": {"title": "Outer-fold RMSE", "rangemode": "tozero"},
            "margin": {"t": 105},
        }
        if fold_selected:
            layout["yaxis2"] = {
                "title": "Variables Selected",
                "overlaying": "y",
                "side": "right",
                "rangemode": "tozero",
            }
        if summary:
            layout["annotations"] = [
                {
                    "xref": "paper",
                    "yref": "paper",
                    "x": 0,
                    "y": 1.16,
                    "xanchor": "left",
                    "yanchor": "bottom",
                    "showarrow": False,
                    "text": " · ".join(summary),
                }
            ]

        return {
            "visualization": {
                "plot_type": "metrics",
                "data": traces,
                "layout": layout,
                "metadata": {"type": "RegressionCV"},
            }
        }

    def _plot_predicted_vs_actual(self, data: dict) -> Dict[str, Any]:
        """Generate a regression holdout scatter plot.

        Accepts two payload shapes from HoldoutEvaluation:

        * Single-target (legacy):
          ``{"data": [[actual, predicted], ...], "type": "predicted_vs_actual"}``
        * Multi-target PLS2:
          ``{"series": [{"name": str, "actual": [...], "predicted": [...]}],
             "type": "predicted_vs_actual"}``

        Multi-target renders each target as its own marker series on shared
        axes.  Targets may have different units, so the 45° ideal line is
        drawn from the combined min/max as a visual anchor only — judge
        goodness of fit per-series, not globally.
        """
        colors = [
            "#3b82f6",
            "#ef4444",
            "#22c55e",
            "#f59e0b",
            "#8b5cf6",
            "#ec4899",
            "#06b6d4",
            "#f97316",
        ]

        series_payload = data.get("series")
        if isinstance(series_payload, list) and series_payload:
            traces: list[dict] = []
            all_actual: list[float] = []
            all_predicted: list[float] = []
            for idx, s in enumerate(series_payload):
                if not isinstance(s, dict):
                    continue
                name = str(s.get("name", "Target"))
                color = colors[idx % len(colors)]
                series_actual = [float(v) for v in s.get("actual", [])]
                series_predicted = [float(v) for v in s.get("predicted", [])]
                train_actual = [float(v) for v in s.get("train_actual", [])]
                train_predicted = [float(v) for v in s.get("train_predicted", [])]
                if train_actual and train_predicted:
                    traces.append(
                        {
                            "x": train_actual,
                            "y": train_predicted,
                            "type": "scatter",
                            "mode": "markers",
                            "name": f"{name} train",
                            "marker": {"color": color, "size": 7, "symbol": "circle-open"},
                        }
                    )
                    all_actual.extend(train_actual)
                    all_predicted.extend(train_predicted)
                if series_actual and series_predicted:
                    traces.append(
                        {
                            "x": series_actual,
                            "y": series_predicted,
                            "type": "scatter",
                            "mode": "markers",
                            "name": f"{name} test",
                            "marker": {"color": color, "size": 8, "symbol": "circle"},
                        }
                    )
                    all_actual.extend(series_actual)
                    all_predicted.extend(series_predicted)

            if all_actual and all_predicted:
                lo = min(min(all_actual), min(all_predicted))
                hi = max(max(all_actual), max(all_predicted))
            else:
                lo, hi = 0.0, 1.0
            traces.append(
                {
                    "x": [lo, hi],
                    "y": [lo, hi],
                    "type": "scatter",
                    "mode": "lines",
                    "name": "Ideal",
                    "line": {"dash": "dash", "color": "#888"},
                }
            )

            # When HoldoutEvaluation resolved real reference property names
            # (via its ``context`` port), incorporate them into the axis
            # titles so the plot is self-describing.  Falls back to generic
            # "Predicted" labels when the metadata carries Target_1..N.
            metadata = data.get("metadata") or {}
            raw_names = metadata.get("target_names")
            if isinstance(raw_names, list):
                name_list = [str(n) for n in raw_names if n]
            else:
                name_list = []
            has_real_names = bool(name_list) and not all(str(n).startswith("Target_") for n in name_list)
            if has_real_names:
                joined = ", ".join(name_list)
                title_text = f"Predicted vs Actual \u2014 {joined}"
                y_title = f"Predicted ({joined})"
            else:
                title_text = "Predicted vs Actual (per target)"
                y_title = "Predicted"
            return {
                "visualization": {
                    "plot_type": "scatter",
                    "data": traces,
                    "layout": {
                        "title": title_text,
                        "xaxis": {"title": "Actual"},
                        "yaxis": {"title": y_title},
                        "showlegend": True,
                    },
                }
            }

        # Legacy single-target path.
        pairs = np.asarray(data.get("data", []), dtype=np.float64)
        if pairs.ndim == 1:
            pairs = pairs.reshape(-1, 2) if pairs.size else np.zeros((0, 2))

        actual = pairs[:, 0].tolist() if pairs.shape[1] >= 1 else []
        predicted = pairs[:, 1].tolist() if pairs.shape[1] >= 2 else []
        metadata = data.get("metadata") or {}
        train_payload = metadata.get("train") if isinstance(metadata, dict) else None
        train_pairs_raw = train_payload.get("data") if isinstance(train_payload, dict) else []
        train_pairs = np.asarray(train_pairs_raw or [], dtype=np.float64)
        if train_pairs.ndim == 1:
            train_pairs = train_pairs.reshape(-1, 2) if train_pairs.size else np.zeros((0, 2))
        train_actual = train_pairs[:, 0].tolist() if train_pairs.shape[1] >= 1 else []
        train_predicted = train_pairs[:, 1].tolist() if train_pairs.shape[1] >= 2 else []
        if actual and predicted:
            all_actual = actual + train_actual
            all_predicted = predicted + train_predicted
            lo = min(min(all_actual), min(all_predicted))
            hi = max(max(all_actual), max(all_predicted))
        else:
            lo, hi = 0.0, 1.0

        traces = []
        if train_actual and train_predicted:
            traces.append(
                {
                    "x": train_actual,
                    "y": train_predicted,
                    "type": "scatter",
                    "mode": "markers",
                    "name": "Train",
                    "marker": {"color": "#3b82f6", "size": 7, "symbol": "circle-open"},
                }
            )
        traces.extend(
            [
                {
                    "x": actual,
                    "y": predicted,
                    "type": "scatter",
                    "mode": "markers",
                    "name": "Test",
                    "marker": {"color": "#3b82f6", "size": 8, "symbol": "circle"},
                },
                {
                    "x": [lo, hi],
                    "y": [lo, hi],
                    "type": "scatter",
                    "mode": "lines",
                    "name": "Ideal",
                },
            ]
        )

        return {
            "visualization": {
                "plot_type": "scatter",
                "data": traces,
                "layout": {
                    "title": "Predicted vs Actual",
                    "xaxis": {"title": "Actual"},
                    "yaxis": {"title": "Predicted"},
                    "showlegend": bool(train_actual and train_predicted),
                },
            }
        }

    def _plot_confusion_matrix(self, data: dict) -> Dict[str, Any]:
        """Generate a confusion-matrix heatmap."""
        matrix = np.asarray(data.get("data", []), dtype=np.float64)
        if matrix.ndim == 1:
            matrix = matrix.reshape(1, -1)

        x_labels = list(range(matrix.shape[1]))
        y_labels = list(range(matrix.shape[0]))
        metadata = data.get("metadata") or {}
        if isinstance(metadata, dict) and matrix.shape[0] == matrix.shape[1]:
            # The canonical evaluator names this field ``labels``. Older plot
            # producers use ``classes``; retain that spelling as a fallback.
            for key in ("labels", "classes"):
                classes = metadata.get(key)
                if isinstance(classes, list) and len(classes) == matrix.shape[0]:
                    x_labels = classes
                    y_labels = classes
                    break

        return {
            "visualization": {
                "plot_type": "heatmap",
                "data": [
                    {
                        "x": x_labels,
                        "y": y_labels,
                        "z": matrix.tolist(),
                        "type": "heatmap",
                        "colorscale": "Viridis",
                    }
                ],
                "layout": {
                    "title": "Confusion Matrix",
                    "xaxis": {"title": "Predicted Class"},
                    "yaxis": {"title": "True Class"},
                },
            }
        }


def build_plot_result(input_data: Any, *, parameters: dict[str, object] | None = None) -> dict[str, Any]:
    """Return the sole live/generated presentation payload for ``output.plot``."""

    canonical = PlotNode.metadata.canonicalize_parameters(parameters or {})
    presentation_limits.require_bounded_presentation(input_data, surface="Plot", max_values=500_000)
    node = PlotNode("canonical-plot-authority", canonical)
    projection = node._build(input_data)
    visualization = projection.get("visualization")
    if not isinstance(visualization, dict):
        raise ValueError("output.plot did not produce a visualization projection")
    return {"visualization": canonical_plot_spec_from_projection(visualization).as_dict()}


bind_stable_execution_contract(
    PlotNode,
    runtime_family=RuntimeFamily.SHERPA_NATIVE,
    lifecycle_kind=LifecycleKind.STATELESS_TRANSFORM,
    implementation_id="spectrasherpa.output.plot",
    implementation_version="2.3.0",
    implementation_modules=(
        comparison_identity,
        sample_identity,
        presentation_limits,
        sheet_cv_presentation,
        plot_spec_contract,
        regression_comparison_contract,
        stats_summary_contract,
        target_units,
    ),
    implementation_distributions=("numpy",),
    runtime_requirements=(("numpy", "1.26.4"),),
    required_worker_capabilities=(WorkerCapability.READ_DATASET,),
    managed_optimization_eligibility=(ManagedOptimizationEligibility.LOCAL,),
    sample_effect="filters_samples",
    feature_effect="preserves_features",
    axis_effect="preserves_axis",
    unit_effect="preserves_units",
    resource_hints={"timeout_seconds": 10, "cpu_seconds": 5, "memory_bytes": 536_870_912},
    license_id="Apache-2.0",
    help_reference="docs/nodes/output.md",
)


__all__ = ["PlotNode", "build_plot_result"]
