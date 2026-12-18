"""Freeze the raw water PCR comparison at execution, separate from template revisions."""

from __future__ import annotations

import hashlib
import json
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from spectra_sherpa.app.lib.local_example_pack import expected_reproduction_datasets
from spectra_sherpa.app.lib.sample_identity import sample_ids
from spectra_sherpa.app.schemas.run_evidence import RunEvidence
from spectra_sherpa.app.services.run_output_retention import read_output

FRUIT = "pub-kusumiyati-2021-cucurbitaceae-water"


@lru_cache(maxsize=1)
def fruit_claim():
    return next(
        claim
        for dataset in expected_reproduction_datasets(bundled=True)
        for claim in dataset["claims"]
        if claim["template"]["id"] == FRUIT
    )


class PrintedMetric(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    printed: str = Field(pattern=r"^[0-9]\.\d{2}$")
    observed: float
    outcome: Literal["printed_match", "different", "formula_unresolved"]


class FruitComparison(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    claim_id: Literal["kusumiyati-2021-raw-water-pcr"]
    claim_revision: int = Field(gt=0)
    publication_doi: str = Field(pattern=r"^10\.1016/j\.dib\.2021\.107458$")
    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    partition_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    prediction_r2: PrintedMetric
    rmsep_percent: PrintedMetric
    sample_sd_over_rmsep: PrintedMetric
    provider_correlation: PrintedMetric


def _metric(value, printed, *, unresolved=False):
    # Compare once from the retained value. Never round the four-digit UI preview.
    rounded = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    outcome = "printed_match" if rounded == Decimal(printed) else "different"
    return PrintedMetric(printed=printed, observed=value, outcome="formula_unresolved" if unresolved else outcome)


def _comparison(claim, record):
    printed = claim["printed"]
    return FruitComparison(
        claim_id=claim["id"],
        claim_revision=claim["revision"],
        publication_doi=claim["publication"]["doi"],
        source_sha256=claim["source"]["sha256"],
        partition_digest=claim["population"]["partition_digest"],
        prediction_r2=_metric(record["metrics"]["r2"], printed["r2"]),
        rmsep_percent=_metric(record["metrics"]["rmse"], printed["rmsep"]),
        sample_sd_over_rmsep=_metric(record["prediction_rpd"], printed["rpd"], unresolved=True),
        provider_correlation=_metric(claim["source"]["correlation"], printed["correlation"]),
    )


def _ids_digest(ids):
    return hashlib.sha256(json.dumps(ids, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _matches_split(split, population):
    for branch, count in (("train", population["training"]), ("test", population["prediction"])):
        dataset = split["X_" + branch]
        if dataset.shape != (count, population["bands"]):
            return False
        if _ids_digest(sample_ids(dataset)) != population[branch + "_ids_sha256"]:
            return False
        step = dataset.provenance.to_list()[-1]
        params = step["parameters"]
        if (
            step["node_id"] != "partition_1"
            or params["split"] != branch
            or params["digest"] != population["partition_digest"]
        ):
            return False
    return True


def capture_fruit_comparison(definition, outputs, status):
    """Only the original five-PC graph on the deposited populations can carry this claim."""
    origin = definition.get("template_origin") or {}
    if status != "completed" or not origin or definition.get("variant_origin"):
        return None
    from spectra_sherpa.app.services.pcr_holdout import direct_pcr_path

    try:
        claim = fruit_claim()
        template = claim["template"]
        if origin != {"name": template["name"], "revision": str(template["revision"])}:
            return None
        model, source = direct_pcr_path(definition["nodes"], definition["edges"], "model_1")
        settings = claim["settings"]
        if source != "data_1" or model["parameters"] != {k: settings[k] for k in ("n_components", "scale")}:
            return None
        members = outputs[source]["default"].get_extra("ingestion.authority")["source_members"]
        if len(members) != 1 or members[0]["sha256"] != claim["source"]["sha256"]:
            return None
        split = outputs["partition_1"]
        if not _matches_split(split, claim["population"]):
            return None
        comparison = outputs["eval_1"]["comparison"]
        metadata = comparison["metadata"]
        if metadata["role"] != "held_out_test" or metadata["population_authority"]["qualification"] != "graph_verified":
            return None
        if metadata["sample_ids"] != sample_ids(split["X_test"]):
            return None
        (target,) = comparison["statistics"]["targets"]
        if target["target"] != settings["target"] or metadata["target_units"] != [settings["units"]]:
            return None
        if target["metrics"]["n_samples"] != claim["population"]["prediction"] or not np.array_equal(
            [r["reference"] for r in comparison["data"]], split["X_test"].target
        ):
            return None
        return _comparison(claim, target).model_dump()
    except (ValueError, TypeError, AttributeError, IndexError, KeyError, OSError, StopIteration):
        return None


def _matches_retained_holdout(run, definition, record, claim):
    """Require the same graph, response and ordered populations as the published split."""
    from spectra_sherpa.app.services.dag.integrity import compute_workflow_hash
    from spectra_sherpa.app.services.pcr_holdout import direct_pcr_path
    from spectra_sherpa.app.services.retained_regression_comparison import retained_regression_evidence

    settings = claim["settings"]
    population = claim["population"]
    nodes, edges = definition["nodes"], definition["edges"]
    model, source = direct_pcr_path(nodes, edges, "model_1")
    if (
        definition.get("variant_origin")
        or not run.integrity_hash
        or run.integrity_hash != definition["integrity_hash"]
        or run.integrity_hash != compute_workflow_hash(nodes, edges)
        or source != "data_1"
        or model["parameters"] != {key: settings[key] for key in ("n_components", "scale")}
        or record["target"] != settings["target"]
        or record["units"] != settings["units"]
        or record["metrics"]["n_samples"] != population["prediction"]
    ):
        return False
    (loader,) = (node for node in nodes if node["node_id"] == source)
    if loader["parameters"]["target_authority"]["source_digest"] != claim["source"]["sha256"]:
        return False

    # Use the comparison reader's checked split, source and response evidence.
    records, _, complete = retained_regression_evidence(
        run, selected_outputs={("eval_1", "comparison"): "held_out_test"}
    )
    if not complete or len(records) != 1:
        return False
    held = records[0]
    if (
        held.role != "held_out"
        or held.response != settings["target"]
        or held.units != settings["units"]
        or held.population.partition_digest != population["partition_digest"]
    ):
        return False
    prefix = held.feature_receipt + ":"
    for branch, ids in (("train", held.fitted_sample_ids), ("test", held.sample_ids)):
        if not ids or not all(key.startswith(prefix) for key in ids):
            return False
        if _ids_digest([key.removeprefix(prefix) for key in ids]) != population[branch + "_ids_sha256"]:
            return False
    return True


def retained_fruit_comparison(run, records, definition):
    """Require both the exact comparison receipt and matching retained evaluator statistics."""
    if getattr(run, "status", None) != "completed":
        return None
    try:
        evidence = RunEvidence.model_validate(run.evidence_completeness)
        item = evidence.outputs.get("__workflow__", {}).get("fruit_comparison")
        if not item or item.state != "exact" or not item.byte_count or item.byte_count > 8192:
            return None
        saved = FruitComparison.model_validate(read_output(run.user_id, item))
        (record,) = (
            r
            for r in records
            if r["role"] == "held_out_test" and r["node_id"] == "eval_1" and r["source_port"] == "comparison"
        )
        claim = fruit_claim()
        if saved == _comparison(claim, record) and _matches_retained_holdout(run, definition, record, claim):
            return saved.model_dump()
    except (ValueError, TypeError, AttributeError, KeyError, IndexError, OSError, StopIteration):
        return None
    return None
