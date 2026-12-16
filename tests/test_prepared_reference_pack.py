import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from spectra_sherpa.app.contracts.demo_policy import (
    DemoPolicy,
    set_demo_policy_provider,
    set_trial_reference_grant_provider,
)
from spectra_sherpa.app.core.config import app_config
from spectra_sherpa.app.lib import local_example_pack


@pytest.fixture
def staged_pack(tmp_path, monkeypatch):
    views = {
        "view-1.csv": b"sample,100,200,300\nx,1,2,3\ny,4,5,6\n",
        "view-2.csv": b"sample,101,201,301\nx,6,5,4\ny,3,2,1\n",
    }
    for filename, data in views.items():
        (tmp_path / filename).write_bytes(data)
    entry = {
        "id": "prepared-two-grids",
        "label": "Two separate grids",
        "technique": "Raman",
        "provider": "Publisher",
        "provider_page": "https://example.org/deposit",
        "attribution": "Publisher data",
        "description": "Independent views",
        "files": [{"name": filename, "sha256": hashlib.sha256(data).hexdigest()} for filename, data in views.items()],
    }
    manifest = json.dumps({"schema": "spectrasherpa-local-examples/1", "examples": [entry]}).encode()
    (tmp_path / "examples.json").write_bytes(manifest)
    monkeypatch.setenv("SPECTRA_STAGING_REFERENCE_PACK", str(tmp_path))
    monkeypatch.setenv("SPECTRA_STAGING_REFERENCE_MANIFEST_SHA256", hashlib.sha256(manifest).hexdigest())
    monkeypatch.setattr(app_config, "site_profile", "demo")
    return tmp_path


def test_pack_requires_its_registered_manifest_and_does_not_appear_in_pro(staged_pack, monkeypatch):
    assert local_example_pack.is_prepared_example("prepared-two-grids")
    monkeypatch.setattr(app_config, "site_profile", "pro")
    assert not local_example_pack.is_prepared_example("prepared-two-grids")
    monkeypatch.setattr(app_config, "site_profile", "demo")
    manifest = Path(staged_pack) / "examples.json"
    manifest.write_bytes(manifest.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="manifest differs"):
        local_example_pack.prepared_examples()


@pytest.mark.anyio
async def test_staging_import_requests_one_exact_grant_per_view(auth_client, staged_pack, monkeypatch):
    from spectra_sherpa.app.api.v1.routes import experiments

    grants = []
    original_experiment = None
    original_ids = {}

    def refuse_summary(*_args):
        pytest.fail("Prepared Demo import must not parse files to build its response")

    monkeypatch.setattr(experiments, "_experiment_file_summary", refuse_summary)

    async def grant_provider(**kwargs):
        grants.append(kwargs)
        reference = kwargs["reference_name"]
        if original_experiment is None:
            original_ids[reference] = kwargs["file_id"]
            return SimpleNamespace(experiment_id=kwargs["experiment_id"], file_id=kwargs["file_id"])
        return SimpleNamespace(experiment_id=original_experiment, file_id=original_ids[reference])

    set_demo_policy_provider(lambda: DemoPolicy(disabled_capabilities=frozenset({"reference_data_import"})))
    set_trial_reference_grant_provider(grant_provider)
    try:
        project = (await auth_client.post("/api/v1/projects", json={"name": "Curated references"})).json()
        experiment = (
            await auth_client.post("/api/v1/experiments", json={"name": "Two grids", "project_id": project["id"]})
        ).json()
        url = f"/api/v1/experiments/{experiment['id']}/import-reference"
        reference = {"source": "builtin", "name": "prepared-two-grids"}
        catalog = (await auth_client.get("/api/v1/builder/reference-datasets")).json()
        assert "prepared-two-grids" in {card["name"] for card in catalog["builtin"]}
        response = await auth_client.post(url, json={"datasets": [reference]})
        assert response.status_code == 201, response.text
        payload = response.json()
        assert payload["imported"] == 2
        assert payload["initial_file_ids"] == [payload["files"][0]["id"]]
        assert [grant["reference_name"] for grant in grants] == ["prepared-two-grids.1", "prepared-two-grids.2"]
        assert [grant["file_id"] for grant in grants] == [record["id"] for record in payload["files"]]
        refused = await auth_client.post(
            url, json={"datasets": [{**reference, "overrides": {"x_title": "Rewritten axis"}}]}
        )
        assert refused.status_code == 400, refused.text

        original_experiment = experiment["id"]
        duplicate = await auth_client.post(
            "/api/v1/experiments", json={"name": "Repeat import", "project_id": project["id"]}
        )
        repeated = await auth_client.post(
            f"/api/v1/experiments/{duplicate.json()['id']}/import-reference",
            json={"datasets": [reference]},
        )
        assert repeated.status_code == 201, repeated.text
        assert repeated.json() == {
            **payload,
            "imported": 0,
            "reused_existing": True,
        }
    finally:
        set_trial_reference_grant_provider(None)
        set_demo_policy_provider(lambda: DemoPolicy())


@pytest.mark.anyio
async def test_reference_target_is_retained_with_its_own_experiment(auth_client):
    project = (await auth_client.post("/api/v1/projects", json={"name": "Target persistence"})).json()
    saved = []
    for name, target in [
        ("prepared-sugar-mixtures-low-snr", "Nominal glucose"),
        ("prepared-dryad-walnut-moisture-nir-manual", "Moisture"),
    ]:
        created = await auth_client.post("/api/v1/experiments", json={"name": name, "project_id": project["id"]})
        url = f"/api/v1/experiments/{created.json()['id']}"
        imported = await auth_client.post(
            url + "/import-reference", json={"datasets": [{"source": "builtin", "name": name}]}
        )
        assert imported.status_code == 201, imported.text
        saved.append((url, target))
    for url, target in saved:
        response = await auth_client.get(url)
        selection = response.json()["metadata"]["analysis_selection"]
        assert (selection["selected_target"], selection["target_type"]) == (target, "continuous")
