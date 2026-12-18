"""Workbench-only method variants preserve the saved run and its partition."""

import hashlib

import numpy as np
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from spectra_sherpa.app.core.template_loader import TemplateLoader
from spectra_sherpa.app.db import session as db_session
from spectra_sherpa.app.lib.axes import SampleAxis, SpectralAxis
from spectra_sherpa.app.lib.export_artifact import build_export_artifact
from spectra_sherpa.app.lib.sherpa_dataset import DomainContext, SherpaDataset, TargetContext
from spectra_sherpa.app.models.execution_run import ExecutionRun
from spectra_sherpa.app.models.experiment import Experiment
from spectra_sherpa.app.models.experiment_file import ExperimentFile
from spectra_sherpa.app.models.model_artifact import ModelArtifact
from spectra_sherpa.app.models.workflow import Workflow
from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
from spectra_sherpa.app.services.experiments import experiment_dir
from spectra_sherpa.app.types import ensure_type_registry_loaded
from spectra_sherpa.core.target_authority import admit_target_authority


@pytest_asyncio.fixture
async def saved_water_pcr(auth_client, test_session, test_user, monkeypatch):
    ensure_type_registry_loaded()
    monkeypatch.delenv("SPECTRA_LOCAL_EXAMPLE_PACK", raising=False)
    monkeypatch.setattr(db_session, "async_session", async_sessionmaker(test_session.bind, expire_on_commit=False))
    template = WorkflowTemplate(
        **next(t for t in TemplateLoader().load_all() if t["slug"] == "pub-kusumiyati-2021-cucurbitaceae-water")
    )
    test_session.add(template)
    await test_session.commit()
    await test_session.refresh(template)

    async def request(method, path, **kwargs):
        response = await auth_client.request(method, f"/api/v1/{path}", **kwargs)
        assert response.is_success, response.text
        return response.json()

    project = (await request("POST", "projects", json={"name": "Fruit"}))["id"]
    sheet = await request(
        "POST",
        f"workflow-templates/{template.id}/instantiate",
        json={"project_id": project, "workflow_name": "PCR", "launch_mode": "example"},
    )
    base = f"workflows/{sheet['id']}"
    (initial,) = (await request("GET", f"{base}/versions"))["versions"]
    revision = initial["id"]
    frozen = (await request("GET", f"{base}/versions/{revision}"))["snapshot"]
    study = frozen["study_binding"]
    assert study["template_id"] == template.slug
    assert study["dataset_id"] == "prepared-mendeley-cucurbitaceae-fruits-visnir"
    assert frozen["data_origin"] == "example"
    assert frozen["data_source_ids"]
    run = (await request("POST", f"{base}/execute", json={}))["run_id"]
    path = f"runs/{run}/evidence?project_id={project}"
    original = await request("GET", path)
    assert original["run"]["workflow_version_id"] == revision
    digest = original["evidence"]["outputs"]["__workflow__"]["definition"]["sha256"]
    return request, project, sheet, base, revision, frozen, run, path, original, digest


