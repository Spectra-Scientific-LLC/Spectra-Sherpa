"""Every publication template, reproduced or not, runs end to end on its matched bundled dataset."""

from __future__ import annotations

import json
import os
from copy import deepcopy
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from spectra_sherpa.app.core.template_loader import TemplateLoader

PUBLICATION_TEMPLATES = sorted(
    (item for item in TemplateLoader().load_all() if item["template_data"].get("publication")),
    key=lambda item: item["slug"],
)


# Keep the earlier lower-hull reconstruction executable as a control, outside the catalog.
ERASMUS = "pub-erasmus-2021-turmeric-lead-chromate"
RUBBERBAND = ERASMUS + "-rubberband-control"


def _rubberband_control():
    control = deepcopy(next(t for t in PUBLICATION_TEMPLATES if t["slug"] == ERASMUS))
    control["slug"] = RUBBERBAND
    control["name"] = "Erasmus rubberband control"
    baseline = next(n for n in control["template_data"]["nodes"] if n["node_id"] == "baseline_1")
    baseline.update(node_type="baseline.rubberband", label="Lower convex hull")
    return control


# The number each reproduced template must keep producing on its bundled dataset (card value).
EXPECTED_HEADLINES = {
    RUBBERBAND: ("cv_1", "rmsecv", 1.00836, 0.0001),
    ERASMUS: ("cv_1", "rmsecv", 1.02228, 0.0001),
    "pub-klaverdijk-2025-yeast-ethanol": ("cv_1", "rmsecv", 4.150, 0.01),
    "pub-kusumiyati-2021-cucurbitaceae-water": ("eval_1", "rmse", 0.894, 0.002),
    "pub-chen-2025-tobacco-ph": ("eval_1", "rmse", 0.0442, 0.0002),
    "pub-peng-2021-walnut-moisture": ("eval_1", "rmse", 0.1666, 0.0005),
    "pub-lange-2025-glucose-kaiser": ("cv_1", "q2", 0.908, 0.002),
    "pub-lange-2025-glucose-tec5": ("cv_1", "q2", 0.826, 0.002),
    "pub-lange-2025-glucose-timegate": ("cv_1", "q2", 0.860, 0.002),
    "pub-munawar-2020-soil-nitrogen": ("cv_1", "q2", -0.278, 0.002),
    "anton-532-publisher-fold-pls": ("evaluation", "glucose_oof_r2", 0.86786, 0.00001),
}


# Fornasaro et al. (2020) report RMSEP averaged per laboratory and concentration
# level and normalized to that laboratory's calibration range (card value, %).
EXPECTED_NORMALIZED_RMSEP = {
    "pub-fornasaro-2020-adenine-cau": ("prepared-adenine-colloidal-gold", 13.3, 25),
    "pub-fornasaro-2020-adenine-sau": ("prepared-adenine-solid-gold", 27.7, 25),
}


def _normalized_rmsep(dataset_id, predictions, group_models):
    """Average the starter's test predictions per laboratory and level, then normalize."""
    import numpy as np

    import spectra_sherpa.sdk.data as sd

    bundle = Path(__file__).resolve().parents[1] / "src" / "spectra_sherpa" / "data" / "release_reference_datasets"
    examples = {
        item["id"]: item for item in json.loads((bundle / "examples.json").read_text(encoding="utf-8"))["examples"]
    }
    example = examples[dataset_id]
    dataset = sd.read(bundle / example["files"][0]["name"], y=example["target_fields"][0])
    table = dataset.sample_axis.sample_table
    row_of = {str(sample): row for row, sample in enumerate(table["sample_id"])}
    y = np.asarray(dataset.target, dtype=float).ravel()
    cells: dict[tuple[str, str], list[tuple[float, float]]] = {}
    for sample_id, prediction in zip(group_models["application_sample_ids"], predictions):
        row = row_of[str(sample_id)]
        key = (str(table["laboratory"][row]), str(table["source_sample"][row]))
        cells.setdefault(key, []).append((float(np.ravel(prediction)[0]), y[row]))
    errors = []
    for (laboratory, _level), pairs in cells.items():
        low, high = group_models["groups"][laboratory]["calibration_range"]
        predicted, observed = np.mean(pairs, axis=0)
        errors.append((predicted - observed) / (high - low))
    return 100.0 * float(np.sqrt(np.mean(np.square(errors)))), len(errors)


def _headline(value, field):
    if isinstance(value, dict) and "selected" in value:
        return value["selected"][field]
    return value[field]


def test_publication_templates_cover_both_outcomes():
    statuses = {item["template_data"]["publication"]["status"] for item in PUBLICATION_TEMPLATES}
    assert statuses == {"reproduced", "partly_reproduced", "not_reproduced"}
    for item in PUBLICATION_TEMPLATES:
        assert item["template_data"]["status"] == "ready", item["slug"]


