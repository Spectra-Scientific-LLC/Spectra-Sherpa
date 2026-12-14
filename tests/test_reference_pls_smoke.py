"""Opt-in development checks. Never distribute provider archives or score publisher test rows."""

import hashlib
import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

from spectra_sherpa.app.core.template_loader import TemplateLoader
from spectra_sherpa.app.lib.reference_materialization import materialize_reference_member
from tests.test_accessible_template_execution_matrix import _executor

ARCHIVES = os.environ.get("SHERPA_BENCHMARK_ARCHIVES")


@pytest.mark.skipif(not ARCHIVES, reason="Requires locally acquired Eigenvector archives")
@pytest.mark.parametrize(
    "archive_id,filename,projection,target,shape,count",
    [
        ("corn", "corn.mat_.zip", "public-corn-m5-moisture-v1", "Moisture", (80, 700), 20),
        ("diesel-d4052", "d4052gatest.zip", "public-diesel-d4052-v1", "D4052 density", (122, 401), 30),
        ("nir-shootout", "nir_shootout_2002.mat_.zip", "public-nir-shootout-cal1-assay-v1", "Assay", (155, 650), 38),
    ],
)
@pytest.mark.asyncio
async def test_reference_pls_development(tmp_path, archive_id, filename, projection, target, shape, count):
    registry = Path(__file__).resolve().parents[1] / "src/spectra_sherpa/data/reference_artifacts_v2.json"
    entries = json.loads(registry.read_text(encoding="utf-8"))["artifacts"]
    entry = next(row for row in entries if row["artifact_id"] == f"eigenvector-{archive_id}-archive-v1")
    archive = Path(ARCHIVES) / filename
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == entry["sha256"]
    (member,) = entry["members"]
    with ZipFile(archive) as source:
        raw = source.read(member["path"])
    assert hashlib.sha256(raw).hexdigest() == member["sha256"]
    path = tmp_path / Path(member["path"]).name
    path.write_bytes(raw)
    data = materialize_reference_member(path, projection).dataset
    assert data.shape == shape
    assert target in data.target_context.target_names
    data.target_context = data.target_context.model_copy(update={"selected_target": target})
    template = next(t for t in TemplateLoader().load_all() if t["slug"] == "pls_calibration")
    graph = _executor(template, tmp_path)
    graph.inject_result("data_1", {"default": data, "target": data.target})
    outputs = await graph.execute()
    metrics = outputs["eval_1"]["default"]
    assert metrics["n_samples"] == count
    print(archive_id, json.dumps({k: metrics[k] for k in ("rmse", "r2", "bias")}, allow_nan=False))
