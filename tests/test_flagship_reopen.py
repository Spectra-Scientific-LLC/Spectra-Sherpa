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
from tests.test_flagship_external import CORN_ARMS, SUBSET_EXCLUSIONS
from tests.test_publication_templates import (
    EXPECTED_NORMALIZED_RMSEP,
    PUBLICATION_TEMPLATES,
    _normalized_rmsep,
    _rubberband_control,
)

ERASMUS_ARMS = {f"erasmus_{name}": name for name in ("area", "max", "minmax")}
ROOT = os.environ.get("SHERPA_REPLAY_ROOT")
REOPEN = os.environ.get("SHERPA_REOPEN") == "1"
pytestmark = pytest.mark.skipif(not ROOT, reason="Opt-in disk-backed publication replay")
SHOOTOUT = tuple(
    f"tablet_{method}_{n}"
    for n in (2, 4)
    for method in ("raw", "msc", "snv", "d1", "d2", "d2snv", "bandraw", "bandmsc")
) + (
    "tablet_screen_2",
    "tablet_bandmsc2_2",
    "tablet_literature_2",
    "tablet_glsw_2",
    "tablet_glswcv_2",
    "tablet_glswref_2",
)
BENCHMARKS = (
    ("corn", "diesel", "stock", "derivative", "msc", "diesel_hl", "corn_pds", *CORN_ARMS, "diesel_full", *SHOOTOUT)
    if os.getenv("SHERPA_BENCHMARK_ARCHIVES")
    else ()
)
CASES = [
    "erasmus",
    *BENCHMARKS,
    *ERASMUS_ARMS,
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
async def test_reopen(case, test_session, auth_client, monkeypatch, test_user, tmp_path):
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
    if case in ERASMUS_ARMS:
        slug = "erasmus"
    launch = {"launch_mode": "example"}
    if case in BENCHMARKS:
        from spectra_sherpa.app.lib.export_artifact import build_export_artifact
        from spectra_sherpa.app.models.experiment import Experiment
        from tests.test_flagship_external import cohorts, graph, transfer_standards

        train, populations = cohorts(case, tmp_path)
        standards = transfer_standards(tmp_path, train, populations) if case in ("corn_pds", *CORN_ARMS) else {}
        # Archived GLSW help gives a=0.01. Equation 6 uses alpha=a² on the same cross-product.
        alpha = {"tablet_glswcv_2": 1e-5, "tablet_glswref_2": 0.01**2}.get(case, 0.01)
        spec = graph(case, populations, alpha=alpha)
        spec.update(name=case, category="calibration", description="Verified provider cohorts")
        roles = {}
        for i, node in enumerate(spec["template_data"]["nodes"]):
            node.update(position_x=i * 150, position_y=50, label=node["node_id"])
            if node["node_type"] == "data.file_load":
                key = node["node_id"]
                roles[key] = dict(
                    node_binding=key, role_type="X_spectra", binding_mode="embedded", required=True, description=key
                )
        spec["template_data"].update(data_roles=roles, status="ready")
    elif case == "rubberband":
        spec = _rubberband_control()
    else:
        (spec,) = [deepcopy(t) for t in PUBLICATION_TEMPLATES if slug in t["slug"]]
    if case.startswith("walnut-"):
        split = next(n for n in spec["template_data"]["nodes"] if n["node_id"] == "partition_1")
        split["parameters"]["random_seed"] = int(case.split("-")[1])
    if case in ERASMUS_ARMS:
        params = dict(method="scale", scale_method=ERASMUS_ARMS[case])
        for node in spec["template_data"]["nodes"]:
            if node["node_id"] == "snv_fit":
                node.update(parameters=params, label=ERASMUS_ARMS[case])
            if node["node_id"] == "cv_1":
                node["parameters"]["preprocessing"][0]["parameters"] = params
    record = root / "evidence.json"
    if REOPEN:
        proof = json.loads(record.read_text())
    else:
        t = WorkflowTemplate(**spec)
        test_session.add(t)
        await test_session.commit()
        project = await api("POST", "projects", json={"name": case})
        if case in BENCHMARKS:
            bindings = {}
            for name, d in {"train": train, **standards, **populations}.items():
                exp = Experiment(name=name, user_id=test_user.id, project_id=project["id"], metadata_path="{}")
                test_session.add(exp)
                await test_session.commit()
                filename = name + ".csv"
                content = build_export_artifact(d, filename=filename, format="portable_csv")["content"].encode()
                f = await api(
                    "POST",
                    f"experiments/{exp.id}/files",
                    data={"stage": "raw"},
                    files={"file": (filename, content, "text/csv")},
                )
                bindings[name] = dict(experiment_id=exp.id, file_id=f["id"])
            launch = dict(launch_mode="user", data_bindings=bindings)
        w = await api(
            "POST",
            f"workflow-templates/{t.id}/instantiate",
            json={"workflow_name": case, "project_id": project["id"], **launch},
        )
        r = await api("POST", f"workflows/{w['id']}/execute", json={})
        assert r["status"] == "completed", r.get("error")
        proof = {"workflow": w["id"], "run": r["run_id"], "project": project["id"], "ports": {}}
    ports = {
        "erasmus": ["calibration_fit.default", "data_1.target", "cv_1.default"],
        "klaverdijk": [
            "calibration_fit.default",
            "batches_1.default",
            "cv_1.default",
            "b4_source.default",
            "b4_predict.default",
            "b4_score.default",
        ],
        "peng": ["partition_1.X_train", "partition_1.X_test", "predict_1.default", "eval_1.default"],
        "anton-532": ["evaluation.default"],
        "oland-grassland": ["__workflow__.reproduction"],
    }
    ports["rubberband"] = ports["erasmus"]
    ports["kusumiyati"] = ports["peng"]
    if case in BENCHMARKS:
        ports[case] = [
            key + suffix for key in populations for suffix in (".target", "_predict.default", "_score.default")
        ]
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
    if case in BENCHMARKS:
        for key, d in populations.items():
            observed = outputs[key + ".target"]
            np.testing.assert_allclose(np.ravel(observed), np.ravel(d.target))
            rmse, r2 = errors(observed, outputs[key + "_predict.default"])
            metrics = outputs[key + "_score.default"]
            np.testing.assert_allclose([metrics["rmse"], metrics["r2"]], [rmse, r2])
    else:
        verify(case, spec["slug"], outputs)
    if case == "corn_pds5":
        for instrument, expected in (("MP5", 0.42005), ("MP6", 0.47792)):
            score = outputs[instrument + "_score.default"]
            assert score["n_samples"] == 20
            assert score["rmse"] == pytest.approx(expected, abs=0.000005)
    if case == "diesel_full":
        score = outputs["low_b_score.default"]
        assert score["n_samples"] == 121
        assert score["rmse"] == pytest.approx(0.0025, abs=0.00005)
    if case == "tablet_glswref_2":
        keep = np.delete(np.arange(460), np.array(SUBSET_EXCLUSIONS) - 1)
        for suffix in (".target", "_predict.default"):
            np.testing.assert_allclose(np.ravel(outputs["test" + suffix])[keep], np.ravel(outputs["subset" + suffix]))
        for role, n, expected in (("test", 460, 3.873), ("subset", 451, 2.252), ("validation", 40, 4.626)):
            score = outputs[role + "_score.default"]
            assert score["n_samples"] == n and score["rmse"] == pytest.approx(expected, abs=0.001)
    report = (await api("GET", f"workflows/{proof['workflow']}/export/report-data", params={"run_ids": proof["run"]}))[
        "runs"
    ][0]
    assert report["id"] == proof["run"] and report["status"] == "completed"
    if slug == "peng":
        _verify_walnut_report(case, report, outputs, root)
    if case == "tablet_glswref_2":
        # Bound report projection, while preserving the exact replay state in retained outputs.
        assert len(json.dumps(report).encode()) < 4 * 1024**2
        stats = {row["node_id"]: row["metrics"] for row in report["validation_summary"]["regression_results"]}
        assert stats["model"]["rmse"] == pytest.approx(2.587, abs=0.001)
        # Wise Fig. 2. The subset is a sensitivity check, never a substitute for the full test.
        assert stats["subset_score"]["rmse"] == pytest.approx(2.16, rel=0.1)
        assert stats["test_score"]["rmse"] > 2.16 * 1.1
    (root / ("report2.json" if REOPEN else "report.json")).write_text(json.dumps(report))
    if REOPEN and os.getenv("SHERPA_CHECK_STDIO") and not case.startswith("walnut-"):
        await verify_mcp(
            case, test_session, test_user, root, proof, report, outputs, populations if case in BENCHMARKS else {}
        )
    if not REOPEN:
        record.write_text(json.dumps(proof))
    else:
        (root / "reopened.json").write_text(json.dumps(outputs))


def _verify_walnut_report(case, report, outputs, root):
    params = report["params_snapshot"]
    seed = 42 if case == "peng" else int(case.split("-")[1])
    assert params["partition_1"]["random_seed"] == seed
    assert params["model_1"]["n_components"] == 3 and not params["model_1"]["scale"]
    comparison = report["results_summary"]["eval_1"]["comparison"]
    held = outputs["partition_1.X_test"]
    assert comparison["metadata"]["sample_ids"] == held["y_axis"]["sample_table"]["sample_id"]
    rows = comparison["data"]
    assert [row["sample"] for row in rows] == comparison["metadata"]["sample_ids"]
    np.testing.assert_array_equal([row["reference"] for row in rows], np.ravel(held["target"]))
    np.testing.assert_array_equal([row["predicted"] for row in rows], np.ravel(outputs["predict_1.default"]))
    if REOPEN:
        assert report == json.loads((root / "report.json").read_text())


def errors(y, pred):
    y, pred = np.ravel(y), np.ravel(pred)
    assert y.shape == pred.shape
    mse = np.mean((y - pred) ** 2)
    return np.sqrt(mse), 1 - mse / np.var(y)


def verify_yeast_predictions(outputs):
    """Recompute the seven training references and all predictions independently of the graph executor."""
    from sklearn.cross_decomposition import PLSRegression

    cv = outputs["cv_1.default"]
    dataset = outputs["batches_1.default"]
    x, y = np.asarray(dataset["data"]), np.ravel(dataset["target"])
    axis = np.asarray(dataset["x_axis"]["data"])
    np.testing.assert_array_equal(axis, np.arange(450, 1801))
    np.testing.assert_array_equal(y, cv["observations"])
    folds = np.asarray(cv["held_out_fold"])
    np.testing.assert_array_equal(folds, np.arange(38) % 7 + 1)
    z = (axis - axis.mean()) / axis.std()
    baseline = np.column_stack((np.ones_like(z), z, z**2))

    def predict(train, query):
        design = np.column_stack((baseline, x[train].mean(axis=0)))

        def correct(rows):
            weights = np.linalg.lstsq(design, rows.T, rcond=None)[0]
            return ((rows.T - baseline @ weights[:3]) / weights[3]).T

        model = PLSRegression(n_components=2, scale=False).fit(correct(x[train]), y[train])
        return model.predict(correct(query)).ravel()

    held = np.empty(len(y))
    for fold in range(1, 8):
        held[folds == fold] = predict(folds != fold, x[folds == fold])
    np.testing.assert_allclose(held, cv["out_of_fold_predictions"], atol=1e-7, rtol=0)
    np.testing.assert_allclose(predict(slice(None), x), np.ravel(outputs["calibration_fit.default"]), atol=1e-7, rtol=0)
    b4 = outputs["b4_source.default"]
    bands = np.asarray(b4["x_axis"]["data"])
    keep = (bands >= 450) & (bands <= 1800)
    np.testing.assert_array_equal(bands[keep], axis)
    external = predict(slice(None), np.asarray(b4["data"])[:, keep])
    np.testing.assert_allclose(external, np.ravel(outputs["b4_predict.default"]), atol=1e-7, rtol=0)
    assert errors(b4["target"], external)[0] == pytest.approx(outputs["b4_score.default"]["rmse"], abs=1e-7)


def verify(case, slug, outputs):
    if case == "oland-grassland":
        claim = outputs["__workflow__.reproduction"]
        assert len(claim["components"]) == 10 and all(r["within_tolerance"] for r in claim["components"])
    elif case == "anton-532":
        report = outputs["evaluation.default"]
        from importlib.resources import files

        source = files("spectra_sherpa").joinpath("data/publication_protocols/anton-532.json")
        reference = json.loads(source.read_text(encoding="utf-8"))["rows"]
        predictions = {}
        members = {r["sample_id"]: r["source_fold"] for r in report["membership"]}
        assert len(members) == 270
        assert report["fold_sizes"] == [50, 55, 55, 55, 55]
        for fold in report["fold_evidence"]:
            ids = fold["validation_identity"]["sample_ids"]
            assert set(ids) == {k for k, v in members.items() if v == fold["fold"]}
            assert set(fold["calibration_ids"]) == set(members) - set(ids)
            assert np.shape(fold["validation_predictions"]) == (len(set(ids)), 3)
            for sid, prediction in zip(ids, fold["validation_predictions"], strict=True):
                assert sid not in predictions and reference[sid][2] == fold["fold"]
                predictions[sid] = prediction
        assert predictions.keys() == reference.keys()
        observed = {r["target"]: r["sherpa_r2"] for r in report["metrics"]}
        for index, name in enumerate(("glucose", "Na_acetate", "Mg_SO4")):
            y = [reference[sid][3][index] for sid in predictions]
            fitted = [row[index] for row in predictions.values()]
            _, pooled = errors(y, fitted)
            assert observed[name] == pytest.approx(pooled, abs=1e-12)
        assert {r["target"]: float(r["published_r2"]) for r in report["metrics"]} == {
            "glucose": 0.87,
            "Na_acetate": 0.43,
            "Mg_SO4": 0.87,
        }
        assert report["status"] == "Fold replay only"
        assert {row["target"]: row["printed_match"] for row in report["metrics"]} == {
            "glucose": True,
            "Na_acetate": False,
            "Mg_SO4": True,
        }
    elif case.startswith("fornasaro"):
        name, _, count = EXPECTED_NORMALIZED_RMSEP[slug]
        percent, n = _normalized_rmsep(name, outputs["model_1.default"], outputs["model_1.group_models"])
        result = outputs["eval_1.default"]
        assert n == count == len(result["cells"])
        assert result["normalized_rmsep_percent"] == pytest.approx(percent, abs=1e-9)
    elif case in ("erasmus", "rubberband", "klaverdijk", *ERASMUS_ARMS):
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
            b4 = outputs["b4_source.default"]["y_axis"]["sample_table"]
            assert set(b4["analysis_group"]) == {"B4"} and len(b4["sample_id"]) == 13
            assert set(t["sample_id"]).isdisjoint(b4["sample_id"])
            score = outputs["b4_score.default"]
            assert score["n_samples"] == 13 and score["rmse"] == pytest.approx(4.358173, abs=1e-5)
            verify_yeast_predictions(outputs)
            assert round(float(fit), 2) == 3.67
            assert round(float(rmse), 2) == 4.15  # Reconstructed folds differ from the paper's 4.34 mM.
        else:
            assert cv["folds"] == len(y) == 70 and cv["n_features"] == 803
            if case in ERASMUS_ARMS:
                expected = {"max": (1.03380, 1.11307), "minmax": (1.02942, 1.10905), "area": (0.97216, 1.04167)}
                np.testing.assert_allclose([fit, rmse], expected[ERASMUS_ARMS[case]], atol=1e-4)
            else:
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


async def verify_mcp(case, test_session, test_user, root, proof, report, outputs, populations):
    from tests.flagship_stdio import inspect_saved

    await inspect_saved(test_session, test_user, root, proof)
    mcp = json.loads((root / "mcp.json").read_text())["get_results"]
    assert mcp["availability"] == "available"
    summary = report["validation_summary"]
    assert summary == json.loads((root / "report.json").read_text())["validation_summary"]
    assert mcp["study_metrics"] == summary["study_metrics"]
    facts = mcp["study_metrics"]
    assert all("predictions" not in fact and "cells" not in fact for fact in facts)
    stats = {row["node_id"]: row for row in mcp["regression_results"]}
    if case in BENCHMARKS:
        for key in populations:
            for metric in ("n_samples", "rmse", "r2", "bias"):
                assert stats[key + "_score"]["metrics"][metric] == pytest.approx(
                    outputs[key + "_score.default"][metric]
                )
    elif case == "oland-grassland":
        assert mcp["reproduction"]["components"] == report["reproduction"]["components"]
    elif case == "anton-532":
        summary = report["validation_summary"]
        rows = {r["label"]: r["value"] for r in summary["summary_rows"]}
        binding = report["saved_definition"]["study_binding"]
        assert report["saved_definition"]["data_context"]["source_origin"] == "example"
        assert report["saved_definition"]["data_context"]["data_source_id"] is None
        assert binding["source_node_id"] == "evaluation"
        assert binding["template_id"] == "anton-532-publisher-fold-pls"
        assert binding["source_sha256"] == outputs["evaluation.default"]["provenance"]["bundled_sha256"]
        assert binding == mcp["retained_context"]["study_binding"]
        assert rows["Cross-validation design (evaluation)"].startswith("5 publisher folds")
        assert len(summary["study_metrics"]) == 3
        assert {r["target"]: r["value"] for r in facts} == {
            r["target"]: r["sherpa_r2"] for r in outputs["evaluation.default"]["metrics"]
        }
    elif case.startswith("fornasaro"):
        assert facts[0]["value"] == outputs["eval_1.default"]["normalized_rmsep_percent"]
    elif case in ("klaverdijk", "erasmus", "rubberband", *ERASMUS_ARMS):
        unit = "mM" if case == "klaverdijk" else "% w/w"
        assert facts[0]["units"] == unit and facts[1]["units"] is None
        assert summary["study_read_gaps"] == mcp["study_read_gaps"] == []
        assert any(row["label"] == "RMSECV (cv_1)" and f" {unit} ·" in row["value"] for row in summary["summary_rows"])
        assert facts[0]["value"] == outputs["cv_1.default"]["selected"]["rmsecv"]
        assert "calibration_fit" in stats
        if case == "klaverdijk":
            assert stats["b4_score"]["metrics"]["rmse"] == outputs["b4_score.default"]["rmse"]
    else:
        assert stats["eval_1"]["metrics"]["r2"] == outputs["eval_1.default"]["r2"]
        if case == "kusumiyati":
            assert summary["fruit_comparison"]["sample_sd_over_rmsep"]["outcome"] == "formula_unresolved"
            (row,) = [r for r in summary["summary_rows"] if r["label"] == "RPD (sample SD / RMSEP)"]
            assert "paper formula unresolved" in row["value"]
            assert stats["eval_1"]["reference_sd"] / stats["eval_1"]["metrics"]["rmse"] == pytest.approx(
                2.402318, abs=1e-5
            )