@pytest.mark.asyncio
async def test_exploratory_pls_from_retained_pcr(auth_client, test_session, test_user, monkeypatch, saved_water_pcr):
    request, project, sheet, base, revision, frozen, run, path, original, digest = saved_water_pcr
    study = frozen["study_binding"]
    payload = dict(
        method="manual_pls", project_id=project, run_id=run, model_node_id="model_1", definition_sha256=digest
    )
    for override, status in [
        ({"project_id": project + 1}, 404),
        ({"run_id": run + 1}, 404),
        ({"model_node_id": "other"}, 409),
        ({"definition_sha256": "0" * 64}, 409),
        ({"n_components": 2}, 422),
    ]:
        refused = await auth_client.post(f"/api/v1/{base}/pls-variant", json={**payload, **override})
        assert refused.status_code == status, refused.text
    copy = await request("POST", f"{base}/pls-variant", json=payload)
    assert copy["project_id"] == project and copy["id"] != sheet["id"]
    assert "Exploratory" in copy["name"]
    assert not copy.get("created_from_template_id")
    model = next(n for n in copy["nodes"] if n["node_id"] == "model_1")
    assert model["node_type"] == "model.fitted_pls"
    assert model["parameters"] == {"n_components": 5, "scale": False, "component_fit_mode": "manual"}
    child = f"workflows/{copy['id']}"
    (version,) = (await request("GET", f"{child}/versions"))["versions"]
    snapshot = (await request("GET", f"{child}/versions/{version['id']}"))["snapshot"]
    assert "study_binding" not in snapshot
    origin = snapshot["variant_origin"]
    assert origin["parent_run_id"] == run and origin["parent_definition_sha256"] == digest
    assert origin["before"]["settings"] == original["params_snapshot"]["model_1"]
    assert origin["after"]["settings"]["component_fit_mode"] == "manual"
    assert origin["parent_template"]["revision"]
    assert origin["parent_claim"] == {"id": "kusumiyati-2021-raw-water-pcr", "revision": 1}
    receipt = (await request("GET", f"runs/{run}/outputs/__workflow__/fruit_comparison?project_id={project}"))["value"]
    assert receipt["prediction_r2"]["outcome"] == "printed_match"
    assert receipt["rmsep_percent"]["outcome"] == "printed_match"
    assert receipt["sample_sd_over_rmsep"]["outcome"] == "formula_unresolved"
    assert receipt["provider_correlation"]["outcome"] == "different"
    result = await request("POST", f"{child}/execute", json={})
    assert result["status"] == "completed"
    evidence = await request("GET", f"runs/{result['run_id']}/evidence?project_id={project}")
    assert evidence["run"]["workflow_version_id"] == version["id"]
    assert "fruit_comparison" not in evidence["evidence"]["outputs"]["__workflow__"]
    saved = await request("GET", f"runs/{result['run_id']}/outputs/__workflow__/definition?project_id={project}")
    assert saved["value"]["variant_origin"] == origin
    paired = await request("POST", f"runs/compare?project_id={project}", json={"run_ids": [run, result["run_id"]]})
    comparison = paired["scientific_comparison"]
    for item in comparison["items"]:
        assert item["sections"]["held_out"]["population"]["partition_digest"] == origin["partition_digest"]
    assert (await request("GET", path))["evidence"] == original["evidence"]
    rejected = await auth_client.post(f"/api/v1/{child}/pls-variant", json=payload)
    assert rejected.status_code == 404
    # Changing the source since the saved run must never silently fork a different method.
    next(n for n in sheet["nodes"] if n["node_id"] == "model_1")["parameters"]["n_components"] = 3
    # Two branches share one run and partition but use three and five components.
    duplicate = {"model_1": "model_2", "predict_1": "predict_2", "eval_1": "eval_2"}
    for node in list(sheet["nodes"]):
        if node["node_id"] in duplicate:
            extra = dict(node, node_id=duplicate[node["node_id"]])
            extra.pop("id", None)
            if extra["node_id"] == "model_2":
                extra["parameters"] = dict(node["parameters"], n_components=5)
            sheet["nodes"].append(extra)
    for edge in list(sheet["edges"]):
        if edge["to_node_id"] in duplicate:
            extra = dict(
                edge,
                to_node_id=duplicate[edge["to_node_id"]],
                from_node_id=duplicate.get(edge["from_node_id"], edge["from_node_id"]),
            )
            extra.pop("id", None)
            sheet["edges"].append(extra)
    await request("PUT", base, json={"nodes": sheet["nodes"], "edges": sheet["edges"]})
    refused = await auth_client.post(f"/api/v1/{base}/pls-variant", json=payload)
    assert refused.status_code == 409
    assert (await request("GET", path))["evidence"] == original["evidence"]
    assert (await request("GET", f"{base}/versions/{revision}"))["snapshot"] == frozen
    edited = (await request("POST", f"{base}/execute", json={}))["run_id"]
    updated = await request("GET", f"runs/{edited}/evidence?project_id={project}")
    assert updated["run"]["workflow_version_id"] != revision
    assert (await request("GET", path))["run"]["workflow_version_id"] == revision
    artifact = (await test_session.scalars(select(ModelArtifact).where(ModelArtifact.source_run_id == run))).one()
    assert (artifact.project_id, artifact.workflow_id, artifact.workflow_version_id, artifact.node_id) == (
        project,
        sheet["id"],
        revision,
        "model_1",
    )

    # Resolve both fits after the original sheet has changed.
    from spectra_sherpa.app.core import security
    from spectra_sherpa.app.models.data_egress import UserEgressDefaults
    from spectra_sherpa.app.services.inspection_bridge import InspectionBridge
    from spectra_sherpa.app.services.inspection_grants import (
        InspectionAccessDenied,
        issue_inspection_credential,
        revoke_inspection_credential,
    )

    monkeypatch.setattr(security, "is_egress_enabled", lambda: True)
    test_session.add(UserEgressDefaults(user_id=test_user.id, allow_llm_chat=True, allow_llm_context=True))
    other = (
        await test_session.scalars(select(ModelArtifact).where(ModelArtifact.source_run_id == result["run_id"]))
    ).one()
    uids = [artifact.artifact_uid, other.artifact_uid]
    grant = await issue_inspection_credential(
        test_session, test_user, project, "Claude", project_summaries=True, retained_results=True
    )
    await test_session.commit()
    for rid, expected_study in [(run, study), (result["run_id"], None), (edited, None)]:
        facts = await InspectionBridge().call(
            db_session.async_session,
            token=grant.token,
            client_id=grant.identity.client_id,
            project_id=project,
            operation="get_results",
            arguments={"run_id": rid},
        )
        assert facts["retained_context"].get("study_binding") == expected_study
    by_model = await InspectionBridge().call(
        db_session.async_session,
        token=grant.token,
        client_id=grant.identity.client_id,
        project_id=project,
        operation="compare_models",
        arguments={"artifact_uids": uids},
    )
    assert [item["model"]["artifact_uid"] for item in by_model["models"]] == uids
    held = next(x for x in by_model["sections"] if x["role"] == "held_out")
    expected = next(x for x in comparison["pairs"][0]["sections"] if x["role"] == "held_out")
    assert held["state"] == "comparable"
    assert held["metric_values"]["rmse"] == expected["metric_values"]["rmse"]

    siblings = (
        await test_session.scalars(
            select(ModelArtifact).where(ModelArtifact.source_run_id == edited).order_by(ModelArtifact.node_id)
        )
    ).all()
    assert len(siblings) == 2
    same_run = await InspectionBridge().call(
        db_session.async_session,
        token=grant.token,
        client_id=grant.identity.client_id,
        project_id=project,
        operation="compare_models",
        arguments={"artifact_uids": [m.artifact_uid for m in siblings]},
    )
    assert [m["evaluator_node_id"] for m in same_run["models"]] == ["eval_1", "eval_2"]
    scores = next(x for x in same_run["sections"] if x["role"] == "held_out")["metric_values"]["rmse"]
    assert scores["right"] == pytest.approx(held["metric_values"]["rmse"]["left"])
    assert scores["left"] != pytest.approx(scores["right"])

    from spectra_sherpa.app.services import inspection_model_comparison

    monkeypatch.setattr(inspection_model_comparison, "heldout_regression_evaluator_nodes", lambda *_: ["a", "b"])
    ambiguous = await InspectionBridge().call(
        db_session.async_session,
        token=grant.token,
        client_id=grant.identity.client_id,
        project_id=project,
        operation="compare_models",
        arguments={"artifact_uids": uids},
    )
    missing = next(x for x in ambiguous["sections"] if x["role"] == "held_out")
    assert missing["state"] == "unavailable" and missing["metric_values"] == {}

    # The second pass can reopen both manifests after the initial grant check.
    from spectra_sherpa.app.services import inspection_bridge

    verify = inspection_bridge.authorize_model_comparison

    async def revoke_during_comparison(*args):
        await verify(*args)
        async with db_session.async_session.begin() as db:
            await revoke_inspection_credential(db, test_user, grant.identity.client_id)

    monkeypatch.setattr(inspection_bridge, "authorize_model_comparison", revoke_during_comparison)
    with pytest.raises(InspectionAccessDenied):
        await InspectionBridge().call(
            db_session.async_session,
            token=grant.token,
            client_id=grant.identity.client_id,
            project_id=project,
            operation="compare_models",
            arguments={"artifact_uids": uids},
        )


