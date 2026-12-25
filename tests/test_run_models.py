"""G06 · Two models fitted in one Run stay attributed, comparable and revocable."""

from __future__ import annotations

import csv
from dataclasses import dataclass

import numpy as np
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from spectra_sherpa.app.core import security
from spectra_sherpa.app.models.data_egress import UserEgressDefaults
from spectra_sherpa.app.models.experiment import Experiment
from spectra_sherpa.app.models.workflow_node import WorkflowNode
from spectra_sherpa.app.services.inspection_bridge import InspectionBridge, InspectionRefused
from spectra_sherpa.app.services.inspection_grants import (
    DEFAULT_DISCLOSURES,
    InspectionAccessDenied,
    issue_inspection_credential,
    revoke_inspection_credential,
)
from tests.two_model_run import DATASET, run_two_models


@dataclass
class Case:
    client: object
    db: object
    user: object
    project: int
    workflow: int
    run: int
    grant: object = None

    async def call(self, operation, *, legacy=False, **arguments):
        # A new bridge and session factory each time stands in for a restarted process.
        sessions = async_sessionmaker(self.db.bind, expire_on_commit=False)
        return await InspectionBridge(timeout_seconds=30).call(
            sessions,
            token=self.grant.token,
            client_id=self.grant.identity.client_id,
            project_id=self.project,
            operation=operation,
            arguments=arguments,
            legacy_schema=legacy,
        )

    async def models(self):
        return {m["node_id"]: m["model_id"] for m in (await self.call("get_run", run_id=self.run))["models"]}


@pytest.fixture
def two_models(auth_client, test_session, test_user, monkeypatch):
    monkeypatch.setattr(security, "is_egress_enabled", lambda: True)

    async def build(**options):
        project, workflow, run = await run_two_models(auth_client, test_session, monkeypatch, **options)
        test_session.add(UserEgressDefaults(user_id=test_user.id, allow_llm_chat=True, allow_llm_context=True))
        await test_session.commit()
        case = Case(auth_client, test_session, test_user, project, workflow, run)
        case.grant = await issue_inspection_credential(
            test_session,
            test_user,
            project,
            "Claude",
            disclosures=DEFAULT_DISCLOSURES,
            project_summaries=True,
            retained_results=True,
        )
        await test_session.commit()
        return case

    return build


def _pls(x, y, components):
    """NIPALS PLS1 written out here, so the check shares no code with Sherpa or scikit-learn."""
    mean_x, mean_y = x.mean(axis=0), y.mean()
    e, f = x - mean_x, y - mean_y
    weights, loadings, scores = [], [], []
    for _ in range(components):
        w = e.T @ f
        w /= np.linalg.norm(w)
        t = e @ w
        p = e.T @ t / (t @ t)
        q = f @ t / (t @ t)
        e, f = e - np.outer(t, p), f - q * t
        weights.append(w), loadings.append(p), scores.append(q)
    w, p, q = np.array(weights).T, np.array(loadings).T, np.array(scores)
    beta = w @ np.linalg.solve(p.T @ w, q)
    return lambda new: mean_y + (new - mean_x) @ beta


def _independent_rmse(train_ids, test_ids):
    from pathlib import Path

    import spectra_sherpa

    pack = Path(spectra_sherpa.__file__).parent / "data/release_reference_datasets"
    (path,) = pack.glob(f"{DATASET}-*.csv")
    lines = path.read_text(encoding="utf-8").splitlines()
    header = next(csv.reader(lines[1:2]))
    rows = {row["sample_meta.sample_id"]: row for row in csv.DictReader(lines[1:])}
    bands = []
    for name in header:
        try:
            float(name)
        except ValueError:
            continue
        bands.append(name)

    def matrix(ids):
        return np.array([[float(rows[i][b]) for b in bands] for i in ids])

    y_train, y_test = (np.array([float(rows[i]["Moisture"]) for i in ids]) for ids in (train_ids, test_ids))
    train, test = matrix(train_ids), matrix(test_ids)

    def snv(x):
        return (x - x.mean(axis=1, keepdims=True)) / x.std(axis=1, keepdims=True)

    reference = train.mean(axis=0)

    def msc(x):
        slope, offset = np.polyfit(reference, x.T, 1)
        return (x - offset[:, None]) / slope[:, None]

    result = {}
    for key, prepare, components in (("snv", snv, 3), ("msc", msc, 5)):
        predict = _pls(prepare(train), y_train, components)
        result[key] = float(np.sqrt(np.mean((predict(prepare(test)) - y_test) ** 2)))
    return result


