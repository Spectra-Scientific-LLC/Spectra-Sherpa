"""Persisted canonical facts, independent numeric oracle and disclosure refusals."""

import asyncio
import json
import threading
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from spectra_sherpa.app.services import inspection_science as science
from spectra_sherpa.app.services import run_output_retention as retention
from spectra_sherpa.app.services.inspection_bridge import InspectionRefused
from spectra_sherpa.app.services.inspection_grants import InspectionAccessDenied
from tests.test_inspection_runs import call, run_facts  # noqa: F401


@pytest.mark.parametrize(
    "dataset_status",
    [
        "Reproduced",
        "Partly reproduced",
        "Fold replay only",
        "Built-in method unavailable",
        "Source unavailable",
        "Unverified",
    ],
)
def test_reproduction_readers_keep_dataset_status_separate_from_saved_run(dataset_status, monkeypatch, tmp_path):
    from spectra_sherpa.app.schemas.run_evidence import RunEvidence
    from spectra_sherpa.app.services import inspection_reproduction as reproduction

    dataset, claim = reproduction.oland_record()
    monkeypatch.setattr(
        reproduction, "oland_record", lambda: ({**dataset, "reproduction_status": dataset_status}, claim)
    )
    monkeypatch.setattr(retention, "settings", replace(retention.settings, data_dir=tmp_path))

    expected = reproduction.expected_reproduction(reproduction.TEMPLATE_ID)
    assert expected.status == dataset_status
    report = {
        "schema_version": 1,
        "claim_id": claim["id"],
        "claim_revision": claim["revision"],
        "population": claim["population"],
        "status": "Unverified",
        "reason": "population_mismatch",
        "components": [],
    }
    evidence = RunEvidence.model_validate(
        retention.retain_run_outputs(1, {"__workflow__": {"reproduction": report}}, {})
    )
    result = reproduction.retained_reproduction(1, evidence.outputs["__workflow__"]["reproduction"])
    assert result.expected.status == dataset_status
    assert result.status == "Unverified"
    assert result.reason == "population_mismatch"


@pytest.fixture
async def scientific_run(run_facts, tmp_path, monkeypatch):  # noqa: F811
    from spectra_sherpa.app.services.dag.regression_comparison import build_regression_comparison
    from spectra_sherpa.app.services.pca_review_evidence import SCHEMA

    monkeypatch.setattr(retention, "settings", replace(retention.settings, data_dir=tmp_path))
    sessions, grant, runs, user = run_facts
    run = runs[0]
    definition = {"schema_version": 1, "nodes": [], "edges": []}
    receipt = {
        "schema_version": SCHEMA,
        "model_kind": "pca",
        "graph_digest": "b" * 64,
        "n_components": 2,
        "calibration_t2_limit": 2.0,
        "application_t2_limit": 5.0,
        "q_limit": 4.0,
        "rows": [
            {"id": f"secret-observation-{i}", "role": "calibration", "t2": float(i), "q": float(i * 2)}
            for i in range(4)
        ],
    }
    comparison = build_regression_comparison(
        [1, 2, 3, 4],
        [2, 2, 3, 5],
        role="held_out_test",
        target_names=["concentration"],
        sample_labels=[f"secret-sample-{i}" for i in range(4)],
    )
    evidence = retention.retain_run_outputs(
        user.id,
        {
            "model": {"comparison": comparison},
            "__workflow__": {"definition": definition, "pca_review": {"model": receipt}},
        },
        {},
    )
    async with sessions() as session:
        persisted = await session.get(type(run), run.id)
        persisted.integrity_hash = "b" * 64
        persisted.evidence_completeness = evidence
        await session.commit()
    return run_facts, definition, evidence