def personal_file(
    n=40, units="absorbance", shift=0, repeat=False, assignment=False, target_units="%", copied=False, missing=False
):
    rng = np.random.default_rng(14)
    ids = [f"new-{i}" for i in range(n)]
    table = {"specimen_id": ids if not repeat else ["same"] * n, "sample_id": ids}
    if assignment:
        table["provider_phase"] = ["training"] * n
    if missing:
        del table["specimen_id"]
    values = rng.normal(size=(n, 229))
    if copied:
        from spectra_sherpa.app.lib.local_example_pack import BUNDLED_PACK
        from spectra_sherpa.app.services.fruit_evidence import fruit_claim
        from spectra_sherpa.io import ingest, select_asset

        study = select_asset(ingest(BUNDLED_PACK / fruit_claim()["source"]["bundled_file"]), asset_id=None)
        values[2] = study.dataset.X[13]
    data = SherpaDataset(
        X=values,
        feature_axis=SpectralAxis(
            values=np.arange(381.0, 1066.0, 3.0) + shift, units="nm", title="Wavelength", quantity="wavelength"
        ),
        sample_axis=SampleAxis(labels=ids, sample_table=table),
        domain=DomainContext(technique="NIR"),
        units=units,
        data_role="X_spectra",
        target=rng.uniform(40, 90, size=n),
        target_context=TargetContext(
            target_name="Water content",
            target_names=["Water content"],
            selected_target="Water content",
            target_type="continuous",
            target_units=target_units,
        ),
    )
    return build_export_artifact(data, filename="personal.csv", format="portable_csv")