async def _split_ids(case):
    ids = []
    for port in ("X_train", "X_test"):
        response = await case.client.get(
            f"/api/v1/runs/{case.run}/outputs/split/{port}", params={"project_id": case.project}
        )
        assert response.is_success, response.text
        ids.append(response.json()["value"]["y_axis"]["sample_table"]["sample_id"])
    return ids


async def test_models_are_listed_filtered_and_compared_from_the_run(two_models):
    case = await two_models()
    run = await case.call("get_run", run_id=case.run)
    assert run["model_count"] == 2
    assert {m["model_id"] for m in run["models"]} == set(run["produced_artifact_uids"])
    snv, msc = run["models"]
    assert (snv["node_id"], snv["label"], snv["settings"]["n_components"]) == ("snv_fit", "SNV · 3 LV", 3)
    assert (msc["node_id"], msc["label"], msc["settings"]["n_components"]) == ("msc_fit", "MSC · 5 LV", 5)
    assert [s["node_type"] for s in snv["preparation"]] == ["preprocess.normalize"]
    assert [s["node_type"] for s in msc["preparation"]] == ["preprocess.msc"]
    for model, score in ((snv, "snv_score"), (msc, "msc_score")):
        assert model["evaluation_state"] == "linked"
        assert model["evaluations"] == [
            {"node_id": model["node_id"], "role": "calibration"},
            {"node_id": score, "role": "held_out_test"},
        ]

    # Each filtered answer equals this branch in the full answer, and matches an outside calculation.
    train, test = await _split_ids(case)
    assert (len(train), len(test), len(set(train) & set(test))) == (102, 34, 0)
    expected = _independent_rmse(train, test)
    full = await case.call("get_results", run_id=case.run)
    assert full["model"] is None and full["unattributed_results"] == []
    assert len(full["regression_results"]) == 4
    for key, model in (("snv", snv), ("msc", msc)):
        own = await case.call("get_results", run_id=case.run, model_id=model["model_id"])
        assert own["model"]["node_id"] == f"{key}_fit"
        rows = [r for r in full["regression_results"] if r["node_id"].startswith(key)]
        assert own["regression_results"] == rows and len(rows) == 2
        held_out = next(r for r in rows if r["role"] == "held_out_test")
        assert (held_out["target"], held_out["units"], held_out["metrics"]["n_samples"]) == ("Moisture", "%", 34)
        assert held_out["metrics"]["rmse"] == pytest.approx(expected[key], rel=1e-9)
        assert {r["node_id"] for r in own["unattributed_results"]} == (
            {"msc_fit", "msc_score"} if key == "snv" else {"snv_fit", "snv_score"}
        )
        assert {r["reason"] for r in own["unattributed_results"]} == {"another_model"}

    for ids, better in (
        ([snv["model_id"], msc["model_id"]], "right"),
        ([msc["model_id"], snv["model_id"]], "left"),
    ):
        compared = await case.call("compare_runs", run_ids=[case.run], model_ids=ids)
        assert [r["model"]["model_id"] for r in compared["runs"]] == ids
        assert {r["run_id"] for r in compared["runs"]} == {case.run}
        ranking = compared["model_ranking"]
        assert (ranking["state"], ranking["metric"], ranking["lower_error"]) == ("ranked", "rmse", better)
        sections = {s["role"]: s for s in compared["sections"]}
        assert sections["held_out"]["state"] == "comparable"
        # Calibration units were never recorded here. Equal silence is not a match, and fit is never ranked.
        assert sections["calibration"]["state"] == "descriptive_only"
        assert sections["training_cv"]["state"] == "unavailable"
        values = sections["held_out"]["metric_values"]["rmse"]
        order = ("snv", "msc") if better == "right" else ("msc", "snv")
        assert [values["left"], values["right"]] == pytest.approx([expected[k] for k in order], rel=1e-9)