async def test_metrics_match_workbench_and_independent_oracle(scientific_run):
    from spectra_sherpa.app.services.run_validation_summary import validation_summary

    facts, definition, _ = scientific_run
    sessions, _, runs, _ = facts
    result = await call(facts, "get_results", {"run_id": runs[0].id})
    assert result["availability"] == "available"
    record = result["regression_results"][0]
    assert record["role"] == "held_out_test"
    assert record["unit_context"] == {"state": "missing", "value": None}
    assert record["metrics"]["rmse"] == pytest.approx(0.5**0.5)
    assert record["metrics"]["bias"] == pytest.approx(0.5)
    assert record["metrics"]["r2"] == pytest.approx(0.6)
    assert record["metrics"]["sep"] == pytest.approx((1 / 3) ** 0.5)
    assert record["metrics"]["n_samples"] == 4
    assert record["prediction_rpd"] == pytest.approx(((5 / 3) / 0.5) ** 0.5)
    async with sessions() as session:
        run = await session.get(type(runs[0]), runs[0].id)
        expected = await asyncio.to_thread(validation_summary, run, definition)
    for key in ("role", "units", "unit_context", "reference_min", "reference_max", "reference_sd"):
        assert record[key] == expected["regression_results"][0][key]
    expected_metrics = expected["regression_results"][0]["metrics"].copy()
    assert record["registry_version"] == expected_metrics.pop("registry_version")
    assert record["metrics"] == expected_metrics
    encoded = json.dumps(result)
    for secret in ("secret-sample", "secret-observation", "parameter", "observations", "params_snapshot"):
        assert secret not in encoded


async def test_diagnostics_whole_population_quantiles_without_sample_facts(scientific_run):
    facts, *_ = scientific_run
    result = await call(facts, "get_diagnostics", {"run_id": facts[2][0].id, "node_id": "model"})
    assert result["model_kind"] == "pca"
    assert result["facts"]["calibration.t2.median"]["value"] == 1.5
    assert result["facts"]["calibration.q.q1"]["value"] == 1.5
    assert result["facts"]["calibration.t2.valid"]["value"] == 4
    assert result["populations"] == {"calibration": {"total": 4, "selected": 4}}
    assert not any(key.startswith(("S", "review.", "report_subset.")) for key in result["facts"])
    assert "secret-" not in json.dumps(result)


async def test_legacy_results_are_unavailable_not_invented(run_facts):  # noqa: F811
    result = await call(run_facts, "get_results", {"run_id": run_facts[2][0].id})
    assert result["availability"] == "unavailable"
    assert result["regression_results"] == []


async def test_aggregate_read_budget_cannot_be_swallowed_by_summary(scientific_run, monkeypatch):
    facts, *_ = scientific_run
    monkeypatch.setattr(science, "MAX_FILE_READ_BYTES", 1)
    with pytest.raises(InspectionRefused, match="inspection_failed"):
        await call(facts, "get_results", {"run_id": facts[2][0].id})


async def test_metadata_budget_is_enforced_before_decode(scientific_run):
    facts, *_ = scientific_run
    sessions, _, runs, _ = facts
    async with sessions() as session:
        run = await session.get(type(runs[0]), runs[0].id)
        run.params_snapshot = {"large": "x" * science.MAX_FIELD_CHARS}
        await session.commit()
    with pytest.raises(InspectionRefused, match="inspection_failed"):
        await call(facts, "get_results", {"run_id": runs[0].id})


async def test_changed_retention_identity_refuses_disclosure(scientific_run, monkeypatch):
    facts, *_ = scientific_run
    sessions, _, runs, _ = facts
    original = science._metrics
    started, release = threading.Event(), threading.Event()

    def delayed(*args):
        result = original(*args)
        started.set()
        assert release.wait(5)
        return result

    monkeypatch.setattr(science, "_metrics", delayed)
    task = asyncio.create_task(call(facts, "get_results", {"run_id": runs[0].id}))
    assert await asyncio.to_thread(started.wait, 5)
    async with sessions() as session:
        run = await session.get(type(runs[0]), runs[0].id)
        run.integrity_hash = "c" * 64
        await session.commit()
    release.set()
    with pytest.raises(InspectionRefused, match="retained_evidence_changed"):
        await task


