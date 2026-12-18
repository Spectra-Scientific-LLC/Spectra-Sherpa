"""Retain a comparison with the published Öland PCA claim."""

from __future__ import annotations

import csv
import hashlib
import json
from decimal import Decimal
from functools import lru_cache
from typing import Any

import numpy as np
import sklearn

from spectra_sherpa.app.lib.local_example_pack import BUNDLED_PACK, expected_reproduction_datasets
from spectra_sherpa.app.lib.sample_identity import sample_ids
from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset
from spectra_sherpa.app.services.audit.reproducibility import get_environment_snapshot

TEMPLATE_ID = "oland-grassland-pca"


@lru_cache(maxsize=1)
def oland_record() -> tuple[dict[str, Any], dict[str, Any]]:
    return next(
        (dataset, claim)
        for dataset in expected_reproduction_datasets(bundled=True)
        for claim in dataset["claims"]
        if claim["template"]["id"] == TEMPLATE_ID
    )


OLAND_SOURCE_LOADERS = frozenset({"data.file_load", "data.collection_load"})

OLAND_ISSUE_MESSAGES = {
    "settings_mismatch": (
        "This starter must keep exactly its two published steps (load the data, then a 10-component "
        "standardized PCA) with the published settings."
    ),
    "source_mismatch": (
        "Select only the bundled Öland dataset (Grassland hyspex species) as the starter's data; "
        "other files or combined selections are not the published source."
    ),
    "population_mismatch": (
        "The selected data must be the published 104 plots × 317 bands, with no rows or bands removed."
    ),
}


def oland_issue_message(issue: str) -> str:
    return OLAND_ISSUE_MESSAGES.get(issue, "Use the bundled Öland data and the published PCA settings.")


def capped_reproduction_status(matched: bool, declared: str) -> str:
    """A run never reports more than its claim declares.

    Matching every published number of a claim that is only partly reproduced
    (for example, one whose species-distribution analysis remains untested)
    is reported as "Partly reproduced", not "Reproduced".
    """
    if not matched:
        return "Unverified"
    return "Reproduced" if declared == "Reproduced" else "Partly reproduced"


def oland_claim() -> dict[str, Any]:
    return oland_record()[1]


def _variance_comparison(claim: dict[str, Any], ratios: Any) -> list[dict[str, Any]]:
    components = claim["metric"]["components"]
    shares = np.asarray(ratios, dtype=float)
    if shares.shape != (len(components),) or not np.isfinite(shares).all() or ((shares < 0) | (shares > 1)).any():
        raise ValueError("invalid_variance_shares")
    rows = []
    for component, ratio in zip(components, shares, strict=True):
        observed = Decimal(str(ratio)) * 100
        delta = observed - Decimal(component["published_value"])
        rows.append(
            {
                **component,
                "observed_percent": float(observed),
                "difference_pp": float(delta),
                "within_tolerance": abs(delta) <= Decimal(component["absolute_tolerance"]),
            }
        )
    return rows


def oland_graph_issue(definition: dict[str, Any], claim: dict[str, Any]) -> str | None:
    """Admit the fixed descriptive graph and the published PCA settings."""
    nodes = {node["node_id"]: node for node in definition["nodes"]}
    # My Dataset binds its selection through the collection loader; the exact
    # bundled member, population and digest are checked by oland_population_issue.
    if (
        len(nodes) != len(definition["nodes"])
        or set(nodes) != {"data_1", "model_1"}
        or nodes["model_1"]["node_type"] != "model.pca"
    ):
        return "settings_mismatch"
    if nodes["data_1"]["node_type"] not in OLAND_SOURCE_LOADERS:
        return "settings_mismatch"
    edges = [
        (edge["from_node_id"], edge.get("from_output"), edge["to_node_id"], edge.get("to_input"))
        for edge in definition["edges"]
    ]
    if edges != [("data_1", "default", "model_1", "default")]:
        return "settings_mismatch"
    settings = claim["settings"]
    parameters = nodes["model_1"]["parameters"]
    if (
        str(parameters.get("n_components")) != str(settings["n_components"])
        or parameters.get("standardized") is not (settings["center"] and settings["scale"])
        or parameters.get("scaled", False) is not False
    ):
        return "settings_mismatch"
    return None


@lru_cache(maxsize=1)
def _reference_matrix(filename, digest):
    raw = (BUNDLED_PACK / filename).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Öland reference changed")
    header, *rows = csv.reader(raw.decode().splitlines()[1:])
    if header[-3:] != ["sample_meta.producer_label", "sample_meta.sample_id", "sample_meta.source_position"]:
        raise ValueError("Unexpected plot columns")
    plots = [(row[-2], row[-3], int(row[-1])) for row in rows]
    return plots, np.array(header[1:-3], dtype=float), np.array([row[1:-3] for row in rows], dtype=float)