@pytest.mark.asyncio
@pytest.mark.parametrize("crlf", [False, True], ids=["original", "windows"])
async def test_transfer_to_personal_data(auth_client, test_session, test_user, saved_water_pcr, crlf):
    request, project, sheet, base, _, _, run, path, original, digest = saved_water_pcr
    experiment = Experiment(
        user_id=test_user.id, project_id=project, name="New water study", description="", metadata_path="{}"
    )
    test_session.add(experiment)
    await test_session.flush()
    file = ExperimentFile(
        experiment_id=experiment.id, file_path="raw/personal.csv", file_type="csv", stage="raw", file_size_bytes=1
    )
    test_session.add(file)
    await test_session.commit()
    dest = experiment_dir(experiment.id) / file.file_path
    dest.parent.mkdir(parents=True, exist_ok=True)
    endpoint = f"{base}/personal-pcr"
    payload = dict(
        project_id=project,
        run_id=run,
        model_node_id="model_1",
        definition_sha256=digest,
        experiment_id=experiment.id,
        file_id=file.id,
        name="New water PCR",
        split_method="random",
        test_size=0.25,
        random_seed=17,
    )

    def install(**kwargs):
        artifact = personal_file(**kwargs)
        # Preserve exactly the bytes covered by the portable export digest on every OS.
        dest.write_bytes(artifact["content"].encode("utf-8"))
        assert hashlib.sha256(dest.read_bytes()).hexdigest() == artifact["content_sha256"]
        payload["target_authority"] = dict(
            column="Water content",
            target_type="continuous",
            units=kwargs.get("target_units", "%"),
            source_digest=artifact["content_sha256"],
        )

    install()
    other = (await request("POST", "projects", json={"name": "Other"}))["id"]
    elsewhere = Experiment(
        user_id=test_user.id, project_id=other, name="Other data", description="", metadata_path="{}"
    )
    test_session.add(elsewhere)
    await test_session.commit()
    missing_plan = {k: v for k, v in payload.items() if k != "random_seed"}
    assert (await auth_client.post(f"/api/v1/{endpoint}", json=missing_plan)).status_code == 422
    for change, status in [
        ({"experiment_id": elsewhere.id}, 404),
        ({"target_authority": {**payload["target_authority"], "source_digest": "a" * 64}}, 400),
        ({"project_id": project + 1}, 404),
        ({"definition_sha256": "f" * 64}, 409),
        ({"split_method": "sequential"}, 422),
        ({"n_components": 2}, 422),
        ({"test_size": 0.95}, 422),
    ]:
        refusal = await auth_client.post(f"/api/v1/{endpoint}", json={**payload, **change})
        assert refusal.status_code == status, refusal.text
    # Windows text-mode translation changes the source after target selection.
    original_bytes = dest.read_bytes()
    translated = original_bytes.replace(b"\n", b"\r\n")
    assert translated != original_bytes
    dest.write_bytes(translated)
    refusal = await auth_client.post(f"/api/v1/{endpoint}", json=payload)
    assert refusal.status_code == 400, refusal.text
    assert "could not be admitted" in refusal.json()["detail"]
    for options in [
        {"shift": 1},
        {"units": None},
        {"units": "counts"},
        {"repeat": True},
        {"copied": True},
        {"missing": True},
        {"assignment": True},
        {"target_units": "mg"},
        {"n": 6},
    ]:
        install(**options)
        refusal = await auth_client.post(f"/api/v1/{endpoint}", json=payload)
        assert refusal.status_code == 422, (options, refusal.text)
    # Select either encoding explicitly. A later replacement must invalidate the selection.
    install()
    selected, replacement = (translated, original_bytes) if crlf else (original_bytes, translated)
    dest.write_bytes(selected)
    payload["target_authority"]["source_digest"] = hashlib.sha256(selected).hexdigest()
    expected = admit_target_authority(payload["target_authority"], optional=False)
    assert expected is not None
    assert await test_session.scalar(select(Workflow.id).where(Workflow.name == payload["name"])) is None
    result = await request("POST", endpoint, json=payload)
    assert await test_session.scalar(select(ExecutionRun.id).where(ExecutionRun.workflow_id == result["id"])) is None
    assert result["id"] != sheet["id"]
    params = {n["node_type"]: n["parameters"] for n in result["nodes"]}
    assert params["model.fitted_pcr"] == {"n_components": 5, "scale": False}
    assert params["data.train_test_split"] == {"split_method": "random", "test_size": 0.25, "random_seed": 17}
    assert params["data.file_load"]["file_id"] == file.id
    assert not result.get("template_origin") and not result.get("variant_origin")
    dest.write_bytes(replacement)
    rejected = await request("POST", f"workflows/{result['id']}/execute", json={})
    assert rejected["status"] == "error", rejected["error"]
    assert "selected target no longer matches" in rejected["error"]
    assert rejected["run_id"] is not None
    assert (
        await test_session.scalar(select(ModelArtifact.id).where(ModelArtifact.source_run_id == rejected["run_id"]))
        is None
    )
    dest.write_bytes(selected)
    new_run = (await request("POST", f"workflows/{result['id']}/execute", json={}))["run_id"]
    saved = await request("GET", f"runs/{new_run}/evidence?project_id={project}")
    assert saved["run"]["status"] == "completed"
    assert saved["params_snapshot"]["data_1"]["target_authority"] == expected.canonical_dict()
    definition = (await request("GET", f"runs/{new_run}/outputs/__workflow__/definition?project_id={project}"))["value"]
    assert all(not definition.get(k) for k in ("variant_origin", "template_origin", "study_binding"))
    assert saved["params_snapshot"]["model_1"] == original["params_snapshot"]["model_1"]
    assert (
        saved["params_snapshot"]["data_1"]["target_authority"]
        != original["params_snapshot"]["data_1"]["target_authority"]
    )
    assert "fruit_comparison" not in saved["evidence"]["outputs"]["__workflow__"]
    assert original["evidence"] == (await request("GET", path))["evidence"]


