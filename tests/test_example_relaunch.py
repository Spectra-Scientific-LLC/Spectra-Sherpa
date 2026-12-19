"""A project copy must still represent the selected prepared example on relaunch."""

import pytest
from sqlalchemy import select

from spectra_sherpa.app.core.template_loader import TemplateLoader
from spectra_sherpa.app.lib import local_example_pack
from spectra_sherpa.app.models.experiment_file import ExperimentFile
from spectra_sherpa.app.models.workflow import Workflow
from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
from spectra_sherpa.app.services.experiments import experiment_dir
from spectra_sherpa.app.services.prepared_data import load_prepared_data_overrides_strict, save_prepared_data_overrides
from spectra_sherpa.app.types import ensure_type_registry_loaded


@pytest.mark.asyncio
@pytest.mark.parametrize("damage", ["edited", "missing", "override", "pack_unavailable"])
async def test_prepared_example_relaunch(auth_client, test_session, test_user, monkeypatch, tmp_path, damage):
    from spectra_sherpa.app.services import prepared_data

    monkeypatch.setattr(prepared_data, "_OVERRIDES_DIR", tmp_path / "overrides")
    ensure_type_registry_loaded()
    monkeypatch.delenv("SPECTRA_LOCAL_EXAMPLE_PACK", raising=False)
    slug = "pub-kusumiyati-2021-cucurbitaceae-water"
    template = WorkflowTemplate(**next(t for t in TemplateLoader().load_all() if t["slug"] == slug))
    test_session.add(template)
    await test_session.commit()
    project = (await auth_client.post("/api/v1/projects", json={"name": "Fruit"})).json()["id"]
    url = f"/api/v1/workflow-templates/{template.id}/instantiate"

    async def launch():
        return await auth_client.post(
            url, json={"project_id": project, "workflow_name": "Fruit", "launch_mode": "example"}
        )

    async def paths():
        files = await test_session.scalars(select(ExperimentFile).order_by(ExperimentFile.id))
        return [experiment_dir(f.experiment_id) / f.file_path for f in files]

    if damage == "pack_unavailable":

        def corrupt(*args, **kwargs):
            raise ValueError("Example differs from its recorded SHA-256")

        with monkeypatch.context() as patch:
            patch.setattr(local_example_pack, "materialized_example_files", corrupt)
            assert (await launch()).status_code == 400
        assert not await paths()
        assert not list(await test_session.scalars(select(Workflow.id)))
        assert not list(experiment_dir(1).parent.glob("exp_*"))
        await test_session.refresh(test_user)
    first = await launch()
    assert first.status_code == 201, first.text
    (original,) = await paths()
    expected = original.read_bytes()
    if damage == "edited":
        lines = expected.splitlines(keepends=True)
        values = lines[2].split(b",")
        values[1] = values[1].replace(b"1", b"2", 1)
        lines[2] = b",".join(values)
        edited = b"".join(lines)
        assert edited != expected and len(edited) == len(expected)
        original.write_bytes(edited)
    elif damage == "missing":
        original.unlink()
    elif damage == "override":
        save_prepared_data_overrides({"y_units": "changed"}, file_path=str(original))
    else:

        def unavailable(*args, **kwargs):
            raise FileNotFoundError("/private/missing.csv")

        with monkeypatch.context() as patch:
            patch.setattr(local_example_pack, "materialized_example_files", unavailable)
            failure = await launch()
            assert failure.status_code == 404 and "/private/" not in failure.text
        assert list(await test_session.scalars(select(Workflow.id))) == [first.json()["id"]]
        assert await paths() == [original]
        # The test dependency reuses the same user across requests after rollback.
        await test_session.refresh(test_user)

    retry = await launch()
    assert retry.status_code == 201, retry.text
    files = await paths()
    assert files[-1].read_bytes() == expected
    assert len(files) == (1 if damage == "pack_unavailable" else 2)
    assert len(list(await test_session.scalars(select(Workflow.id)))) == 2
    if damage == "edited":
        assert original.read_bytes() == edited
    if damage == "missing":
        assert not original.exists()

    if damage == "override":
        assert load_prepared_data_overrides_strict(file_path=str(original)).y_units == "changed"
        assert load_prepared_data_overrides_strict(file_path=str(files[-1])).is_empty()
    source = next(n for n in retry.json()["nodes"] if n["node_id"] == "data_1")
    assert experiment_dir(source["parameters"]["experiment_id"]) in files[-1].parents