def _plots(dataset):
    ids = sample_ids(dataset)
    if not ids:
        raise ValueError("Missing plot IDs")
    table = dataset.sample_axis.sample_table
    return list(zip(ids, table["producer_label"], table["source_position"], strict=True))


def _plot_digest(plots) -> str:
    return hashlib.sha256(json.dumps(plots, separators=(",", ":")).encode()).hexdigest()


def reference_plot_digest(claim: dict[str, Any]) -> str:
    source = claim["source"]
    plots, _, _ = _reference_matrix(source["bundled_file"], source["sha256"])
    return _plot_digest(plots)


def _pca_evidence(source, scores, model):
    eigenvalues = np.asarray(model.get("eigenvalues"), dtype=float)
    ratios = np.asarray(model.get("explained_variance"), dtype=float)
    # StandardScaler uses population SD. PCA reports sample covariance eigenvalues.
    total = source.n_features * source.n_samples / (source.n_samples - 1)
    if (
        eigenvalues.shape != (scores.shape[1],)
        or ratios.shape != eigenvalues.shape
        or not np.isfinite(eigenvalues).all()
        or np.any(eigenvalues <= 0)
        or np.any(np.diff(eigenvalues) > 0)
        or not np.allclose(scores.X.var(axis=0, ddof=1), eigenvalues, rtol=1e-9, atol=0)
        or not np.allclose(eigenvalues / total, ratios, rtol=1e-9, atol=0)
    ):
        raise ValueError("Inconsistent PCA spectrum")
    return {
        "plot_order_sha256": _plot_digest(_plots(source)),
        "band_sd_ddof": 0,
        "covariance_ddof": 1,
        "total_variance": total,
        "eigenvalues": eigenvalues.tolist(),
    }


def oland_population_issue(source: Any, claim: dict[str, Any]) -> str | None:
    """Check the native ingestion receipt and the actual fitted population."""
    if not isinstance(source, SherpaDataset):
        return "source_mismatch"
    authority = source.get_extra("ingestion.authority")
    members = authority.get("source_members", []) if isinstance(authority, dict) else []
    if len(members) != 1 or members[0].get("sha256") != claim["source"]["sha256"]:
        return "source_mismatch"
    population = claim["population"]
    if source.shape != (population["samples"], population["spectral_bands"]):
        return "population_mismatch"
    try:
        plots, axis, matrix = _reference_matrix(claim["source"]["bundled_file"], claim["source"]["sha256"])
        if (
            _plots(source) != plots
            or source.feature_axis is None
            or source.feature_axis.units != "nm"
            or not np.array_equal(source.feature_axis.data, axis)
            or not np.array_equal(source.X, matrix)
        ):
            return "population_mismatch"
    except (ValueError, KeyError, TypeError, IndexError, OSError, csv.Error):
        return "population_mismatch"
    return None


def capture_oland_comparison(
    definition: dict[str, Any], outputs: dict[str, Any], run_status: str
) -> dict[str, Any] | None:
    origin = definition.get("template_origin") or {}
    if origin.get("name") != "Öland Grassland PCA":
        return None
    claim = oland_claim()
    environment = get_environment_snapshot()
    report = {
        "schema_version": 1,
        "claim_id": claim["id"],
        "claim_revision": claim["revision"],
        "publication": claim["publication"],
        "source": claim["source"],
        "template": claim["template"],
        "population": claim["population"],
        "settings": claim["settings"],
        "environment": {
            "sherpa": environment.software_version,
            "build_sha": environment.git_commit_sha,
            "numpy": np.__version__,
            "scikit_learn": sklearn.__version__,
        },
        "status": "Unverified",
        "reason": None,
        "components": [],
    }
    source = outputs.get("data_1", {}).get("default")
    issue = oland_graph_issue(definition, claim) or oland_population_issue(source, claim)
    if origin.get("revision") != str(claim["template"]["revision"]):
        issue = "settings_mismatch"
    if issue is not None or run_status != "completed":
        return {**report, "reason": issue or "run_incomplete"}

    model = outputs.get("model_1", {})
    scores = model.get("scores")
    if not isinstance(scores, SherpaDataset) or scores.shape != (source.n_samples, claim["settings"]["n_components"]):
        return {**report, "reason": "population_mismatch"}
    try:
        if _plots(scores) != _plots(source):
            return {**report, "reason": "population_mismatch"}
    except (ValueError, KeyError, TypeError):
        return {**report, "reason": "population_mismatch"}
    try:
        spectrum = _pca_evidence(source, scores, model)
        rows = _variance_comparison(claim, model.get("explained_variance"))
    except (TypeError, ValueError):
        return {**report, "reason": "invalid_variance_shares"}
    matched = all(row["within_tolerance"] for row in rows)
    return {
        **report,
        "status": capped_reproduction_status(matched, oland_record()[0]["reproduction_status"]),
        "reason": None if matched else "outside_published_tolerance",
        "components": rows,
        "pca": spectrum,
    }