@pytest.mark.parametrize("operation", ["get_results", "get_diagnostics"])
async def test_scientific_read_requires_spectra_privacy(scientific_run, operation):
    from spectra_sherpa.app.models.data_egress import DataEgressPermission

    facts, *_ = scientific_run
    sessions, _, runs, user = facts
    async with sessions() as session:
        session.add(
            DataEgressPermission(user_id=user.id, data_type="spectra", destination="llm_context", allowed=False)
        )
        await session.commit()
    args = {"run_id": runs[0].id}
    if operation == "get_diagnostics":
        args["node_id"] = "model"
    with pytest.raises(InspectionRefused, match="privacy_denied"):
        await call(facts, operation, args)


@pytest.mark.parametrize("change", ["project", "privacy", "consent", "revocation", "disclosure"])
async def test_fresh_admission_after_scientific_read(scientific_run, monkeypatch, change):
    from sqlalchemy import select

    from spectra_sherpa.app.models.data_egress import UserEgressDefaults
    from spectra_sherpa.app.models.inspection_grant import InspectionGrant
    from spectra_sherpa.app.models.project import Project

    facts, *_ = scientific_run
    sessions, grant, runs, user = facts
    entered, release = threading.Event(), threading.Event()
    original = science._metrics

    def delayed(*args):
        result = original(*args)
        entered.set()
        assert release.wait(5)
        return result

    monkeypatch.setattr(science, "_metrics", delayed)
    task = asyncio.create_task(call(facts, "get_results", {"run_id": runs[0].id}))
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        async with sessions() as session:
            if change == "project":
                other = Project(user_id=user.id, name="other")
                session.add(other)
                await session.flush()
                run = await session.get(type(runs[0]), runs[0].id)
                run.project_id = other.id
            elif change == "privacy":
                defaults = await session.scalar(select(UserEgressDefaults).where(UserEgressDefaults.user_id == user.id))
                defaults.allow_llm_context = False
            else:
                credential = await session.get(InspectionGrant, grant.identity.client_id)
                if change == "disclosure":
                    credential.disclosures = ["metadata"]
                elif change == "consent":
                    credential.retained_results = False
                else:
                    credential.revoked_at = datetime.now(timezone.utc)
            await session.commit()
        release.set()
        with pytest.raises((InspectionRefused, InspectionAccessDenied)):
            await task
    finally:
        release.set()
        if not task.done():
            await task


def test_inspection_file_budget_is_cumulative_and_restores_context(tmp_path, monkeypatch):
    monkeypatch.setattr(retention, "settings", replace(retention.settings, data_dir=tmp_path))
    item = retention.retain_output(1, {"value": [1, 2, 3]})
    with pytest.raises(ValueError, match="budget"):
        with retention.retained_read_budget(item.byte_count + 1):
            assert retention.read_output(1, item) == {"value": [1, 2, 3]}
            # Swallowing a canonical reader's error cannot turn a partial result into success.
            try:
                retention.read_output(1, item)
            except ValueError:
                pass
    assert retention.read_output(1, item) == {"value": [1, 2, 3]}


@pytest.mark.parametrize("missing", ["metrics", "statistics"])
async def test_metadata_or_partial_disclosure_grants_cannot_read_science(scientific_run, missing):
    from spectra_sherpa.app.models.inspection_grant import InspectionGrant

    facts, *_ = scientific_run
    sessions, grant, runs, _ = facts
    async with sessions() as session:
        credential = await session.get(InspectionGrant, grant.identity.client_id)
        credential.disclosures = sorted({"metadata", "metrics", "statistics"} - {missing})
        await session.commit()
    for operation, extra in (("get_results", {}), ("get_diagnostics", {"node_id": "model"})):
        with pytest.raises(InspectionRefused, match="disclosure_denied"):
            await call(facts, operation, {"run_id": runs[0].id, **extra})
    # Retained navigation remains within the original metadata scope.
    assert (await call(facts, "get_run", {"run_id": runs[0].id}))["id"] == runs[0].id