@pytest.mark.asyncio
@pytest.mark.parametrize("template_data", PUBLICATION_TEMPLATES + [_rubberband_control()], ids=lambda t: t["slug"])
async def test_publication_template_runs_on_its_bundled_dataset(template_data, auth_client, test_session, monkeypatch):
    from spectra_sherpa.app.db import session as db_session
    from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
    from spectra_sherpa.app.types import ensure_type_registry_loaded

    ensure_type_registry_loaded()
    monkeypatch.delenv("SPECTRA_LOCAL_EXAMPLE_PACK", raising=False)
    monkeypatch.setattr(db_session, "async_session", async_sessionmaker(test_session.bind, expire_on_commit=False))
    test_session.add(WorkflowTemplate(**template_data))
    await test_session.commit()

    async def request(method, path, **kwargs):
        response = await auth_client.request(method, f"/api/v1/{path}", **kwargs)
        assert response.is_success, response.text
        return response.json()

    templates = (await request("GET", "workflow-templates", params={"limit": 200}))["templates"]
    (template,) = [item for item in templates if item["slug"] == template_data["slug"]]
    assert template["template_data"]["publication"]["status"] in {"reproduced", "partly_reproduced", "not_reproduced"}
    project = await request("POST", "projects", json={"name": template_data["name"]})
    workflow = await request(
        "POST",
        f"workflow-templates/{template['id']}/instantiate",
        json={"workflow_name": template_data["name"], "project_id": project["id"], "launch_mode": "example"},
    )
    run = await request("POST", f"workflows/{workflow['id']}/execute", json={})
    assert run["status"] == "completed", run.get("error")
    expected = EXPECTED_HEADLINES.get(template_data["slug"])
    if expected is not None:
        node_id, field, target, tolerance = expected
        response = await auth_client.get(
            f"/api/v1/runs/{run['run_id']}/outputs/{node_id}/default", params={"project_id": project["id"]}
        )
        assert response.is_success, response.text
        assert abs(_headline(response.json()["value"], field) - target) <= tolerance
        if template_data["slug"] == "pub-peng-2021-walnut-moisture":
            publication = template["template_data"]["publication"]
            assert publication["status"] == "partly_reproduced"
            assert "membership is unknown" in publication["reason"]
            assert response.json()["value"]["r2"] == pytest.approx(0.9900, abs=0.00005)
        if template_data["slug"] in {ERASMUS, RUBBERBAND}:
            cv = response.json()["value"]
            assert (cv["n_samples"], cv["folds"], cv["selected_components"]) == (70, 70, 2)
            expected_q2 = 0.909005 if template_data["slug"] == ERASMUS else 0.911468
            assert cv["selected"]["q2"] == pytest.approx(expected_q2, abs=0.0001)
            assert template["template_data"]["publication"]["status"] == "partly_reproduced"
    if template_data["slug"] == "pub-munawar-2020-soil-nitrogen":
        import numpy as np

        assert template["template_data"]["publication"]["status"] == "partly_reproduced"
        output_path = f"runs/{run['run_id']}/outputs"
        params = {"project_id": project["id"]}
        predicted = await request("GET", f"{output_path}/calibration_fit/default", params=params)
        target = await request("GET", f"{output_path}/data_1/target", params=params)
        y = np.asarray(target["value"]).ravel()
        fitted = np.asarray(predicted["value"]).ravel()
        assert y.shape == fitted.shape == (40,)
        errors = y - fitted
        assert np.sqrt(np.mean(errors**2)) == pytest.approx(0.04274, abs=0.0001)
        assert 1 - np.sum(errors**2) / np.sum((y - y.mean()) ** 2) == pytest.approx(0.9092, abs=0.0001)
    normalized = EXPECTED_NORMALIZED_RMSEP.get(template_data["slug"])
    if normalized is not None:
        dataset_id, target_percent, points = normalized
        values = {}
        for port in ("default", "group_models"):
            response = await auth_client.get(
                f"/api/v1/runs/{run['run_id']}/outputs/model_1/{port}", params={"project_id": project["id"]}
            )
            assert response.is_success, response.text
            values[port] = response.json()["value"]
        percent, count = _normalized_rmsep(dataset_id, values["default"], values["group_models"])
        scored = await request(
            "GET", f"runs/{run['run_id']}/outputs/eval_1/default", params={"project_id": project["id"]}
        )
        assert scored["value"]["normalized_rmsep_percent"] == pytest.approx(percent, abs=1e-9)
        assert len(scored["value"]["cells"]) == count == points
        assert abs(percent - target_percent) <= 0.1
    dump = os.environ.get("PUBLICATION_TEMPLATE_DUMP")
    if dump:
        outputs = {}
        for node_id, port in (
            ("eval_1", "default"),
            ("cv_1", "default"),
            ("model_1", "default"),
            ("model_1", "group_models"),
            ("model_1", "explained_variance"),
        ):
            response = await auth_client.get(
                f"/api/v1/runs/{run['run_id']}/outputs/{node_id}/{port}", params={"project_id": project["id"]}
            )
            if response.is_success:
                outputs[f"{node_id}.{port}"] = response.json().get("value")
        with open(dump, "a", encoding="utf-8") as stream:
            stream.write(json.dumps({"slug": template_data["slug"], "outputs": outputs}, default=str) + "\n")
