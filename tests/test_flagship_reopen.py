"""Opt-in two-process Workbench verification. Use a fresh root, then set SHERPA_REOPEN=1."""

import hashlib
import json
import os
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from tests import conftest
from tests.test_publication_templates import (
    EXPECTED_NORMALIZED_RMSEP,
    PUBLICATION_TEMPLATES,
    _normalized_rmsep,
    _rubberband_control,
)

ROOT = os.environ.get("SHERPA_REPLAY_ROOT")
REOPEN = os.environ.get("SHERPA_REOPEN") == "1"
pytestmark = pytest.mark.skipif(not ROOT, reason="Opt-in disk-backed publication replay")
CASES = [
    "erasmus",
    "rubberband",
    "klaverdijk",
    "kusumiyati",
    "peng",
    "fornasaro-2020-adenine-cau",
    "fornasaro-2020-adenine-sau",
    "anton-532",
    "oland-grassland",
]
SEEDS = tuple(range(30))


@pytest.fixture
async def test_engine(request, monkeypatch):
    from spectra_sherpa.app.core.config import settings

    root = Path(ROOT).resolve() / request.node.callspec.params["case"]
    if not REOPEN:
        root.mkdir(parents=True, exist_ok=False)
    else:
        assert (root / "evidence.json").is_file()
    previous = settings.data_dir
    object.__setattr__(settings, "data_dir", root)
    engine = create_async_engine(f"sqlite+aiosqlite:///{root / 'run.sqlite'}")
    if not REOPEN:
        async with engine.begin() as conn:
            await conn.run_sync(conftest._get_base().metadata.create_all)
    yield engine
    object.__setattr__(settings, "data_dir", previous)
    await engine.dispose()


@pytest.fixture
async def test_user(test_session):
    User = conftest._get_user_model()
    if REOPEN:
        user = await test_session.get(User, 1)
        assert user is not None
        return user
    user = User(username="flagship")
    test_session.add(user)
    await test_session.commit()
    return user


@pytest.mark.asyncio
@pytest.mark.parametrize("case", CASES + [f"walnut-{seed}" for seed in SEEDS])
async def test_reopen(case, test_session, auth_client, monkeypatch):
    from spectra_sherpa.app.db import session
    from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
    from spectra_sherpa.app.types import ensure_type_registry_loaded

    ensure_type_registry_loaded()
    monkeypatch.setattr(session, "async_session", async_sessionmaker(test_session.bind, expire_on_commit=False))
    root = Path(ROOT).resolve() / case

    async def api(method, path, **kw):
        res = await auth_client.request(method, f"/api/v1/{path}", **kw)
        assert res.is_success, res.text[:500]
        return res.json()

    slug = "peng" if case.startswith("walnut-") else case
    if case == "rubberband":
        spec = _rubberband_control()
    else:
        (spec,) = [deepcopy(t) for t in PUBLICATION_TEMPLATES if slug in t["slug"]]
    if case.startswith("walnut-"):
        split = next(n for n in spec["template_data"]["nodes"] if n["node_id"] == "partition_1")
        split["parameters"]["random_seed"] = int(case.split("-")[1])
    record = root / "evidence.json"
    if REOPEN:
        proof = json.loads(record.read_text())
    else:
        t = WorkflowTemplate(**spec)
        test_session.add(t)
        await test_session.commit()
        project = await api("POST", "projects", json={"name": case})
        w = await api(
            "POST",
            f"workflow-templates/{t.id}/instantiate",
            json={"workflow_name": case, "project_id": project["id"], "launch_mode": "example"},
        )
        r = await api("POST", f"workflows/{w['id']}/execute", json={})
        assert r["status"] == "completed", r.get("error")
        proof = {"run": r["run_id"], "project": project["id"], "ports": {}}
    ports = {
        "erasmus": ["calibration_fit.default", "data_1.target", "cv_1.default"],
        "klaverdijk": ["calibration_fit.default", "batches_1.default", "cv_1.default"],
        "peng": ["partition_1.X_train", "partition_1.X_test", "predict_1.default", "eval_1.default"],
        "anton-532": ["evaluation.default"],
        "oland-grassland": ["__workflow__.reproduction"],
    }
    ports["rubberband"] = ports["erasmus"]
    ports["kusumiyati"] = ports["peng"]
    outputs = {}
    for port in ports.get(slug, ["eval_1.default", "model_1.default", "model_1.group_models"]):
        value = (
            await api(
                "GET", f"runs/{proof['run']}/outputs/{port.replace('.', '/')}", params={"project_id": proof["project"]}
            )
        )["value"]
        digest = hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()
        if REOPEN:
            assert proof["ports"][port] == digest
        else:
            proof["ports"][port] = digest
        outputs[port] = value
    verify(case, spec["slug"], outputs)
    if not REOPEN:
        record.write_text(json.dumps(proof))
    else:
        (root / "reopened.json").write_text(json.dumps(outputs))