async def test_duplicate_labels_restart_and_deleted_sources(two_models):
    case = await two_models(labels=("Moisture model", "Moisture model"))
    before = await case.call("get_run", run_id=case.run)
    assert [m["label"] for m in before["models"]] == ["Moisture model"] * 2
    ids = [m["model_id"] for m in before["models"]]
    compared = await case.call("compare_runs", run_ids=[case.run], model_ids=ids)
    results = [await case.call("get_results", run_id=case.run, model_id=i) for i in ids]
    # The Run is the evidence. Edit the sheet, then delete the dataset and both saved models.
    node = await case.db.scalar(
        select(WorkflowNode).where(WorkflowNode.workflow_id == case.workflow, WorkflowNode.node_id == "snv_fit")
    )
    node.parameters = {**node.parameters, "n_components": 7}
    node.label = "Edited later"
    await case.db.commit()
    dataset = await case.db.scalar(select(Experiment.id).where(Experiment.project_id == case.project))
    for path in (f"experiments/{dataset}", *(f"models/{uid}" for uid in ids)):
        response = await case.client.delete(f"/api/v1/{path}")
        assert response.is_success, response.text
    # The sheet that produced retained evidence stays protected.
    assert (await case.client.delete(f"/api/v1/workflows/{case.workflow}")).status_code == 409
    after = await case.call("get_run", run_id=case.run)
    assert after["models"] == before["models"]
    assert [await case.call("get_results", run_id=case.run, model_id=i) for i in ids] == results
    assert await case.call("compare_runs", run_ids=[case.run], model_ids=ids) == compared


async def test_different_held_out_samples_with_equal_counts_are_not_ranked(two_models):
    case = await two_models(other_split=True)
    ids = await case.models()
    compared = await case.call("compare_runs", run_ids=[case.run], model_ids=[ids["snv_fit"], ids["msc_fit"]])
    sides = [next(s for s in r["sections"] if s["role"] == "held_out") for r in compared["runs"]]
    assert [s["population"]["evaluation_count"] for s in sides] == [34, 34]
    assert all(s["state"] == "verified" for s in sides)
    held_out = next(s for s in compared["sections"] if s["role"] == "held_out")
    assert held_out["state"] == "reevaluation_needed" and held_out["metric_values"] == {}
    ranking = compared["model_ranking"]
    assert ranking["state"] == "not_ranked" and ranking["lower_error"] is None
    assert "held-out samples" in ranking["reason"]


async def test_two_evaluators_for_one_model_are_listed_but_not_ranked(two_models):
    case = await two_models(second_evaluator=True)
    run = await case.call("get_run", run_id=case.run)
    msc = next(m for m in run["models"] if m["node_id"] == "msc_fit")
    assert [e["node_id"] for e in msc["evaluations"]] == ["msc_fit", "msc_score", "msc_score_2"]
    ids = await case.models()
    compared = await case.call("compare_runs", run_ids=[case.run], model_ids=[ids["snv_fit"], ids["msc_fit"]])
    assert compared["model_ranking"]["state"] == "not_ranked"
    assert "more than one held-out evaluation" in compared["model_ranking"]["reason"]


async def test_unproven_link_is_reported_and_never_assigned(two_models, monkeypatch):
    from spectra_sherpa.app.services import retained_split_transforms as proof

    case = await two_models()
    ids = await case.models()
    real = proof.verified_split_pair

    def refuse_msc(nodes, inputs, split, train, test, exact):
        return train != "msc_train" and real(nodes, inputs, split, train, test, exact)

    monkeypatch.setattr(proof, "verified_split_pair", refuse_msc)
    run = await case.call("get_run", run_id=case.run)
    msc = next(m for m in run["models"] if m["node_id"] == "msc_fit")
    assert msc["evaluation_state"] == "unverified"
    assert [e["node_id"] for e in msc["evaluations"]] == ["msc_fit"]
    own = await case.call("get_results", run_id=case.run, model_id=ids["msc_fit"])
    assert [r["node_id"] for r in own["regression_results"]] == ["msc_fit"]
    assert {"node_id": "msc_score", "kind": "regression", "reason": "unverified_link"} in own["unattributed_results"]
    compared = await case.call("compare_runs", run_ids=[case.run], model_ids=[ids["snv_fit"], ids["msc_fit"]])
    assert compared["model_ranking"]["state"] == "not_ranked"
    assert "cannot prove" in compared["model_ranking"]["reason"]


