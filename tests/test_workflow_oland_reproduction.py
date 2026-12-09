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
async def test_oland_workbench_replay(auth_client, test_session, monkeypatch):
    from spectra_sherpa.app.core.template_loader import TemplateLoader
    from spectra_sherpa.app.db import session as db_session
    from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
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
    run = await request("POST", f"workflows/{workflow['id']}/execute", json={})
    assert run["status"] == "completed", run.get("error")

    comparison = (
        await request(
            "GET",
            f"runs/{run['run_id']}/outputs/__workflow__/reproduction",
            params={"project_id": project["id"]},
        )
    )["value"]
    assert comparison["status"] == "Reproduced", comparison
    assert len(comparison["components"]) == 10
    assert comparison["population"] == claim["population"]
    for row, expected in zip(comparison["components"], claim["metric"]["components"], strict=True):
        assert row["component"] == expected["component"]
        assert row["published_value"] == expected["published_value"]
        assert row["absolute_tolerance"] == expected["absolute_tolerance"]
        assert abs(Decimal(str(row["difference_pp"]))) <= Decimal(expected["absolute_tolerance"])
        assert row["within_tolerance"]

    report = await request("GET", f"workflows/{workflow['id']}/export/report-data", params={"run_ids": run["run_id"]})
    assert report["runs"][0]["reproduction"] == comparison
    assert any(node["node_type"] == "model.pca" for node in report["runs"][0]["saved_definition"]["nodes"])