async def test_missing_diagnostic_receipt_is_explicitly_unavailable(run_facts):  # noqa: F811
    result = await call(run_facts, "get_diagnostics", {"run_id": run_facts[2][0].id, "node_id": "old"})
    assert result["availability"] == "unavailable"
    assert result["facts"] == {} and result["populations"] == {}


async def test_recorded_target_units_follow_retained_graph_only(scientific_run):
    facts, _, evidence = scientific_run
    sessions, _, runs, user = facts
    definition = {"schema_version": 1, "nodes": [], "edges": [{"from_node_id": "loader", "to_node_id": "model"}]}
    evidence["outputs"]["__workflow__"]["definition"] = retention.retain_output(user.id, definition).model_dump()
    async with sessions() as session:
        run = await session.get(type(runs[0]), runs[0].id)
        run.evidence_completeness = evidence
        run.source_metadata = {
            "data_selection_revisions": [
                {
                    "source_node_id": "loader",
                    "revision_number": 1,
                    "selection": {"target_authority": {"column": "concentration", "units": "mg/L"}},
                }
            ]
        }
        await session.commit()
    result = await call(facts, "get_results", {"run_id": runs[0].id})
    assert result["regression_results"][0]["unit_context"] == {"state": "recorded", "value": "mg/L"}


async def test_pls_keeps_full_test_role_response_units_and_residual_sign(scientific_run):
    from spectra_sherpa.app.services.pca_review_evidence import SCHEMA
    from tests.test_diagnostic_review_summary import pls_receipt

    facts, _, evidence = scientific_run
    sessions, _, runs, user = facts
    receipt = pls_receipt()
    receipt["schema_version"] = SCHEMA
    evidence["outputs"]["__workflow__"]["pca_review"] = retention.retain_output(
        user.id, {"model": receipt}
    ).model_dump()
    async with sessions() as session:
        run = await session.get(type(runs[0]), runs[0].id)
        run.evidence_completeness = evidence
        await session.commit()
    result = await call(facts, "get_diagnostics", {"run_id": runs[0].id, "node_id": "model", "response_index": 1})
    assert result["response"] == {
        "index": 1,
        "name": "moisture",
        "units": "%",
        "unit_context": {"state": "recorded", "value": "%"},
    }
    assert result["populations"]["held_out_test"] == {"total": 2, "selected": 2}
    assert result["facts"]["held_out_test.residual.median"]["value"] == -1.0
    assert result["facts"]["held_out_test.residual.median"]["units"] == "%"
    assert "private-" not in json.dumps(result)
    assert not any(key.startswith("report_subset") for key in result["facts"])


async def test_diagnostic_graph_custody_mismatch_is_not_available(scientific_run):
    facts, *_ = scientific_run
    sessions, _, runs, _ = facts
    async with sessions() as session:
        run = await session.get(type(runs[0]), runs[0].id)
        run.integrity_hash = "c" * 64
        await session.commit()
    result = await call(facts, "get_diagnostics", {"run_id": runs[0].id, "node_id": "model"})
    assert result["availability"] == "unavailable" and result["facts"] == {}