@pytest.mark.asyncio
async def test_fruit_claim_requires_retained_populations(saved_water_pcr, test_session):
    """Equal summary statistics cannot prove that the deposited split was evaluated."""
    from types import SimpleNamespace

    from spectra_sherpa.app.schemas.run_evidence import RunEvidence
    from spectra_sherpa.app.services.inspection_science import _metrics
    from spectra_sherpa.app.services.run_output_retention import read_output, retain_output
    from spectra_sherpa.app.services.run_validation_summary import validation_summary

    _, _, _, _, _, frozen, run_id, _, _, _ = saved_water_pcr
    run = await test_session.get(ExecutionRun, run_id)
    original = RunEvidence.model_validate(run.evidence_completeness)
    definition = read_output(run.user_id, original.outputs["__workflow__"]["definition"])
    assert _metrics(run, "a" * 64)["retained_context"]["study_binding"] == frozen["study_binding"]
    for case in ("training", "prediction", "evaluator", "wrong_fit", "units", "count", "missing_train"):
        evidence = original.model_copy(deep=True)
        if case == "missing_train":
            del evidence.outputs["partition_1"]["X_train"]
        else:
            node, port = {
                "training": ("partition_1", "X_train"),
                "prediction": ("partition_1", "X_test"),
            }.get(case, ("eval_1", "comparison"))
            value = read_output(run.user_id, evidence.outputs[node][port])
            if case in ("training", "prediction"):
                value["y_axis"]["sample_table"]["sample_id"].reverse()
            elif case == "evaluator":
                value["metadata"]["sample_ids"].reverse()
            elif case == "wrong_fit":
                value["metadata"]["population_authority"]["fitted_populations"] = [["partition_1", "test"]]
            elif case == "units":
                value["metadata"]["target_units"] = ["mg"]
            else:
                value["statistics"]["targets"][0]["metrics"]["n_samples"] -= 1
            evidence.outputs[node][port] = retain_output(run.user_id, value, role=port)
        snapshot = SimpleNamespace(
            **{
                k: getattr(run, k)
                for k in ("id", "workflow_id", "user_id", "status", "integrity_hash", "params_snapshot")
            },
            evidence_completeness=evidence.model_dump(),
        )
        summary = validation_summary(snapshot, definition)
        inspected = _metrics(snapshot, "a" * 64)
        assert summary["fruit_comparison"] is None, case
        assert inspected["fruit_comparison"] is None, case
        assert inspected["retained_context"]["study_binding"] is None, case
        if case in ("missing_train", "training", "prediction"):
            assert any(row["node_id"] == "eval_1" for row in inspected["regression_results"]), case


