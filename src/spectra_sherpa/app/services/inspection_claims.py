"""Claim-level readings. Never substitute a catalog's historical Sherpa score for an execution."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from importlib.resources import files
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from spectra_sherpa.app.schemas.template_schema import TemplateFile, TemplatePublication
from spectra_sherpa.app.services.dag.proposal_contract import content_digest

ANTON = "anton-532-publisher-fold-pls"
SOIL = "pub-munawar-2020-soil-nitrogen"


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    doi: str
    citation: str
    protocol: str
    node_id: str
    role: Literal["calibration", "pooled_out_of_fold", "descriptive"]
    target: str
    count: int
    metric: str
    units: str | None
    published: str
    observed: float
    criterion: Literal["printed_precision", "absolute_tolerance"]
    tolerance: str | None = None
    agreement: bool


@lru_cache(maxsize=2)
def _protocol(slug):
    # Only constant bundled filenames, never client-provided paths.
    if slug not in (ANTON, SOIL):
        raise ValueError("Unknown protocol")
    template = TemplateFile.model_validate(
        yaml.safe_load(files("spectra_sherpa").joinpath("data/templates", slug + ".yaml").read_text(encoding="utf-8"))
    )
    if template.slug != slug or not template.template_data.publication:
        raise ValueError("Protocol unavailable")
    return template.template_data.publication


def _claim(publication: TemplatePublication, metric, observed, node_id, role, target, count, units=None):
    (paper,) = [item.paper for item in publication.comparisons if item.metric == metric]
    printed = Decimal(paper)
    return Claim(
        doi=publication.doi,
        citation=publication.citation,
        protocol=publication.protocol,
        node_id=node_id,
        role=role,
        target=target,
        count=count,
        metric=metric,
        units=units,
        published=paper,
        observed=observed,
        criterion="printed_precision",
        agreement=Decimal(str(observed)).quantize(printed, rounding=ROUND_HALF_UP) == printed,
    )


def _soil(definition, exact, records):
    # Bind to the qualified graph and the original recorded file, not mutable titles or node names alone.
    nodes = {n["node_id"]: n for n in definition["nodes"]}
    visible = nodes.get("cv_1", {}).get("node_type") == "diagnostics.regression_evaluator"
    evaluation = "diagnostics.regression_evaluator" if visible else "diagnostics.calibration_cv"
    if (
        len(nodes) != 3
        or len(definition["nodes"]) != 3
        or {k: n["node_type"] for k, n in nodes.items()}
        != {"data_1": "data.file_load", "cv_1": evaluation, "calibration_fit": "model.fitted_pls"}
    ):
        return []
    binding = nodes["data_1"]["parameters"]
    target = binding["target_authority"]
    if (
        target["source_digest"] != "63c32224de4633219fe200b091655cf5296c534f8710e279ca6e7552648f3f16"
        or target["column"] != "Soil nitrogen"
        or target["units"] != "%"
        or binding.get("workflow_exclusions")
        or nodes["calibration_fit"]["parameters"]
        != {"n_components": 7, "scale": False, "target_names": ["Soil nitrogen"]}
        or nodes["cv_1"]["parameters"]
        != {
            **({"target_names": ["Soil nitrogen"]} if visible else {"preprocessing": [], "n_components": 7}),
            "cv_method": "contiguous",
            "folds": 10,
            "max_components": 10,
            "selection_rule": "fixed",
        }
        or len(definition["edges"]) != 2
        or {(e["from_node_id"], e["from_output"], e["to_node_id"], e["to_input"]) for e in definition["edges"]}
        != {
            ("data_1", "default", "calibration_fit", "default"),
            ("calibration_fit" if visible else "data_1", "default", "cv_1", "default"),
        }
    ):
        return []
    ds = exact("data_1", "default")
    # Exact ordered numeric matrix, spectral axis and target of the qualified 40-row source.
    if ds["n_samples"] != 40 or any(
        content_digest(ds[key]) != value
        for key, value in {
            "data": "91f6ed327c7b7ec24dfdcb17593657b41e8218d4b548a1b33ac6266062c35d4f",
            "x_axis": "fd0420fb5e288182a195df9cdf8660bd28f83bba361fe86f32309a1146c59ff7",
            "target": "7caa1054ce751646f85d797cd3f88521fdef5bf06335c2b506c2a0b2ef2f7115",
        }.items()
    ):
        return []
    (fit,) = [
        r
        for r in records
        if r.node_id == "calibration_fit"
        and r.role == "calibration"
        and r.target == "Soil nitrogen"
        and r.units == "%"
        and r.metrics["n_samples"] == 40
    ]
    return [
        _claim(_protocol(SOIL), label, fit.metrics[key], fit.node_id, "calibration", fit.target, 40, unit)
        for label, key, unit in (("Calibration RMSEC", "rmse", "%"), ("Calibration R²", "r2", None))
    ]


def retained_claims(run, definition, evidence, records, metrics, reproduction):
    from spectra_sherpa.app.services.retained_regression_comparison import _BoundedOutputReader
    from spectra_sherpa.app.services.saved_model_overview import verified_run_definition

    if run.status != "completed":
        return []
    if reproduction and (reproduction.status != "Unverified" or reproduction.reason == "outside_published_tolerance"):
        expected = reproduction.expected
        return [
            Claim(
                doi=expected.publication_doi,
                citation=expected.result_locator,
                protocol=expected.method_locator,
                node_id="__workflow__",
                role="descriptive",
                target=f"PC{row.component}",
                count=expected.population.samples,
                metric=expected.metric,
                units="%",
                published=row.published_value,
                observed=row.observed_percent,
                criterion="absolute_tolerance",
                tolerance=row.absolute_tolerance,
                agreement=row.within_tolerance,
            )
            for row in reproduction.components
        ]
    try:
        if not verified_run_definition(definition, run.integrity_hash):
            return []
        exact = _BoundedOutputReader(run, evidence)
        if len(definition["nodes"]) == 3:
            return _soil(definition, exact, records)
        if len(definition["nodes"]) == 1 and not definition["edges"]:
            node = definition["nodes"][0]
            if node["node_type"] != "selection.anton_publisher_replay" or node["parameters"]:
                return []
        else:
            (node,) = [
                n
                for n in definition["nodes"]
                if n["node_type"] == "diagnostics.regression_evaluator"
                and n["parameters"].get("response_set") == "publisher"
            ]
            if any(m["node_id"] != node["node_id"] for m in metrics):
                return []
        publication = _protocol(ANTON)
        labels = {"glucose": "Glucose R²", "Mg_SO4": "Magnesium sulfate R²", "Na_acetate": "Sodium acetate R²"}
        # retained_study_metrics already checks exact outputs and publisher fold membership.
        if len(metrics) != 3 or set(labels) != {m["target"] for m in metrics}:
            return []
        data = exact(node["node_id"], "default")
        if data["publication"] != publication.doi:
            return []
        claims = [
            _claim(
                publication, labels[m["target"]], m["value"], node["node_id"], "pooled_out_of_fold", m["target"], 270
            )
            for m in metrics
        ]
        if {r["target"]: r["published_r2"] for r in data["metrics"]} != {row.target: row.published for row in claims}:
            return []
        return claims
    except (ValueError, KeyError, TypeError, AttributeError, OSError, ArithmeticError, yaml.YAMLError):
        return []
