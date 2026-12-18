"""Workbench-only method variants preserve the saved run and its partition."""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from spectra_sherpa.app.core.template_loader import TemplateLoader
from spectra_sherpa.app.db import session as db_session
from spectra_sherpa.app.models.model_artifact import ModelArtifact
from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
from spectra_sherpa.app.types import ensure_type_registry_loaded


@pytest.mark.asyncio
async def test_exploratory_pls_from_retained_pcr(auth_client, test_session, test_user, monkeypatch):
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
    from spectra_sherpa.app.services.inspection_grants import issue_inspection_credential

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
