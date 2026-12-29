"""Wire compatibility for fixed-project adapters with closed v0.7.8 output schemas."""

from typing import Any

SCHEMA_HEADER = "X-Sherpa-Inspection-Schema"
CURRENT_SCHEMA = "3"


def previous_response(operation: str, result: dict[str, Any]) -> dict[str, Any]:
    """Keep v2 clients with closed output schemas usable through a Workbench upgrade."""
    if operation == "list_runs":
        return {k: v for k, v in result.items() if k not in {"unverified_target_run_ids", "history_limit_reached"}}
    if operation == "get_template":
        return {k: v for k, v in result.items() if k != "catalog_publication"}
    if operation == "get_run_settings":
        return {k: v for k, v in result.items() if k != "selection_identity"}
    if operation == "get_results":
        return {
            k: v
            for k, v in result.items()
            if k not in {"selection_identity", "model_population", "run_prior_use", "publication_claims"}
        }
    if operation == "get_run" and "models" in result:
        models = [{k: v for k, v in row.items() if k != "fitted_components"} for row in result["models"]]
        return {**result, "models": models}
    if operation == "compare_runs":
        projected = dict(result)
        for key, field in (("sections", "reason_code"), ("setting_differences", "activity")):
            if result.get(key):
                projected[key] = [{k: v for k, v in row.items() if k != field} for row in result[key]]
        return projected
    return result


def legacy_response(operation: str, result: dict[str, Any]) -> dict[str, Any]:
    """Project a copy only. Authorization still examines every original reference."""
    result = previous_response(operation, result)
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
        "publication_claims",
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