async def test_foreign_models_bad_selections_and_revocation(two_models):
    case = await two_models()
    ids = list((await case.models()).values())
    response = await case.client.post(f"/api/v1/workflows/{case.workflow}/execute", json={})
    other = response.json()["run_id"]
    foreign = (await case.call("get_run", run_id=other))["models"][0]["model_id"]
    assert foreign not in ids
    unknown = "00000000-0000-4000-8000-000000000001"
    for uid in (foreign, unknown):
        with pytest.raises(InspectionRefused, match="object_unavailable"):
            await case.call("get_results", run_id=case.run, model_id=uid)
        with pytest.raises(InspectionRefused, match="object_unavailable"):
            await case.call("compare_runs", run_ids=[case.run], model_ids=[ids[0], uid])
    for arguments in (
        {"run_ids": [case.run]},
        {"run_ids": [case.run, case.run]},
        {"run_ids": [case.run, other], "model_ids": ids},
        {"run_ids": [case.run], "model_ids": [ids[0], ids[0]]},
        {"run_ids": [case.run], "model_ids": ids[:1]},
    ):
        with pytest.raises(InspectionRefused, match="invalid_arguments"):
            await case.call("compare_runs", **arguments)

    # The two-Run interface is unchanged, and it still never ranks.
    runs = await case.call("compare_runs", run_ids=[case.run, other])
    assert [r["run_id"] for r in runs["runs"]] == [case.run, other]
    assert runs["model_ranking"] is None and all(r["model"] is None for r in runs["runs"])

    await revoke_inspection_credential(case.db, case.user, case.grant.identity.client_id)
    await case.db.commit()
    for operation, arguments in (
        ("get_run", {"run_id": case.run}),
        ("get_results", {"run_id": case.run, "model_id": ids[0]}),
        ("compare_runs", {"run_ids": [case.run], "model_ids": ids}),
    ):
        with pytest.raises(InspectionAccessDenied):
            await case.call(operation, **arguments)


async def test_earlier_assistants_receive_the_earlier_fields(two_models):
    case = await two_models()
    other = (await case.client.post(f"/api/v1/workflows/{case.workflow}/execute", json={})).json()["run_id"]
    run = await case.call("get_run", legacy=True, run_id=case.run)
    assert not {"models", "model_count", "model_notes", "evidence_identity"} & set(run)
    results = await case.call("get_results", legacy=True, run_id=case.run)
    assert not {"model", "unattributed_results"} & set(results) and len(results["regression_results"]) == 4
    compared = await case.call("compare_runs", legacy=True, run_ids=[case.run, other])
    assert "model_ranking" not in compared and all("model" not in row for row in compared["runs"])


async def test_run_page_gets_the_same_links_without_scores(two_models):
    case = await two_models()
    listed = (await case.call("get_run", run_id=case.run))["models"]
    response = await case.client.get(f"/api/v1/runs/{case.run}/evidence", params={"project_id": case.project})
    assert response.is_success, response.text
    assert response.json()["fitted_models"] == listed
    assert "rmse" not in str(listed) and "metrics" not in str(listed)