def errors(y, pred):
    y, pred = np.ravel(y), np.ravel(pred)
    assert y.shape == pred.shape
    mse = np.mean((y - pred) ** 2)
    return np.sqrt(mse), 1 - mse / np.var(y)


def verify(case, slug, outputs):
    if case == "oland-grassland":
        claim = outputs["__workflow__.reproduction"]
        assert len(claim["components"]) == 10 and all(r["within_tolerance"] for r in claim["components"])
    elif case == "anton-532":
        report = outputs["evaluation.default"]
        members = {r["sample_id"]: r["source_fold"] for r in report["membership"]}
        assert len(members) == 270
        assert report["fold_sizes"] == [50, 55, 55, 55, 55]
        for fold in report["fold_evidence"]:
            ids = fold["validation_identity"]["sample_ids"]
            assert set(ids) == {k for k, v in members.items() if v == fold["fold"]}
            assert set(fold["calibration_ids"]) == set(members) - set(ids)
            assert np.shape(fold["validation_predictions"]) == (len(set(ids)), 3)
        assert {r["target"]: float(r["published_r2"]) for r in report["metrics"]} == {
            "glucose": 0.87,
            "Na_acetate": 0.43,
            "Mg_SO4": 0.87,
        }
        for row in report["metrics"]:
            assert abs(row["sherpa_r2"] - float(row["published_r2"])) <= 0.03
    elif case.startswith("fornasaro"):
        name, _, count = EXPECTED_NORMALIZED_RMSEP[slug]
        percent, n = _normalized_rmsep(name, outputs["model_1.default"], outputs["model_1.group_models"])
        result = outputs["eval_1.default"]
        assert n == count == len(result["cells"])
        assert result["normalized_rmsep_percent"] == pytest.approx(percent, abs=1e-9)
    elif case in ("erasmus", "rubberband", "klaverdijk"):
        cv = outputs["cv_1.default"]
        assert cv["selected_components"] == 2
        y = cv["observations"]
        rmse, q2 = errors(y, cv["out_of_fold_predictions"])
        np.testing.assert_allclose([rmse, q2], [cv["selected"]["rmsecv"], cv["selected"]["q2"]], atol=1e-9, rtol=0)
        fit, _ = errors(y, outputs["calibration_fit.default"])
        if case == "klaverdijk":
            assert cv["folds"] == 7 and cv["cv_method"] == "venetian"
            assert cv["preprocessing"][0]["node_type"] == "preprocess.emsc"
            t = outputs["batches_1.default"]["y_axis"]["sample_table"]
            assert set(t["analysis_group"]) == {"B1", "B2", "B3"} and len(y) == 38
            assert abs(fit - 3.67) <= 0.367 and abs(rmse - 4.34) <= 0.434
        else:
            assert cv["folds"] == len(y) == 70 and cv["n_features"] == 803
            assert fit == pytest.approx(0.9236394 if case == "erasmus" else 0.9018372, abs=0.0001)
    else:
        a, b = [outputs[f"partition_1.X_{part}"] for part in ("train", "test")]
        train, test = [x["y_axis"]["sample_table"] for x in (a, b)]
        ids, held = set(train["sample_id"]), set(test["sample_id"])
        assert ids.isdisjoint(held)
        y = np.ravel(b["target"])
        rmse, r2 = errors(y, outputs["predict_1.default"])
        result = outputs["eval_1.default"]
        np.testing.assert_allclose([rmse, r2], [result["rmse"], result["r2"]], atol=1e-9, rtol=0)
        if case == "kusumiyati":
            assert (len(ids), len(held)) == (200, 100)
            assert set(train["provider_phase"]) == {"calibration"} and set(test["provider_phase"]) == {"prediction"}
            rpd = np.std(y, ddof=1) / rmse
            assert abs(r2 - 0.82) <= 0.03 and abs(rmse - 0.89) <= 0.089 and abs(rpd - 2.40) <= 0.24
        else:
            assert (len(ids), len(held)) == (102, 34)
            if case == "peng":
                assert abs(r2 - 0.9865) <= 0.03 and abs(rmse - 0.17) <= 0.017
