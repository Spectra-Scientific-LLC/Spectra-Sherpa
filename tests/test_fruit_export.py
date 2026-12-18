"""Replay the downloaded Fruit workflows against their saved Workbench holdouts."""

import io
import json
import zipfile

import numpy as np
import pytest

from spectra_sherpa.app.services.dag.nodes.output.plot_node import build_plot_result
from spectra_sherpa.app.services.fruit_evidence import _matches_split, fruit_claim
from tests.test_pls_variant import saved_water_pcr  # noqa: F401


def replay(script, mode):
    scope = {"__name__": "__main__"}
    if mode == "python":
        scope["__file__"] = str(script)
        exec(compile(script.read_text(encoding="utf-8"), str(script), "exec"), scope)
    else:
        notebook = json.loads(script.with_suffix(".ipynb").read_bytes())
        for cell in notebook["cells"]:
            if cell["cell_type"] == "code":
                exec(compile("".join(cell["source"]), cell["id"], "exec"), scope)
    return scope["results"]


def verify_holdout(results, saved, export_dir):
    assert _matches_split(results["partition_1"], fruit_claim()["population"])
    comparison = results["eval_1"]["comparison"]
    assert comparison["metadata"]["sample_ids"] == saved["metadata"]["sample_ids"]
    assert comparison["metadata"]["target_units"] == saved["metadata"]["target_units"] == ["%"]
    assert comparison["metadata"]["role"] == saved["metadata"]["role"] == "held_out_test"
    assert comparison["metadata"]["population_authority"]["qualification"] == "graph_verified"
    assert len(comparison["data"]) == len(saved["data"]) == 100
    for actual, expected in zip(comparison["data"], saved["data"], strict=True):
        assert actual["target"] == expected["target"] == "Water content"
        assert actual["sample"] == expected["sample"]
        assert actual["role"] == expected["role"] == "held_out_test"
        for field in ("reference", "predicted", "residual"):
            assert actual[field] == pytest.approx(expected[field], rel=0, abs=1e-10)
    expected_metrics = saved["statistics"]["targets"][0]["metrics"]
    metrics = comparison["statistics"]["targets"][0]["metrics"]
    for name in ("r2", "rmse", "bias", "mae", "sep"):
        assert metrics[name] == pytest.approx(expected_metrics[name], rel=0, abs=1e-10)

    [archive_path] = export_dir.glob("*.zip")
    with zipfile.ZipFile(archive_path) as archive:
        [summary] = [name for name in archive.namelist() if name.endswith("/eval_1_summary.json")]
        archived = json.loads(archive.read(summary))["comparison"]
    assert archived == comparison
    points, line = build_plot_result(archived)["visualization"]["data"]
    assert points["text"] == [row["sample"] for row in saved["data"]]
    assert points["name"] == "Water content"
    for (residual, role), row in zip(points["customdata"], saved["data"], strict=True):
        assert role == row["role"]
        assert residual == pytest.approx(row["residual"], rel=0, abs=1e-10)
    for coordinate, field in (("x", "reference"), ("y", "predicted")):
        np.testing.assert_allclose(points[coordinate], [row[field] for row in saved["data"]], rtol=0, atol=1e-10)
    assert line["x"] == line["y"]


@pytest.mark.asyncio
async def test_saved_fruit_export(auth_client, saved_water_pcr, tmp_path, monkeypatch):  # noqa: F811
    request, project, _, base, _, _, run, path, original, digest = saved_water_pcr
    monkeypatch.delenv("SHERPA_DATA_DIR", raising=False)
    payload = dict(
        method="manual_pls", project_id=project, run_id=run, model_node_id="model_1", definition_sha256=digest
    )
    child = await request("POST", f"{base}/pls-variant", json=payload)
    variant = f"workflows/{child['id']}"
    other = (await request("POST", f"{variant}/execute", json={}))["run_id"]
    for endpoint, rid in ((base, run), (variant, other)):
        response = await auth_client.get(f"/api/v1/{endpoint}/export/download?format=zip")
        assert response.status_code == 200, response.text
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            archive.extractall(tmp_path)
            [script] = [tmp_path / n for n in archive.namelist() if n.endswith(".py")]
        monkeypatch.chdir(script.parent)
        saved = (await request("GET", f"runs/{rid}/outputs/eval_1/comparison?project_id={project}"))["value"]
        for mode in ("python", "notebook"):
            export_dir = script.parent / mode
            monkeypatch.setenv("SPECTRA_SHERPA_EXPORT_DIR", str(export_dir))
            verify_holdout(replay(script, mode), saved, export_dir)
    assert (await request("GET", path))["evidence"] == original["evidence"]
