"""Hosted sites import the same server-local template examples as Data -> Example datasets."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from spectra_sherpa.app.contracts.demo_policy import DemoPolicy, set_demo_policy_provider
from spectra_sherpa.app.core.config import app_config
from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
from spectra_sherpa.app.services.template_availability import (
    template_example_unavailable_reason,
    template_examples_are_server_local,
)


def _starter(source: str, name: str) -> WorkflowTemplate:
    return WorkflowTemplate(
        slug=f"starter-{source}",
        name="Starter",
        category="calibration",
        template_data={
            "status": "ready",
            "nodes": [
                {
                    "node_id": "data_1",
                    "node_type": "data.file_load",
                    "parameters": {},
                    "example_binding": {"source": source, "dataset_name": name},
                }
            ],
            "edges": [],
        },
    )


PUBLICATION = _starter("builtin", "prepared-yeast-bioreactor-fermentation")
SYNTHETIC = _starter("synthetic", "nonexistent")
PROVIDER = _starter("eigenvector", "corn_m5")


@pytest.fixture
def bundled_yeast_issuer(monkeypatch):
    async def issue(**request):
        assert request["reference_source"] == "builtin"
        assert request["reference_name"] == "prepared-yeast-bioreactor-fermentation.1"
        assert all(request[key] for key in ("user_id", "project_id", "experiment_id", "file_id"))
        return SimpleNamespace(experiment_id=request["experiment_id"], file_id=request["file_id"])

    monkeypatch.setattr("spectra_sherpa.app.contracts.demo_policy.issue_trial_reference_grant", issue)


@pytest.fixture(autouse=True)
def _reset_demo_policy():
    yield
    set_demo_policy_provider(lambda: DemoPolicy())


def test_server_local_rule_matches_the_data_page():
    assert template_examples_are_server_local(PUBLICATION)
    assert not template_examples_are_server_local(PROVIDER)
    assert not template_examples_are_server_local(SYNTHETIC)


def test_demo_without_reference_import_still_offers_server_local_examples(monkeypatch):
    monkeypatch.setattr(app_config, "site_profile", "demo")
    set_demo_policy_provider(lambda: DemoPolicy(disabled_capabilities=frozenset({"reference_data_import"})))
    assert template_example_unavailable_reason(PUBLICATION) is None
    assert "demo" in template_example_unavailable_reason(PROVIDER)


def test_managed_access_offers_server_local_examples_and_refuses_providers(monkeypatch):
    monkeypatch.setattr("spectra_sherpa.app.contracts.project_access.uses_managed_project_access", lambda: True)
    assert template_example_unavailable_reason(PUBLICATION) is None
    assert "My Dataset" in template_example_unavailable_reason(PROVIDER)


@pytest.mark.asyncio
async def test_demo_runs_a_publication_starter_on_its_bundled_example(
    auth_client, test_session, monkeypatch, bundled_yeast_issuer
):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from spectra_sherpa.app.core.template_loader import TemplateLoader
    from spectra_sherpa.app.db import session as db_session
    from spectra_sherpa.app.types import ensure_type_registry_loaded

    ensure_type_registry_loaded()
    monkeypatch.delenv("SPECTRA_LOCAL_EXAMPLE_PACK", raising=False)
    monkeypatch.setattr(db_session, "async_session", async_sessionmaker(test_session.bind, expire_on_commit=False))
    slug = "pub-klaverdijk-2025-yeast-ethanol"
    test_session.add(WorkflowTemplate(**next(row for row in TemplateLoader().load_all() if row["slug"] == slug)))
    await test_session.commit()
    monkeypatch.setattr(app_config, "site_profile", "demo")
    set_demo_policy_provider(lambda: DemoPolicy(disabled_capabilities=frozenset({"reference_data_import"})))

    async def request(method, path, **kwargs):
        response = await auth_client.request(method, f"/api/v1/{path}", **kwargs)
        assert response.is_success, response.text
        return response.json()

    templates = (await request("GET", "workflow-templates", params={"limit": 200}))["templates"]
    (template,) = [item for item in templates if item["slug"] == slug]
    assert template["example_unavailable_reason"] is None
    project = await request("POST", "projects", json={"name": "Demo publication starter"})
    workflow = await request(
        "POST",
        f"workflow-templates/{template['id']}/instantiate",
        json={"workflow_name": "Yeast", "project_id": project["id"], "launch_mode": "example"},
    )
    run = await request("POST", f"workflows/{workflow['id']}/execute", json={})
    assert run["status"] == "completed", run.get("error")


@pytest.mark.asyncio
async def test_demo_refuses_a_provider_override_of_a_server_local_default_before_any_import(
    auth_client, test_session, monkeypatch
):
    import copy

    from sqlalchemy import func, select
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from spectra_sherpa.app.core.template_loader import TemplateLoader
    from spectra_sherpa.app.db import session as db_session
    from spectra_sherpa.app.models.experiment import Experiment

    monkeypatch.setattr(db_session, "async_session", async_sessionmaker(test_session.bind, expire_on_commit=False))
    row = copy.deepcopy(
        next(item for item in TemplateLoader().load_all() if item["slug"] == "pub-klaverdijk-2025-yeast-ethanol")
    )
    # Certify a provider dataset too, so only the hosted import policy can refuse it.
    row["slug"] = "mixed-source-starter"
    row["template_data"].pop("publication")
    row["template_data"]["certified_datasets"].append({"source": "eigenvector", "name": "corn_m5"})
    test_session.add(WorkflowTemplate(**row))
    await test_session.commit()
    monkeypatch.setattr(app_config, "site_profile", "demo")
    set_demo_policy_provider(lambda: DemoPolicy(disabled_capabilities=frozenset({"reference_data_import"})))

    templates = (await auth_client.get("/api/v1/workflow-templates", params={"limit": 200})).json()["templates"]
    (template,) = [item for item in templates if item["slug"] == "mixed-source-starter"]
    assert template["example_unavailable_reason"] is None  # the default example is server-local
    project = (await auth_client.post("/api/v1/projects", json={"name": "Mixed source"})).json()
    before = await test_session.scalar(select(func.count()).select_from(Experiment))
    refused = await auth_client.post(
        f"/api/v1/workflow-templates/{template['id']}/instantiate",
        json={
            "workflow_name": "Mixed",
            "project_id": project["id"],
            "launch_mode": "example",
            "example_bindings": {"data_1": {"source": "eigenvector", "dataset_name": "corn_m5"}},
        },
    )
    assert refused.status_code == 403, refused.text
    assert await test_session.scalar(select(func.count()).select_from(Experiment)) == before


def test_managed_access_refuses_any_effective_provider_reference(monkeypatch):
    from fastapi import HTTPException

    from spectra_sherpa.app.services.template_availability import admit_effective_example_references

    monkeypatch.setattr("spectra_sherpa.app.contracts.project_access.uses_managed_project_access", lambda: True)
    admit_effective_example_references([("builtin", "prepared-yeast-bioreactor-fermentation")])
    with pytest.raises(HTTPException) as refused:
        admit_effective_example_references(
            [("builtin", "prepared-yeast-bioreactor-fermentation"), ("eigenvector", "corn_m5")]
        )
    assert refused.value.status_code == 422


@pytest.mark.asyncio
async def test_demo_admits_a_server_local_override_of_a_provider_default(
    auth_client, test_session, monkeypatch, bundled_yeast_issuer
):
    import copy

    from sqlalchemy.ext.asyncio import async_sessionmaker

    from spectra_sherpa.app.core.template_loader import TemplateLoader
    from spectra_sherpa.app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session", async_sessionmaker(test_session.bind, expire_on_commit=False))
    row = copy.deepcopy(
        next(item for item in TemplateLoader().load_all() if item["slug"] == "pub-klaverdijk-2025-yeast-ethanol")
    )
    # Provider default, with the bundled study dataset certified as an alternative.
    row["slug"] = "provider-default-starter"
    row["template_data"].pop("publication")
    loader = next(node for node in row["template_data"]["nodes"] if node["node_type"] == "data.file_load")
    loader["example_binding"] = {"source": "eigenvector", "dataset_name": "corn_m5"}
    row["template_data"]["certified_datasets"].append({"source": "eigenvector", "name": "corn_m5"})
    test_session.add(WorkflowTemplate(**row))
    await test_session.commit()
    monkeypatch.setattr(app_config, "site_profile", "demo")
    set_demo_policy_provider(lambda: DemoPolicy(disabled_capabilities=frozenset({"reference_data_import"})))

    templates = (await auth_client.get("/api/v1/workflow-templates", params={"limit": 200})).json()["templates"]
    (template,) = [item for item in templates if item["slug"] == "provider-default-starter"]
    project = (await auth_client.post("/api/v1/projects", json={"name": "Override"})).json()
    created = await auth_client.post(
        f"/api/v1/workflow-templates/{template['id']}/instantiate",
        json={
            "workflow_name": "Override",
            "project_id": project["id"],
            "launch_mode": "example",
            "example_bindings": {
                loader["node_id"]: {"source": "builtin", "dataset_name": "prepared-yeast-bioreactor-fermentation"}
            },
        },
    )
    assert created.status_code == 201, created.text


def test_ready_publication_starters_pass_managed_admission_without_opening_exports(monkeypatch):
    from spectra_sherpa.app.contracts import project_access
    from spectra_sherpa.app.core.template_loader import TemplateLoader
    from spectra_sherpa.app.services import template_availability

    monkeypatch.setattr(project_access, "uses_managed_project_access", lambda: True)
    studies = [
        WorkflowTemplate(**row)
        for row in TemplateLoader().load_all()
        if row["template_data"].get("publication") and row["template_data"].get("status") == "ready"
    ]
    assert studies
    assert [t.slug for t in studies if not template_availability.template_admitted_in_profile(t)] == []
    example = studies[0]
    assert not template_availability.template_admitted_in_profile(
        SimpleNamespace(slug="unknown-study", template_data=example.template_data)
    )
    assert not template_availability.template_admitted_in_profile(
        SimpleNamespace(slug=example.slug, template_data={"nodes": [{"node_type": "output.export"}]})
    )
