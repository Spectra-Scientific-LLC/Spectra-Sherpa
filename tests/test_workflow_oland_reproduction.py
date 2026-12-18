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
    # Every published share matches, but the claim itself is only partly reproduced.
    assert comparison["status"] == "Partly reproduced", comparison
    assert len(comparison["components"]) == 10
    assert comparison["population"] == claim["population"]
    pca = comparison["pca"]
    assert pca["band_sd_ddof"] == 0 and pca["covariance_ddof"] == 1
    # Independently diagonalize the sample Gram matrix from all 317 CSV columns.
    x = np.loadtxt(BUNDLED_PACK / claim["source"]["bundled_file"], delimiter=",", skiprows=2, usecols=range(1, 318))
    z = (x - x.mean(axis=0)) / x.std(axis=0)
    gram = z @ z.T / (len(z) - 1)
    eigenvalues = np.linalg.eigvalsh(gram)[::-1][:10]
    np.testing.assert_allclose(pca["eigenvalues"], eigenvalues, rtol=1e-9, atol=0)
    assert pca["total_variance"] == pytest.approx(np.trace(gram))
    np.testing.assert_allclose(
        [row["observed_percent"] for row in comparison["components"]],
        eigenvalues * 100 / np.trace(gram),
        rtol=1e-9,
        atol=0,
    )
    for row, expected in zip(comparison["components"], claim["metric"]["components"], strict=True):
        assert row["component"] == expected["component"]
        assert row["published_value"] == expected["published_value"]
        assert row["absolute_tolerance"] == expected["absolute_tolerance"]
        assert abs(Decimal(str(row["difference_pp"]))) <= Decimal(expected["absolute_tolerance"])
        assert row["within_tolerance"]

    report = await request("GET", f"workflows/{workflow['id']}/export/report-data", params={"run_ids": run["run_id"]})
    assert report["runs"][0]["reproduction"] == comparison
    # Fresh examples can have a bound source without a separate selection revision.
    selection = report["runs"][0]["selection_provenance"]
    assert selection["workflow_version_id"] is not None
    assert selection["state"] == "unavailable" and selection["revisions"] == []
    assert selection["reason"] == "No sheet-specific data selection revision was recorded for this run."
    definition = report["runs"][0]["saved_definition"]
    binding = definition["study_binding"]
    assert binding["template_id"] == claim["template"]["id"]
    assert binding["source_sha256"] == claim["source"]["sha256"]
    from spectra_sherpa.app.services.study_identity import confirmed_binding

    for change in ({"claim_revision": 999}, {"source_sha256": "0" * 64}, {"unknown": "hidden"}):
        assert confirmed_binding(dict(definition, study_binding={**binding, **change}), None, comparison) is None
    assert confirmed_binding(definition, None, dict(comparison, status="Unverified")) is None
    assert any(node["node_type"] == "model.pca" for node in report["runs"][0]["saved_definition"]["nodes"])


