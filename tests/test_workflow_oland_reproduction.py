"""Replay the published claim through Workbench and reopen retained evidence."""

from __future__ import annotations

from decimal import Decimal

import numpy as np
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from spectra_sherpa.app.lib.local_example_pack import BUNDLED_PACK
from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset
from spectra_sherpa.app.services.reproduction_evidence import (
    _variance_comparison,
    oland_claim,
    oland_graph_issue,
    oland_population_issue,
)


def test_oland_variance_outside_tolerance():
    claim = oland_claim()
    components = claim["metric"]["components"]
    ratios = [float(Decimal(row["published_value"]) / 100) for row in components]
    ratios[0] = 0.6545  # Inclusive lower boundary.
    ratios[1] = 0.23551
    rows = _variance_comparison(claim, ratios)
    assert rows[0]["within_tolerance"]
    assert not rows[1]["within_tolerance"]
    assert all(row["within_tolerance"] for row in rows[2:])


def test_oland_population_mismatch():
    claim = oland_claim()
    dataset = SherpaDataset(X=np.zeros((103, 317)))
    dataset.set_extra("ingestion.authority", {"source_members": [{"sha256": claim["source"]["sha256"]}]})
    assert oland_population_issue(dataset, claim) == "population_mismatch"


@pytest.mark.asyncio
async def test_oland_workbench_replay(auth_client, test_session, monkeypatch, tmp_path):
    from spectra_sherpa.app.core.template_loader import TemplateLoader
    from spectra_sherpa.app.db import session as db_session
    from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
    from spectra_sherpa.app.services import run_environment
    from spectra_sherpa.app.services.audit.reproducibility import _reset_environment_snapshot_for_tests
    from spectra_sherpa.app.types import ensure_type_registry_loaded

    ensure_type_registry_loaded()
    claim = oland_claim()
    with (BUNDLED_PACK / claim["source"]["bundled_file"]).open("rb") as fixture:
        assert fixture.read(8) != b"version ", "Hydrate the Öland fixture with git lfs pull"

    monkeypatch.delenv("SPECTRA_LOCAL_EXAMPLE_PACK", raising=False)
    monkeypatch.setattr(db_session, "async_session", async_sessionmaker(test_session.bind, expire_on_commit=False))
    data = next(item for item in TemplateLoader().load_all() if item["slug"] == claim["template"]["id"])
    test_session.add(WorkflowTemplate(**data))
    await test_session.commit()

    async def request(method, path, **kwargs):
        response = await auth_client.request(method, f"/api/v1/{path}", **kwargs)
        assert response.is_success, response.text
        return response.json()

    templates = (await request("GET", "workflow-templates", params={"limit": 200}))["templates"]
    (template,) = [item for item in templates if item["slug"] == claim["template"]["id"]]
    project = await request("POST", "projects", json={"name": "Öland PCA replay"})
    workflow = await request(
        "POST",
        f"workflow-templates/{template['id']}/instantiate",
        json={"workflow_name": "Öland PCA", "project_id": project["id"], "launch_mode": "example"},
    )
    revision_file = tmp_path / "source-revision"
    revision_file.write_text("a" * 40)
    monkeypatch.setattr(run_environment, "SOURCE_REVISION", revision_file)
    _reset_environment_snapshot_for_tests()
    try:
        run = await request("POST", f"workflows/{workflow['id']}/execute", json={})
    finally:
        _reset_environment_snapshot_for_tests()
    # Reading saved evidence after a redeployment must keep the original build.
    revision_file.write_text("b" * 40)
    assert run["status"] == "completed", run.get("error")

    comparison = (
        await request(
            "GET",
            f"runs/{run['run_id']}/outputs/__workflow__/reproduction",
            params={"project_id": project["id"]},
        )
    )["value"]
    assert comparison["environment"]["build_sha"] == "a" * 40
    # Every published share matches, but the claim itself is only partly reproduced.
    assert comparison["status"] == "Partly reproduced", comparison
    assert len(comparison["components"]) == 10
    assert comparison["population"] == claim["population"]
    for row, expected in zip(comparison["components"], claim["metric"]["components"], strict=True):
        assert row["component"] == expected["component"]
        assert row["published_value"] == expected["published_value"]
        assert row["absolute_tolerance"] == expected["absolute_tolerance"]
        assert abs(Decimal(str(row["difference_pp"]))) <= Decimal(expected["absolute_tolerance"])
        assert row["within_tolerance"]
    # Independently diagonalize the sample Gram matrix from all 317 CSV columns.
    x = np.loadtxt(BUNDLED_PACK / claim["source"]["bundled_file"], delimiter=",", skiprows=2, usecols=range(1, 318))
    assert x.shape == (104, 317)
    z = (x - x.mean(axis=0)) / x.std(axis=0)
    gram = z @ z.T / (len(z) - 1)
    eigenvalues = np.linalg.eigvalsh(gram)[::-1][:10]
    np.testing.assert_allclose(
        [row["observed_percent"] for row in comparison["components"]],
        eigenvalues * 100 / np.trace(gram),
        rtol=1e-9,
        atol=0,
    )

    report = await request("GET", f"workflows/{workflow['id']}/export/report-data", params={"run_ids": run["run_id"]})
    assert report["runs"][0]["reproduction"] == comparison
    saved = report["runs"][0]["saved_definition"]
    assert any(node["node_type"] == "model.pca" for node in saved["nodes"])
    # A repeated step id must not hide behind the last copy.
    graph = {"nodes": saved["nodes"], "edges": saved["edges"]}
    assert oland_graph_issue(graph, claim) is None
    repeated = {**graph, "nodes": [{**saved["nodes"][0], "node_type": "data.unknown"}, *saved["nodes"]]}
    assert oland_graph_issue(repeated, claim) == "settings_mismatch"


