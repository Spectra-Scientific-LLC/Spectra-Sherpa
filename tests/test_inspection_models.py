"""Local model reads bind recorded parents and recheck the live grant."""

import pytest
from sqlalchemy import update

from spectra_sherpa.app.models.execution_run import ExecutionRun
from spectra_sherpa.app.models.model_artifact import ModelArtifact
from spectra_sherpa.app.models.workflow_version import WorkflowVersion
from spectra_sherpa.app.services import inspection_bridge as bridge
from spectra_sherpa.app.services.inspection_grants import InspectionAccessDenied, revoke_inspection_credential
from tests.inspection_navigation_fixtures import navigation  # noqa: F401


async def test_model_pages_and_saved_training_nodes(navigation):  # noqa: F811
    nav = navigation
    first, second, third = nav.artifacts[:3]
    page = await nav.read("ClaudeA", "list_models", limit=1)
    assert page["next_offset"] == 1
    assert page["items"][0]["artifact_uid"] == first.artifact_uid
    rest = await nav.read("ClaudeA", "list_models", offset=1)
    assert [m["artifact_uid"] for m in rest["items"]] == [second.artifact_uid, third.artifact_uid]
    assert rest["next_offset"] is None
    for args in (dict(workflow_id=first.workflow_id), dict(run_id=first.source_run_id)):
        rows = (await nav.read("ChatGPTA", "list_models", **args))["items"]
        assert [m["training"]["node_id"] for m in rows] == ["fit", "fit_2"]
        assert rows[0]["revision"]["workflow_version_id"] == first.workflow_version_id
    detail = await nav.read("ClaudeA", "inspect_model", artifact_uid=first.artifact_uid)
    assert detail["training"] == rows[0]["training"]
    assert detail["storage_verified"] is False
    assert detail["responses"] is None and detail["latest_qualification_event"] is None
    assert not {"artifact_dir", "metrics_json", "feature_axis_json", "integrity_hash", "manifest"} & detail.keys()


@pytest.mark.parametrize("field", ["source_run_id", "workflow_version_id", "workflow_id"])
async def test_conflicting_parents_hidden_before_paging(navigation, field):  # noqa: F811
    nav = navigation
    first, other = nav.artifacts[0], nav.artifacts[-1]
    async with nav.sessions.begin() as db:
        await db.execute(
            update(ModelArtifact).where(ModelArtifact.id == first.id).values({field: getattr(other, field)})
        )
    page = await nav.read("ClaudeA", "list_models", limit=2)
    assert len(page["items"]) == 2 and page["next_offset"] is None
    for uid in (first.artifact_uid, other.artifact_uid):
        with pytest.raises(bridge.InspectionRefused, match="object_unavailable"):
            await nav.read("ClaudeA", "inspect_model", artifact_uid=uid)
    assert not (await nav.read("ClaudeA", "list_models", run_id=other.source_run_id))["items"]


@pytest.mark.parametrize("case", ["legacy", "unrecorded", "wrong_node"])
async def test_no_inferred_training_link(navigation, case):  # noqa: F811
    nav = navigation
    model = nav.artifacts[0]
    async with nav.sessions.begin() as db:
        if case == "unrecorded":
            await db.execute(
                update(ExecutionRun).where(ExecutionRun.id == model.source_run_id).values(produced_artifact_uids=[])
            )
        else:
            values = {"node_id": "fit_2"} if case == "wrong_node" else {"source_run_id": None}
            await db.execute(update(ModelArtifact).where(ModelArtifact.id == model.id).values(**values))
    detail = await nav.read("ClaudeA", "inspect_model", artifact_uid=model.artifact_uid)
    assert detail["training"] is None and detail["revision"] is None


async def test_revoke_between_page_and_detail(navigation, test_user):  # noqa: F811
    nav = navigation
    uid = nav.artifacts[0].artifact_uid
    for op, args in (("list_models", {"offset": 1}), ("inspect_model", {"artifact_uid": uid})):
        with pytest.raises(bridge.InspectionRefused, match="model_consent_required"):
            await nav.read("SummaryA", op, **args)
    await nav.read("ClaudeA", "list_models", limit=1)
    async with nav.sessions.begin() as db:
        await revoke_inspection_credential(db, test_user, nav.grants["ClaudeA"].identity.client_id)
    for op, args in (("list_models", {"offset": 1}), ("inspect_model", {"artifact_uid": uid})):
        with pytest.raises(InspectionAccessDenied):
            await nav.read("ClaudeA", op, **args)
        await nav.read("ChatGPTA", op, **args)


@pytest.mark.parametrize("op", ["list_models", "inspect_model"])
async def test_move_during_read(navigation, monkeypatch, op):  # noqa: F811
    nav = navigation
    model = nav.artifacts[0]
    original = bridge.read_inspection

    async def move(*args):
        result = await original(*args)
        async with nav.sessions.begin() as db:
            await db.execute(
                update(ModelArtifact).where(ModelArtifact.id == model.id).values(project_id=nav.projects["C"].id)
            )
        return result

    monkeypatch.setattr(bridge, "read_inspection", move)
    args = {"artifact_uid": model.artifact_uid} if op == "inspect_model" else {}
    with pytest.raises(bridge.InspectionRefused, match="object_unavailable"):
        await nav.read("ClaudeA", op, **args)