@pytest.mark.asyncio
async def test_oland_starter_runs_on_the_my_dataset_selection(auth_client, test_session, monkeypatch):
    """My Dataset binds its selection through the collection loader (staging finding #22)."""
    from spectra_sherpa.app.core.template_loader import TemplateLoader
    from spectra_sherpa.app.db import session as db_session
    from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
    from spectra_sherpa.app.types import ensure_type_registry_loaded

    ensure_type_registry_loaded()
    claim = oland_claim()
    monkeypatch.delenv("SPECTRA_LOCAL_EXAMPLE_PACK", raising=False)
    monkeypatch.setattr(db_session, "async_session", async_sessionmaker(test_session.bind, expire_on_commit=False))
    data = next(item for item in TemplateLoader().load_all() if item["slug"] == claim["template"]["id"])
    test_session.add(WorkflowTemplate(**data))
    await test_session.commit()

    async def request(method, path, **kwargs):
        response = await auth_client.request(method, f"/api/v1/{path}", **kwargs)
        assert response.is_success, response.text
        return response.json()

    project = await request("POST", "projects", json={"name": "Öland from My Dataset"})
    experiment = await request(
        "POST",
        "experiments",
        json={"name": "Öland", "metadata": {"source_kind": "builtin_reference"}, "project_id": project["id"]},
    )
    imported = await request(
        "POST",
        f"experiments/{experiment['id']}/import-reference",
        json={"datasets": [{"source": "builtin", "name": "prepared-dryad-grassland-hyspex-species-manual"}]},
    )
    (oland_file,) = imported["files"]
    templates = (await request("GET", "workflow-templates", params={"limit": 200}))["templates"]
    (template,) = [item for item in templates if item["slug"] == claim["template"]["id"]]
    workflow = await request(
        "POST",
        f"workflow-templates/{template['id']}/instantiate",
        json={
            "workflow_name": "Öland PCA",
            "project_id": project["id"],
            "launch_mode": "user",
            "data_bindings": {"data_1": {"experiment_id": experiment["id"], "file_ids": [oland_file["id"]]}},
        },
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
    assert comparison["status"] == "Partly reproduced", comparison
    assert len(comparison["components"]) == 10


def test_a_selection_with_more_than_the_oland_member_is_refused_with_a_reason():
    from spectra_sherpa.app.services.reproduction_evidence import oland_graph_issue, oland_issue_message

    claim = oland_claim()
    dataset = SherpaDataset(X=np.zeros((104, 317)))
    dataset.set_extra(
        "ingestion.authority",
        {"source_members": [{"sha256": claim["source"]["sha256"]}, {"sha256": "0" * 64}]},
    )
    assert oland_population_issue(dataset, claim) == "source_mismatch"
    assert "Grassland hyspex species" in oland_issue_message("source_mismatch")
    collection_graph = {
        "nodes": [
            {"node_id": "data_1", "node_type": "data.collection_load", "parameters": {}},
            {
                "node_id": "model_1",
                "node_type": "model.pca",
                "parameters": {"n_components": claim["settings"]["n_components"], "standardized": True},
            },
        ],
        "edges": [{"from_node_id": "data_1", "from_output": "default", "to_node_id": "model_1", "to_input": "default"}],
    }
    assert oland_graph_issue(collection_graph, claim) is None
    collection_graph["nodes"].append({"node_id": "extra", "node_type": "preprocess.normalize", "parameters": {}})
    assert oland_graph_issue(collection_graph, claim) == "settings_mismatch"


@pytest.mark.parametrize("change", ["plot", "sample_id", "position", "spectrum", "wavelength", "units"])
def test_same_shape_does_not_establish_plot_identity(change):
    from spectra_sherpa.app.lib.io import load_csv_as_sherpa

    claim = oland_claim()
    ds = load_csv_as_sherpa(BUNDLED_PACK / claim["source"]["bundled_file"])
    ds.set_extra("ingestion.authority", {"source_members": [{"sha256": claim["source"]["sha256"]}]})
    assert oland_population_issue(ds, claim) is None
    if change == "spectrum":
        ds.X[[0, 1]] = ds.X[[1, 0]]
    elif change == "wavelength":
        axis = ds.feature_axis
        axis.data[2] += 0.001
        ds.feature_axis = axis
    elif change == "units":
        axis = ds.feature_axis
        axis.units = "um"
        ds.feature_axis = axis
    else:
        field = {"plot": "producer_label", "position": "source_position"}.get(change, change)
        axis = ds.sample_axis
        column = axis.sample_table[field]
        column[0], column[1] = column[1], column[0]
        ds.sample_axis = axis
    assert oland_population_issue(ds, claim) == "population_mismatch"


def test_oland_limits_follow_each_printed_digit_and_include_both_endpoints():
    claim = oland_claim()
    components = claim["metric"]["components"]
    assert [row["component"] for row in components] == list(range(1, 11))
    for sign in (-1, 1):
        for excess in (Decimal(0), Decimal("0.0000001")):
            ratios = []
            for row in components:
                value = Decimal(row["published_value"])
                half = Decimal(1).scaleb(value.as_tuple().exponent) / 2
                assert Decimal(row["absolute_tolerance"]) == half
                ratios.append(float((value + sign * (half + excess)) / 100))
            rows = _variance_comparison(claim, ratios)
            assert all(row["within_tolerance"] == (excess == 0) for row in rows)


@pytest.mark.parametrize("fault", ["reordered", "missing", "nonfinite", "wrong_ratio", "wrong_scores"])
def test_invalid_spectrum_cannot_match(fault):
    from spectra_sherpa.app.services.reproduction_evidence import _pca_evidence

    source = SherpaDataset(X=np.zeros((104, 317)))
    scores = SherpaDataset(X=np.eye(104, 10))
    eigenvalues = np.arange(10, 0, -1, dtype=float)
    scores.X[:] *= np.sqrt(104 * eigenvalues)
    if fault == "reordered":
        eigenvalues = eigenvalues[::-1]
        scores.X[:] = scores.X[:, ::-1]
    elif fault == "missing":
        eigenvalues = eigenvalues[:-1]
    elif fault == "nonfinite":
        eigenvalues[1] = np.nan
    elif fault == "wrong_scores":
        scores.X[0, 0] = 0
    ratios = eigenvalues / (317 * 104 / 103)
    if fault == "wrong_ratio":
        ratios[0] += 0.00001
    with pytest.raises(ValueError, match="Inconsistent PCA spectrum"):
        _pca_evidence(source, scores, {"eigenvalues": eigenvalues, "explained_variance": ratios})


@pytest.mark.parametrize(
    "case",
    ["legacy", "miss", "delta", "observed", "pass_flag", "source", "settings", "total", "order", "spectrum", "valid"],
)
def test_saved_report_and_inspection_agree(case, tmp_path, monkeypatch):
    from copy import deepcopy
    from dataclasses import replace
    from types import SimpleNamespace

    from spectra_sherpa.app.api.v1.routes.workflow_export import _saved_report_reproduction
    from spectra_sherpa.app.schemas.run_evidence import RunEvidence
    from spectra_sherpa.app.services import run_output_retention as retention
    from spectra_sherpa.app.services.inspection_reproduction import retained_reproduction
    from spectra_sherpa.app.services.run_population_summary import RetainedDefinitionRead

    monkeypatch.setattr(retention, "settings", replace(retention.settings, data_dir=tmp_path))
    claim = deepcopy(oland_claim())
    ratios = [float(Decimal(row["published_value"]) / 100) for row in claim["metric"]["components"]]
    ratios[0] = 0.6545 if case != "miss" else 0.65449
    report = {
        "schema_version": 1,
        "claim_id": claim["id"],
        "claim_revision": claim["revision"],
        **{key: claim[key] for key in ("publication", "population", "source", "template", "settings")},
        "status": "Unverified" if case == "miss" else "Reproduced",
        "reason": "outside_published_tolerance" if case == "miss" else None,
        "components": _variance_comparison(claim, ratios),
    }
    row = report["components"][0]
    if case == "delta":
        row["difference_pp"] = 0.0
    elif case == "observed":
        row["observed_percent"] = 52.0
    elif case == "pass_flag":
        row.update(observed_percent=65.4, difference_pp=-0.1, within_tolerance=True)
    elif case == "source":
        report["source"]["sha256"] = "a" * 64
    elif case == "settings":
        report["settings"]["n_components"] = 9
    elif case in {"total", "order", "spectrum", "valid"}:
        from spectra_sherpa.app.services.reproduction_evidence import reference_plot_digest

        total = 317 * 104 / 103
        eigenvalues = [ratio * total for ratio in ratios]
        if case == "spectrum":
            eigenvalues[0] *= 0.99
        report["pca"] = dict(
            plot_order_sha256="a" * 64 if case == "order" else reference_plot_digest(claim),
            band_sd_ddof=0,
            covariance_ddof=1,
            total_variance=1.0 if case == "total" else total,
            eigenvalues=eigenvalues,
        )
    raw = retention.retain_run_outputs(1, {"__workflow__": {"reproduction": report}}, {})
    run = SimpleNamespace(user_id=1, evidence_completeness=raw)
    item = RunEvidence.model_validate(raw).outputs["__workflow__"]["reproduction"]
    saved = _saved_report_reproduction(run, RetainedDefinitionRead())
    inspected = retained_reproduction(1, item)
    assert saved["status"] == inspected.status == ("Partly reproduced" if case in {"legacy", "valid"} else "Unverified")
    assert saved["reason"] == inspected.reason
    assert saved["components"] == [row.model_dump() for row in inspected.components]
    if case in {"legacy", "miss", "valid"}:
        assert saved["components"] == report["components"]
        assert saved["reason"] == report["reason"]
    else:
        assert saved["reason"] == "retained_comparison_unavailable"
        assert not saved["components"] and "pca" not in saved and inspected.pca is None
    assert retention.read_output(1, item) == report


@pytest.mark.parametrize(
    "change",
    [
        "none",
        "source_sha256",
        "dataset_version",
        "template_id",
        "template_revision",
        "no_source",
        "no_template",
        "layout",
        "stale_graph",
        "other_fit",
        "disconnected",
        "no_settings",
        "boolean_revision",
        "duplicate_node",
        "boolean_schema",
    ],
)
def test_saved_pca_identity_requires_the_same_comparison(change, tmp_path, monkeypatch):
    """A valid component comparison alone cannot identify the study that produced it."""
    from dataclasses import replace
    from types import SimpleNamespace

    from spectra_sherpa.app.services import run_output_retention as retention
    from spectra_sherpa.app.services.inspection_science import _metrics
    from spectra_sherpa.app.services.reproduction_evidence import oland_record
    from spectra_sherpa.app.services.study_identity import confirmed_binding

    monkeypatch.setattr(retention, "settings", replace(retention.settings, data_dir=tmp_path))
    dataset, claim = oland_record()
    shares = [float(Decimal(row["published_value"]) / 100) for row in claim["metric"]["components"]]
    report = {
        "schema_version": 1,
        "claim_id": claim["id"],
        "claim_revision": claim["revision"],
        **{key: claim[key] for key in ("publication", "population", "source", "template", "settings")},
        "status": "Partly reproduced",
        "reason": None,
        "components": _variance_comparison(claim, shares),
    }
    binding = dict(
        schema_version="spectrasherpa-study/1",
        template_id=claim["template"]["id"],
        template_revision=claim["template"]["revision"],
        template_sha256="a" * 64,
        dataset_id=dataset["dataset_id"],
        dataset_version=claim["source"]["version"],
        source_sha256=claim["source"]["sha256"],
        source_node_id="data_1",
        claim_id=claim["id"],
        claim_revision=claim["revision"],
    )
    from spectra_sherpa.app.services.dag.integrity import compute_workflow_hash

    nodes = [
        dict(node_id="data_1", node_type="data.file_load", parameters={"file_id": 1}),
        dict(node_id="model_1", node_type="model.pca", parameters={"n_components": "10", "standardized": True}),
    ]
    edges = [dict(from_node_id="data_1", from_output="default", to_node_id="model_1", to_input="default")]
    original_hash = compute_workflow_hash(nodes, edges)
    if change.startswith("no_"):
        report.pop(change[3:])
    elif change == "layout":
        nodes[1]["position_x"] = 800
    elif change == "stale_graph":
        nodes[0]["parameters"]["file_id"] = 2
    elif change == "other_fit":
        nodes[1]["parameters"]["n_components"] = "5"
    elif change == "disconnected":
        edges.clear()
    elif change == "duplicate_node":
        nodes.append(dict(nodes[0]))
    elif change == "boolean_schema":
        report["schema_version"] = True
    elif change == "boolean_revision":
        report["claim_revision"] = True
    elif change != "none":
        binding[change] = {
            "source_sha256": "0" * 64,
            "dataset_version": "2000-01-01",
            "template_id": "different",
            "template_revision": 999,
        }[change]
    digest = original_hash if change == "stale_graph" else compute_workflow_hash(nodes, edges)
    definition = dict(schema_version=1, integrity_hash=digest, study_binding=binding, nodes=nodes, edges=edges)
    evidence = retention.retain_run_outputs(1, {"__workflow__": {"definition": definition, "reproduction": report}}, {})
    run = SimpleNamespace(
        id=1,
        workflow_id=2,
        user_id=1,
        integrity_hash=definition["integrity_hash"],
        evidence_completeness=evidence,
        params_snapshot={},
    )
    result = _metrics(run, "c" * 64)
    if change in ("boolean_revision", "boolean_schema"):
        assert result["reproduction"]["status"] == "Unverified"
        assert not result["reproduction"]["components"]
    else:
        assert result["reproduction"]["status"] == "Partly reproduced"
        assert len(result["reproduction"]["components"]) == 10
    valid = change in ("none", "layout")
    assert result["retained_context"]["study_binding"] == (binding if valid else None)
    assert (confirmed_binding(definition, None, report) is not None) == valid
