"""Every publication template, reproduced or not, runs end to end on its matched bundled dataset."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from spectra_sherpa.app.core.template_loader import TemplateLoader

PUBLICATION_TEMPLATES = sorted(
    (item for item in TemplateLoader().load_all() if item["template_data"].get("publication")),
    key=lambda item: item["slug"],
)


# The number each reproduced template must keep producing on its bundled dataset (card value).
EXPECTED_HEADLINES = {
    "pub-tapp-2003-olive-oil": ("eval_1", "accuracy", 113 / 120, 1e-12),
    "pub-klaverdijk-2025-yeast-ethanol": ("cv_1", "rmsecv", 4.150, 0.01),
    "pub-kusumiyati-2021-cucurbitaceae-water": ("eval_1", "rmse", 0.894, 0.002),
    "pub-erasmus-2021-turmeric-lead-chromate": ("cv_1", "rmsecv", 1.008, 0.002),
    "pub-chen-2025-tobacco-ph": ("eval_1", "rmse", 0.0442, 0.0002),
    "pub-peng-2021-walnut-moisture": ("eval_1", "rmse", 0.1666, 0.0005),
    "pub-lange-2025-glucose-kaiser": ("cv_1", "q2", 0.908, 0.002),
    "pub-lange-2025-glucose-tec5": ("cv_1", "q2", 0.826, 0.002),
    "pub-lange-2025-glucose-timegate": ("cv_1", "q2", 0.860, 0.002),
    "pub-munawar-2020-soil-nitrogen": ("cv_1", "q2", -0.278, 0.002),
    "anton-532-publisher-fold-pls": ("evaluation", "glucose_oof_r2", 0.86786, 0.00001),
}


# R² and Q² values that the cards print beside the headline error.
CARD_R2 = {
    "pub-erasmus-2021-turmeric-lead-chromate": ("q2", 0.911468),
    "pub-peng-2021-walnut-moisture": ("r2", 0.9900),
}


# Fornasaro et al. (2020) report RMSEP averaged per laboratory and concentration
# level and normalized to that laboratory's calibration range (card value, %).
EXPECTED_NORMALIZED_RMSEP = {
    "pub-fornasaro-2020-adenine-cau": ("prepared-adenine-colloidal-gold", 13.3, 25),
    "pub-fornasaro-2020-adenine-sau": ("prepared-adenine-solid-gold", 27.7, 25),
}


def _normalized_rmsep(dataset_id, predictions, group_models):
    """Independent calculation from the pinned CSV and saved per-sample predictions."""
    import csv
    import hashlib
    from collections import Counter, defaultdict
    from decimal import Decimal

    bundle = Path(__file__).resolve().parents[1] / "src" / "spectra_sherpa" / "data" / "release_reference_datasets"
    examples = json.loads((bundle / "examples.json").read_text(encoding="utf-8"))["examples"]
    member = next(item for item in examples if item["id"] == dataset_id)["files"][0]
    raw = (bundle / member["name"]).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == member["sha256"]
    calibration = defaultdict(list)
    colloidal = dataset_id == "prepared-adenine-colloidal-gold"
    excluded = Counter()
    test = {}
    for row in csv.DictReader(raw.decode().splitlines()[1:]):
        role = row["sample_meta.source_partition"]
        lab = row["sample_meta.laboratory"]
        target = Decimal(row["Adenine"])
        if role == "train":
            calibration[lab].append(target)
        elif role == "test":
            key = row["sample_meta.sample_id"]
            assert key not in test
            test[key] = (lab, row["sample_meta.source_sample"], target)
        elif role == "paper_excluded":
            assert not colloidal and lab == "P06"
            excluded[row["sample_meta.original_phase"]] += 1
        else:
            assert role == "blank"
            excluded["blank_rows"] += 1
    assert excluded == ({"blank_rows": 15} if colloidal else {"blank_rows": 45, "train": 81, "test": 45, "blank": 9})
    assert sum(map(len, calibration.values())) == (135 if colloidal else 405)
    ids = group_models["application_sample_ids"]
    assert ids == list(test)
    cells = defaultdict(list)
    for key, prediction in zip(ids, predictions, strict=True):
        lab, level, target = test[key]
        cells[lab, level].append(Decimal(str(prediction[0])) - target)
    assert len(calibration) == 5
    assert set(cells) == {(lab, f"X{i}") for lab in calibration for i in range(1, 6)}
    errors = []
    for (lab, _), residuals in cells.items():
        assert len(residuals) == (3 if colloidal else 9)
        low, high = min(calibration[lab]), max(calibration[lab])
        assert [float(low), float(high)] == group_models["groups"][lab]["calibration_range"]
        errors.append((sum(residuals) / len(residuals) / (high - low)) ** 2)
    return float(100 * (sum(errors) / len(errors)).sqrt()), len(errors)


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
@pytest.mark.parametrize("template_data", PUBLICATION_TEMPLATES, ids=[item["slug"] for item in PUBLICATION_TEMPLATES])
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
        card_r2 = CARD_R2.get(template_data["slug"])
        if card_r2 is not None:
            field, target = card_r2
            assert _headline(response.json()["value"], field) == pytest.approx(target, abs=0.0001)
    if template_data["slug"] == "pub-tapp-2003-olive-oil":
        assert template["template_data"]["publication"]["status"] == "partly_reproduced"
        evidence = await request(
            "GET", f"runs/{run['run_id']}/outputs/replay/evidence", params={"project_id": project["id"]}
        )
        receipt = evidence["value"]
        assert receipt["folds"] == 60 and receipt["training_spectra_per_fold"] == 118
        assert receipt["correct"] == 113 and receipt["components"] == 8
        rows = receipt["rows"]
        assert len(rows) == len({r["sample_id"] for r in rows}) == 120
        assert [row["held_out_oil"] for row in rows] == [f"oil-{i:02d}" for i in range(1, 61) for _ in range(2)]
        folds = receipt["fold_membership"]
        assert len(folds) == 60 and receipt["max_oil_overlap"] == 0
        oils = {r["held_out_oil"] for r in rows}
        assert {fold["held_out_oil"] for fold in folds} == oils
        for fold in folds:
            oil = fold["held_out_oil"]
            assert len(fold["training_oils"]) == 59
            assert set(fold["training_oils"]) == oils - {oil}
            assert fold["oil_overlap_count"] == 0
            assert fold["held_out_samples"] == [r["sample_id"] for r in rows if r["held_out_oil"] == oil]
        errors = {r["sample_id"]: r["predicted"] for r in rows if r["predicted"] != r["observed"]}
        assert errors == {
            f"column-{i:03d}": label
            for i, label in [
                (37, "Spain"),
                (72, "Portugal"),
                (73, "Portugal"),
                (118, "Italy"),
                (119, "Italy"),
                (120, "Italy"),
                (121, "Italy"),
            ]
        }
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
        report = await request(
            "GET", f"workflows/{workflow['id']}/export/report-data", params={"run_ids": str(run["run_id"])}
        )
        (shown,) = [
            row["value"]
            for row in report["runs"][0]["validation_summary"]["summary_rows"]
            if row["label"].startswith("Normalized RMSEP (%)")
        ]
        value, population = shown.split(" · ")
        assert float(value) == pytest.approx(percent, abs=1e-9)
        assert population == "25 laboratory-level cells"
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