@pytest.mark.asyncio
async def test_inconsistent_fruit_receipt_cannot_authorize_a_new_sheet(auth_client, saved_water_pcr, test_session):
    """A matching partition cannot rescue an unsupported published comparison."""
    from spectra_sherpa.app.schemas.run_evidence import RunEvidence
    from spectra_sherpa.app.services.run_output_retention import read_output, retain_output

    _, project, sheet, base, _, _, run_id, _, _, digest = saved_water_pcr
    run = await test_session.get(ExecutionRun, run_id)
    evidence = RunEvidence.model_validate(run.evidence_completeness)
    outputs = evidence.outputs["__workflow__"]
    receipt = read_output(run.user_id, outputs["fruit_comparison"])
    receipt["rmsep_percent"]["observed"] += 1
    outputs["fruit_comparison"] = retain_output(run.user_id, receipt, role="fruit_comparison")
    run.evidence_completeness = evidence.model_dump(mode="json")
    await test_session.commit()

    parent = dict(project_id=project, run_id=run_id, model_node_id="model_1", definition_sha256=digest)
    pls = await auth_client.post(f"/api/v1/{base}/pls-variant", json={**parent, "method": "manual_pls"})
    personal = await auth_client.post(
        f"/api/v1/{base}/personal-pcr",
        json=dict(
            **parent,
            experiment_id=999999,
            file_id=999999,
            name="Fresh PCR",
            split_method="random",
            test_size=0.25,
            random_seed=17,
            target_authority=dict(column="Water content", target_type="continuous", units="%", source_digest="a" * 64),
        ),
    )
    # Both routes must reject the parent before looking up any personal data.
    assert (pls.status_code, personal.status_code) == (409, 409)
    sheets = await test_session.scalars(select(Workflow.id).where(Workflow.project_id == project))
    assert sheets.all() == [sheet["id"]]