def test_component_selection_reports_the_chosen_count_and_its_curve(monkeypatch):
    from types import SimpleNamespace

    from spectra_sherpa.app.schemas.run_evidence import RunEvidence
    from spectra_sherpa.app.services import inspection_science, run_output_retention

    curve = {
        "schema_version": "spectrasherpa-pls-component-curve/1",
        "component_fit_mode": "one_standard_error",
        "selected_components": 2,
        "maximum_components": 3,
        "calibration": [{"components": k, "status": "available", "rmsec": [10.0 / k]} for k in (1, 2, 3)],
        "cross_validation": {
            "method": "kfold",
            "n_folds": 5,
            "rows": [
                {"components": k, "status": "available", "rmsecv": [12.0 / k], "q2": [0.5 + k / 10]} for k in (1, 2, 3)
            ],
            "fold_assignments": [0, 1, 2],
        },
    }
    monkeypatch.setattr(run_output_retention, "read_output", lambda _user, _item: curve)
    digest = "a" * 64
    evidence = RunEvidence.model_validate(
        {
            "outputs": {
                "model_1": {
                    "component_curve": {
                        "state": "exact",
                        "storage": "file",
                        "sha256": digest,
                        "byte_count": 100,
                        "format_version": 1,
                    }
                }
            }
        }
    )
    facts = inspection_science._component_selection_facts(SimpleNamespace(user_id=1), evidence, "model_1", 0, "ppm")
    chosen = facts["calibration.selection.components"]
    assert chosen.value == 2 and chosen.population == "calibration"
    assert "one-standard-error" in chosen.meaning and "5-fold" in chosen.meaning
    assert facts["calibration.curve.lv_2.rmsecv"].value == 6.0
    assert facts["calibration.curve.lv_3.rmsec"].units == "ppm"
    assert facts["calibration.curve.lv_1.q2"].units is None
    # Fold membership is sample-level and is never projected.
    assert not any("fold" in key and "folds" not in key for key in facts)
    curve["component_fit_mode"] = "manual"
    manual = inspection_science._component_selection_facts(SimpleNamespace(user_id=1), evidence, "model_1", 0, "ppm")
    assert "set manually" in manual["calibration.selection.components"].meaning
    assert "calibration.selection.cv_folds" not in manual
    assert inspection_science._component_selection_facts(SimpleNamespace(user_id=1), evidence, "other", 0, None) == {}


@pytest.mark.parametrize(
    "dataset_status,run_status",
    [
        ("Reproduced", "Reproduced"),
        ("Partly reproduced", "Partly reproduced"),
        ("Fold replay only", "Partly reproduced"),
        ("Unverified", "Partly reproduced"),
    ],
)
def test_a_matched_run_never_reports_more_than_its_claim(dataset_status, run_status, monkeypatch):
    from spectra_sherpa.app.services.reproduction_evidence import capped_reproduction_status

    assert capped_reproduction_status(True, dataset_status) == run_status
    assert capped_reproduction_status(False, dataset_status) == "Unverified"


def test_a_report_retained_as_reproduced_reads_at_the_claims_level(monkeypatch, tmp_path):
    from decimal import Decimal

    from spectra_sherpa.app.schemas.run_evidence import RunEvidence
    from spectra_sherpa.app.services import inspection_reproduction as reproduction
    from spectra_sherpa.app.services.reproduction_evidence import _variance_comparison

    monkeypatch.setattr(retention, "settings", replace(retention.settings, data_dir=tmp_path))
    dataset, claim = reproduction.oland_record()
    assert dataset["reproduction_status"] == "Partly reproduced"
    shares = [float(Decimal(row["published_value"]) / 100) for row in claim["metric"]["components"]]
    report = {
        "schema_version": 1,
        "claim_id": claim["id"],
        "claim_revision": claim["revision"],
        "population": claim["population"],
        # Retained before the cap: an exact match was reported as fully reproduced.
        "status": "Reproduced",
        "reason": None,
        "components": _variance_comparison(claim, shares),
    }
    evidence = RunEvidence.model_validate(
        retention.retain_run_outputs(1, {"__workflow__": {"reproduction": report}}, {})
    )
    result = reproduction.retained_reproduction(1, evidence.outputs["__workflow__"]["reproduction"])
    assert result.status == "Partly reproduced"
    assert result.expected.status == "Partly reproduced"
    assert len(result.components) == 10