async def test_every_model_of_a_large_run_can_be_requested(two_models):
    case = await two_models(extra_models=38)
    run = await case.call("get_run", run_id=case.run)
    produced = run["produced_artifact_uids"]
    assert run["model_count"] == len(produced) == 40
    assert [m["model_id"] for m in run["models"]] == produced[:32]
    # The note must name arguments that each call accepts. The calls below use them.
    note = run["model_notes"][-1]
    assert "Pass one ID as model_id to get_run or get_results." in note
    assert "compare_runs with run_ids=[this run] and model_ids=[left ID, right ID]" in note
    from spectra_sherpa.app.services.inspection_bridge import ARGUMENT_MODELS

    for tool, names in {
        "get_run": {"model_id"},
        "get_results": {"model_id"},
        "compare_runs": {"run_ids", "model_ids"},
    }.items():
        assert names <= set(ARGUMENT_MODELS[tool].model_fields)
    assert "model_id" not in ARGUMENT_MODELS["compare_runs"].model_fields

    beyond = produced[32:]
    steps = []
    for uid in beyond:
        one = await case.call("get_run", run_id=case.run, model_id=uid)
        assert one["model_count"] == 40 and [m["model_id"] for m in one["models"]] == [uid]
        assert one["models"][0]["evaluation_state"] == "linked"
        steps.append(one["models"][0]["node_id"])
    assert len(set(steps)) == 8
    last = beyond[-1]
    own = await case.call("get_results", run_id=case.run, model_id=last)
    prefix = steps[-1].removesuffix("_fit")
    assert {row["node_id"] for row in own["regression_results"]} == {f"{prefix}_fit", f"{prefix}_score"}
    assert len(own["unattributed_results"]) == 78
    compared = await case.call("compare_runs", run_ids=[case.run], model_ids=[produced[0], last])
    assert compared["model_ranking"]["state"] == "ranked"
    assert compared["runs"][1]["model"]["node_id"] == steps[-1]

    page = await case.client.get(f"/api/v1/runs/{case.run}/evidence", params={"project_id": case.project})
    assert [m["model_id"] for m in page.json()["fitted_models"]] == produced
    with pytest.raises(InspectionRefused, match="object_unavailable"):
        await case.call("get_run", run_id=case.run, model_id="00000000-0000-4000-8000-000000000001")


async def test_attribution_does_not_depend_on_workflow_order(two_models):
    case = await two_models(reverse=True)
    for model in (await case.call("get_run", run_id=case.run))["models"]:
        key = model["node_id"].removesuffix("_fit")
        assert [e["node_id"] for e in model["evaluations"]] == [f"{key}_fit", f"{key}_score"]


async def test_branch_trace_survives_session_reload(two_models):
    case = await two_models()
    run = await case.call("get_run", run_id=case.run)
    settings = await case.call("get_run_settings", run_id=case.run)
    for model in run["models"]:
        facts = await case.call("get_results", run_id=case.run, model_id=model["model_id"])
        assert facts["selection_identity"] == settings["selection_identity"]
        trace = facts["model_population"]
        assert trace["fit_node"] == model["node_id"]
        assert trace["inputs"][0]["rows"] == 102
        assert trace["inputs"][1]["port"] == "X_train"
        assert trace["inputs"][-1]["rows"] == 136
        assert "sample_id" not in str(trace)


def test_flagged_is_not_excluded_and_missing_is_unknown():
    from spectra_sherpa.app.services.inspection_lineage import _counts

    value = {"n_samples": 3, "y_axis": {"include_mask": [True, False, True]}, "outlier_indices": [0, 1]}
    assert _counts(value) == (3, 2)
    value["y_axis"] = {}
    assert _counts(value) == (3, None)
    value["y_axis"] = {"include_mask": [True]}
    assert _counts(value) == (None, None)


def test_prior_use_is_run_scoped_and_never_passes_through_identifiers():
    from types import SimpleNamespace

    from spectra_sherpa.app.services.heldout_history import assess
    from spectra_sherpa.app.services.inspection_lineage import prior_use

    key = ("specimen", "specimen_id", "sensitive")
    row = assess({key}, set(), [SimpleNamespace(domain=key[0], field=key[1], digest=key[2], role="development")])
    assert prior_use({"held_out_history": row}).status == "recycled"
    assert "sensitive" not in str(prior_use({"held_out_history": row}))
    assert prior_use({"held_out_history": {**row, "held_out_specimens": 0}}).status == "unknown"
    assert prior_use({}).status == "unknown"