@pytest.mark.asyncio
async def test_oland_starter_runs_on_the_my_dataset_selection(auth_client, test_session, monkeypatch):
    """My Dataset binds its selection through the collection loader (staging finding #22)."""
    from spectra_sherpa.app.core.template_loader import TemplateLoader
    from spectra_sherpa.app.db import session as db_session
    from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
    from spectra_sherpa.app.types import ensure_type_registry_loaded

    ensure_type_registry_loaded()
    claim = oland_claim()
    monkeypatch.delenv("SPECTRA_LOCAL_EXAMPLE_PACK", raising=False)
    monkeypatch.setattr(db_session, "async_session", async_sessionmaker(test_session.bind, expire_on_commit=False))
    data = next(item for item in TemplateLoader().load_all() if item["slug"] == claim["template"]["id"])
    test_session.add(WorkflowTemplate(**data))
    await test_session.commit()

    async def request(method, path, **kwargs):
        response = await auth_client.request(method, f"/api/v1/{path}", **kwargs)
        assert response.is_success, response.text
        return response.json()

    project = await request("POST", "projects", json={"name": "Öland from My Dataset"})
    experiment = await request(
        "POST",
        "experiments",
        json={"name": "Öland", "metadata": {"source_kind": "builtin_reference"}, "project_id": project["id"]},
    )
    imported = await request(
        "POST",
        f"experiments/{experiment['id']}/import-reference",
        json={"datasets": [{"source": "builtin", "name": "prepared-dryad-grassland-hyspex-species-manual"}]},
    )
    (oland_file,) = imported["files"]
    templates = (await request("GET", "workflow-templates", params={"limit": 200}))["templates"]
    (template,) = [item for item in templates if item["slug"] == claim["template"]["id"]]
    workflow = await request(
        "POST",
        f"workflow-templates/{template['id']}/instantiate",
        json={
            "workflow_name": "Öland PCA",
            "project_id": project["id"],
            "launch_mode": "user",
            "data_bindings": {"data_1": {"experiment_id": experiment["id"], "file_ids": [oland_file["id"]]}},
        },
    )
    run = await request("POST", f"workflows/{workflow['id']}/execute", json={})
    assert run["status"] == "completed", run.get("error")
    comparison = (
        await request(
            "GET",
            f"runs/{run['run_id']}/outputs/__workflow__/reproduction",
            params={"project_id": project["id"]},
        )
    )["value"]
    assert comparison["status"] == "Partly reproduced", comparison
    assert len(comparison["components"]) == 10