@pytest.mark.asyncio
async def test_personal_pcr_uses_the_saved_dataset_identity(auth_client, test_session, saved_water_pcr):
    request, project, _, base, _, _, run, path, original, digest = saved_water_pcr
    experiment = await request("POST", "experiments", json={"name": "Personal", "metadata": {}, "project_id": project})
    eid = experiment["id"]
    content = personal_file()["content"].encode()
    file = await request(
        "POST",
        f"experiments/{eid}/files",
        data={"stage": "raw", "data_role": "X_spectra"},
        files={"file": ("personal.csv", content, "text/csv")},
    )
    views = f"experiments/{eid}/dataset-views"
    selection = {"stage": "raw", "selected_file_ids": [file["id"]]}
    raw = await request("POST", views, json={**selection, "name": "Raw"})
    authority = {
        "column": "Water content",
        "target_type": "continuous",
        "units": "%",
        "source_digest": raw["selection"]["scientific_collection_sha256"],
    }
    view = await request("POST", views, json={**selection, "name": "Water", "target_authority": authority})
    payload = dict(
        project_id=project,
        run_id=run,
        model_node_id="model_1",
        definition_sha256=digest,
        experiment_id=eid,
        file_id=file["id"],
        dataset_view_id=view["id"],
        dataset_view_sha256=view["selection_sha256"],
        target_authority=authority,
        name="Water transfer",
        split_method="random",
        test_size=0.25,
        random_seed=0,
    )
    endpoint = f"{base}/personal-pcr"
    for change, expected in [
        ({"dataset_view_sha256": None}, 422),
        ({"dataset_view_id": None}, 422),
        ({"dataset_view_sha256": "b" * 64}, 409),
        ({"dataset_view_id": raw["id"], "dataset_view_sha256": raw["selection_sha256"]}, 409),
        ({"target_authority": {**authority, "source_digest": hashlib.sha256(content).hexdigest()}}, 409),
    ]:
        response = await auth_client.post(f"/api/v1/{endpoint}", json={**payload, **change})
        assert response.status_code == expected, response.text
    assert await test_session.scalar(select(Workflow.id).where(Workflow.name == payload["name"])) is None
    created = await request("POST", endpoint, json=payload)
    wid = created["id"]
    assert await test_session.scalar(select(ExecutionRun.id).where(ExecutionRun.workflow_id == wid)) is None
    params = next(n["parameters"] for n in created["nodes"] if n["node_type"] == "data.collection_load")
    assert params["dataset_view_sha256"] == view["selection_sha256"]
    assert params["selected_file_ids"] == [str(file["id"])]
    context = await request("GET", f"workflows/{wid}/data-selections/data_1")
    assert context["current_revision"]["revision_number"] == 1
    result = await request("POST", f"workflows/{wid}/execute", json={})
    assert result["status"] == "completed", result.get("error")
    saved = await request("GET", f"runs/{result['run_id']}/evidence?project_id={project}")
    assert saved["params_snapshot"]["data_1"]["dataset_view_id"] == view["id"]
    assert saved["params_snapshot"]["data_1"]["target_authority"] == view["selection"]["target_authority"]
    assert "fruit_comparison" not in saved["evidence"]["outputs"]["__workflow__"]
    assert (await request("GET", path))["evidence"] == original["evidence"]