@pytest.mark.parametrize(
    "case",
    [
        "direct",
        "different_truth",
        "different_fit",
        "multiple_inputs",
        "explicit_labels",
        "unverified",
        "held_out_test",
        "cross_validation",
        "changed_rows",
        "different_ids",
        "conflicting_receipt",
        "changed_graph",
        "multiple_responses",
    ],
)
async def test_only_a_proven_unnamed_repeat_of_the_same_calibration_is_collapsed(scientific_run, case):
    from spectra_sherpa.app.services.dag.integrity import compute_workflow_hash
    from spectra_sherpa.app.services.dag.regression_comparison import build_regression_comparison
    from spectra_sherpa.app.services.run_validation_summary import validation_summary

    facts, *_ = scientific_run
    sessions, _, runs, user = facts
    nodes = [
        {"node_id": "source", "node_type": "data.file_load"},
        {"node_id": "other", "node_type": "data.file_load"},
        {"node_id": "fit", "node_type": "model.fitted_pls"},
        {"node_id": "fit2", "node_type": "model.fitted_pls"},
        {
            "node_id": "eval",
            "node_type": "diagnostics.regression_evaluator",
            "parameters": {"target_names": ["Target 1"] if case == "explicit_labels" else []},
        },
    ]

    def edge(src, dst, output, port):
        return {"from_node_id": src, "to_node_id": dst, "from_output": output, "to_input": port}

    edges = [
        edge("source", "fit", "default", "default"),
        edge("source", "fit", "target", "y"),
        edge("fit2" if case == "different_fit" else "fit", "eval", "default", "default"),
        edge("other" if case == "different_truth" else "source", "eval", "target", "y_true"),
    ]
    if case == "multiple_inputs":
        edges.append(edge("other", "eval", "target", "y_true"))
    digest = compute_workflow_hash(nodes, edges)
    definition = {"nodes": nodes, "edges": edges, "integrity_hash": digest, "schema_version": 1}
    ref, pred = [1, 2, 3, 4], [2, 2, 3, 5]
    names = ["Glucose"]
    if case == "multiple_responses":
        ref, pred = [[n, n] for n in ref], [[n, n] for n in pred]
        names.append("Other")
    fit = build_regression_comparison(ref, pred, role="calibration", target_names=names)
    fit["metadata"]["target_units"] = ["g/L"] * len(names)
    role = case if case in {"held_out_test", "cross_validation"} else "calibration"
    score = build_regression_comparison(ref, pred, role=role)
    score["metadata"]["population_authority"] = {
        "schema_version": "spectrasherpa-population-authority/1",
        "qualification": "unverified_lineage" if case == "unverified" else "graph_verified",
        "role": role,
        "population": ["source", "source"],
        "fitted_populations": [["source", "source"]],
    }
    if case == "different_ids":
        fit["metadata"]["sample_ids"] = ["a", "b", "c", "d"]
        score["metadata"]["sample_ids"] = ["b", "a", "c", "d"]
    if case == "conflicting_receipt":
        score["metadata"]["population_authority"]["fitted_populations"] = [["other", "source"]]
    if case == "changed_rows":
        score["data"][0]["predicted"] = 99.0
    outputs = {
        "eval": {"comparison": score},
        "fit": {"calibration_comparison": fit},
        "__workflow__": {"definition": definition},
    }
    async with sessions() as session:
        run = await session.get(type(runs[0]), runs[0].id)
        run.integrity_hash = "b" * 64 if case == "changed_graph" else digest
        run.evidence_completeness = retention.retain_run_outputs(user.id, outputs, {})
        await session.commit()
        retained = await asyncio.to_thread(validation_summary, run, definition)
    assert len(retained["regression_results"]) == 2 * len(names)
    result = await call(facts, "get_results", {"run_id": runs[0].id})
    records = result["regression_results"]
    if case == "direct":
        assert [(r["node_id"], r["target"], r["units"]) for r in records] == [("fit", "Glucose", "g/L")]
        assert any(r["node_id"] == "eval" for r in result["retained_context"]["outputs"])
    else:
        assert len(records) == 2 * len(names)