async def test_only_verified_model_and_matching_qualification_history(navigation, monkeypatch):  # noqa: F811
    from spectra_sherpa.app.models.dataset_view import DatasetView
    from spectra_sherpa.app.models.experiment import Experiment
    from spectra_sherpa.app.models.saved_model_qualification import SavedModelQualificationRecord
    from spectra_sherpa.app.services import inspection_models

    nav = navigation
    model = nav.artifacts[0]
    manifest = dict(
        artifact_uid=model.artifact_uid,
        node_id=model.node_id,
        model_type=model.model_type,
        response_identity={"names": ["Moisture"], "units": ["%"]},
    )
    monkeypatch.setattr(inspection_models, "verified_model_manifest", lambda _: manifest)
    async with nav.sessions.begin() as db:
        exp = Experiment(user_id=model.user_id, project_id=model.project_id, name="Validation", metadata_path="unused")
        db.add(exp)
        await db.flush()
        view = DatasetView(
            project_id=model.project_id,
            experiment_id=exp.id,
            created_by_user_id=model.user_id,
            name="External",
            name_key="external",
            selection={},
            selection_sha256="1" * 64,
        )
        db.add(view)
        await db.flush()
        for i, kind in enumerate(["assessment", "decision"]):
            db.add(
                SavedModelQualificationRecord(
                    user_id=model.user_id,
                    project_id=model.project_id,
                    artifact_uid=model.artifact_uid,
                    record_digest=str(i) * 64,
                    kind=kind,
                    model_integrity_hash="b" * 64 if i else model.integrity_hash,
                    manifest_digest="c" * 64,
                    application_plan_digest="d" * 64,
                    validation_view_id=view.id,
                    validation_view_digest=view.selection_sha256,
                    payload={"notes": "private"},
                )
            )
    detail = await nav.read("ClaudeA", "inspect_model", artifact_uid=model.artifact_uid)
    assert detail["storage_verified"] and detail["responses"] == [{"name": "Moisture", "unit": "%"}]
    assert detail["latest_qualification_event"] == "assessment" and "private" not in str(detail)
    manifest["node_id"] = "fit_2"
    refused = await nav.read("ClaudeA", "inspect_model", artifact_uid=model.artifact_uid)
    assert not refused["storage_verified"]
    assert refused["latest_qualification_event"] is None and refused["responses"] is None


async def test_comparison_requires_consent_and_exact_origin(navigation):  # noqa: F811
    nav = navigation
    first, second, *_, foreign = [m.artifact_uid for m in nav.artifacts]
    for client, pair, reason in [
        ("SummaryA", [first, second], "disclosure_denied"),
        ("ClaudeA", [foreign, second], "object_unavailable"),
        ("ClaudeA", [first, second], "model_origin_unavailable"),
    ]:
        with pytest.raises(bridge.InspectionRefused, match=reason):
            await nav.read(client, "compare_models", artifact_uids=pair)
    with pytest.raises(bridge.InspectionRefused):
        await nav.read("ClaudeA", "compare_models", artifact_uids=[first, first])


async def test_model_comparison_requires_units(navigation, monkeypatch):  # noqa: F811
    from spectra_sherpa.app.services import inspection_models

    def manifest(model):
        return dict(
            artifact_uid=model.artifact_uid,
            node_id=model.node_id,
            model_type=model.model_type,
            response_identity={"names": ["Moisture"], "units": [None]},
        )

    monkeypatch.setattr(inspection_models, "verified_model_manifest", manifest)
    with pytest.raises(bridge.InspectionRefused, match="model_response_unavailable"):
        await navigation.read(
            "ClaudeA", "compare_models", artifact_uids=[m.artifact_uid for m in navigation.artifacts[:2]]
        )


@pytest.mark.parametrize("change", ["parameters", "type", "edge", "missing_hash", "different_run", "layout"])
async def test_revision_must_describe_training_graph(navigation, change):  # noqa: F811
    nav = navigation
    model = nav.artifacts[0]
    async with nav.sessions.begin() as db:
        version = await db.get(WorkflowVersion, model.workflow_version_id)
        snapshot = dict(version.snapshot)
        node = dict(snapshot["nodes"][0])
        if change == "parameters":
            node["parameters"] = {"n_components": 9}
        elif change == "type":
            node["node_type"] = "model.fitted_pcr"
        elif change == "edge":
            snapshot["edges"] = [{"from_node_id": "fit", "to_node_id": "fit_2"}]
        elif change == "missing_hash":
            snapshot.pop("integrity_hash")
        elif change == "different_run":
            await db.execute(
                update(ExecutionRun).where(ExecutionRun.id == model.source_run_id).values(integrity_hash="0" * 64)
            )
        else:
            node["position_x"] = 900
        snapshot["nodes"] = [node, *snapshot["nodes"][1:]]
        version.snapshot = snapshot
    page = await nav.read("ClaudeA", "list_models", run_id=model.source_run_id)
    detail = await nav.read("ChatGPTA", "inspect_model", artifact_uid=model.artifact_uid)
    for item in (page["items"][0], detail):
        assert item["training"]["run_id"] == model.source_run_id
        assert item["workflow"]["workflow_id"] == model.workflow_id
        if change == "layout":
            assert item["revision"]["workflow_version_id"] == model.workflow_version_id
        else:
            assert item["revision"] is None


@pytest.mark.parametrize("operation", ["list_models", "inspect_model"])
async def test_changed_graph_before_model_release(navigation, monkeypatch, operation):  # noqa: F811
    nav = navigation
    model = nav.artifacts[0]
    original = bridge.read_inspection

    async def change_revision(*args):
        result = await original(*args)
        async with nav.sessions.begin() as db:
            version = await db.get(WorkflowVersion, model.workflow_version_id)
            version.snapshot = {**version.snapshot, "integrity_hash": "0" * 64}
        return result

    monkeypatch.setattr(bridge, "read_inspection", change_revision)
    args = {"artifact_uid": model.artifact_uid} if operation == "inspect_model" else {}
    with pytest.raises(bridge.InspectionRefused, match="object_unavailable"):
        await nav.read("ClaudeA", operation, **args)
