"""Wire compatibility for fixed-project adapters with closed v0.7.8 output schemas."""

from typing import Any

SCHEMA_HEADER = "X-Sherpa-Inspection-Schema"
CURRENT_SCHEMA = "2"


def legacy_response(operation: str, result: dict[str, Any]) -> dict[str, Any]:
    """Project a copy only. Authorization still examines every original reference."""
    if operation == "get_run_settings":
        return {
            k: v for k, v in result.items() if k not in {"variant_parent_run_id", "partitions", "selection_identity"}
        }
    if operation == "get_run":
        added = {"evidence_identity", "model_count", "models", "model_notes"}
        return {k: v for k, v in result.items() if k not in added}
    if operation == "inspect_workflow":
        added = {"project_id", "state", "last_saved_at", "scientific_results"}
        return {k: v for k, v in result.items() if k not in added}
    if operation == "compare_runs":
        projected = {k: v for k, v in result.items() if k != "model_ranking"}
        projected["runs"] = [{k: v for k, v in row.items() if k != "model"} for row in result["runs"]]
        return projected
    if operation != "get_results":
        return result
    added = {
        "selection_identity",
        "model_population",
        "run_prior_use",
        "study_metrics",
        "study_read_gaps",
        "fruit_comparison",
        "model",
        "unattributed_results",
    }
    projected = {k: v for k, v in result.items() if k not in added}
    projected["regression_results"] = [
        {k: v for k, v in row.items() if k != "prediction_rpd"} for row in result["regression_results"]
    ]
    context = {k: v for k, v in result["retained_context"].items() if k != "study_binding"}
    context["source_populations"] = [
        {k: v for k, v in row.items() if k not in {"source_digest", "provider_exclusions"}}
        for row in context["source_populations"]
    ]
    projected["retained_context"] = context
    if result.get("reproduction") is not None:
        projected["reproduction"] = {k: v for k, v in result["reproduction"].items() if k != "pca"}
    if result.get("study_metrics") and not (
        result["regression_results"] or result["classification_results"] or result.get("reproduction")
    ):
        projected["availability"] = "unavailable"
        projected["reason"] = "Update the inspection adapter to read the retained study metrics."
    return projected