def test_a_selection_with_more_than_the_oland_member_is_refused_with_a_reason():
    from spectra_sherpa.app.services.reproduction_evidence import oland_graph_issue, oland_issue_message

    claim = oland_claim()
    dataset = SherpaDataset(X=np.zeros((104, 317)))
    dataset.set_extra(
        "ingestion.authority",
        {"source_members": [{"sha256": claim["source"]["sha256"]}, {"sha256": "0" * 64}]},
    )
    assert oland_population_issue(dataset, claim) == "source_mismatch"
    assert "Grassland hyspex species" in oland_issue_message("source_mismatch")
    collection_graph = {
        "nodes": [
            {"node_id": "data_1", "node_type": "data.collection_load", "parameters": {}},
            {
                "node_id": "model_1",
                "node_type": "model.pca",
                "parameters": {"n_components": claim["settings"]["n_components"], "standardized": True},
            },
        ],
        "edges": [{"from_node_id": "data_1", "from_output": "default", "to_node_id": "model_1", "to_input": "default"}],
    }
    assert oland_graph_issue(collection_graph, claim) is None
    collection_graph["nodes"].append({"node_id": "extra", "node_type": "preprocess.normalize", "parameters": {}})
    assert oland_graph_issue(collection_graph, claim) == "settings_mismatch"


@pytest.mark.parametrize(
    "case",
    ["legacy", "miss", "delta", "observed", "pass_flag", "source", "settings"],
)
def test_saved_report_and_inspection_agree(case, tmp_path, monkeypatch):
    from copy import deepcopy
    from dataclasses import replace
    from types import SimpleNamespace

    from spectra_sherpa.app.api.v1.routes.workflow_export import _saved_report_reproduction
    from spectra_sherpa.app.schemas.run_evidence import RunEvidence
    from spectra_sherpa.app.services import run_output_retention as retention
    from spectra_sherpa.app.services.inspection_reproduction import retained_reproduction
    from spectra_sherpa.app.services.run_population_summary import RetainedDefinitionRead

    monkeypatch.setattr(retention, "settings", replace(retention.settings, data_dir=tmp_path))
    claim = deepcopy(oland_claim())
    ratios = [float(Decimal(row["published_value"]) / 100) for row in claim["metric"]["components"]]
    ratios[0] = 0.6545 if case != "miss" else 0.65449
    report = {
        "schema_version": 1,
        "claim_id": claim["id"],
        "claim_revision": claim["revision"],
        **{key: claim[key] for key in ("publication", "population", "source", "template", "settings")},
        "status": "Unverified" if case == "miss" else "Reproduced",
        "reason": "outside_published_tolerance" if case == "miss" else None,
        "components": _variance_comparison(claim, ratios),
    }
    row = report["components"][0]
    if case == "delta":
        row["difference_pp"] = 0.0
    elif case == "observed":
        row["observed_percent"] = 52.0
    elif case == "pass_flag":
        row.update(observed_percent=65.4, difference_pp=-0.1, within_tolerance=True)
    elif case == "source":
        report["source"]["sha256"] = "a" * 64
    elif case == "settings":
        report["settings"]["n_components"] = 9
    raw = retention.retain_run_outputs(1, {"__workflow__": {"reproduction": report}}, {})
    run = SimpleNamespace(user_id=1, evidence_completeness=raw)
    item = RunEvidence.model_validate(raw).outputs["__workflow__"]["reproduction"]
    saved = _saved_report_reproduction(run, RetainedDefinitionRead())
    inspected = retained_reproduction(1, item)
    assert saved["status"] == inspected.status == ("Partly reproduced" if case == "legacy" else "Unverified")
    assert saved["reason"] == inspected.reason
    assert saved["components"] == [row.model_dump() for row in inspected.components]
    if case == "miss":
        from spectra_sherpa.app.services.inspection_claims import retained_claims

        claims = retained_claims(SimpleNamespace(status="completed"), None, None, [], [], inspected)
        assert len(claims) == 10
        assert [c.agreement for c in claims] == [row.within_tolerance for row in inspected.components]
        assert not all(c.agreement for c in claims)
    if case in {"legacy", "miss"}:
        assert saved["components"] == report["components"]
        assert saved["reason"] == report["reason"]
    else:
        assert saved["reason"] == "retained_comparison_unavailable"
        assert not saved["components"]
    assert retention.read_output(1, item) == report
