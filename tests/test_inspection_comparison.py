"""Comparison reuses public scientific qualification without identity disclosure."""

import asyncio
import json
from dataclasses import replace

import pytest

from spectra_sherpa.app.services import inspection_comparison as comparison
from spectra_sherpa.app.services import run_output_retention as retention
from spectra_sherpa.app.services.inspection_bridge import InspectionRefused
from tests.test_inspection_runs import call, run_facts  # noqa: F401
from tests.test_run_evaluation_comparison import saved_run


@pytest.fixture
async def compared_runs(run_facts, tmp_path, monkeypatch, request):  # noqa: F811
    monkeypatch.setattr(retention, "settings", replace(retention.settings, data_dir=tmp_path))
    sessions, _, runs, user = run_facts
    assert user.id == 1  # Shared canonical fixture stores exact files for actor1.
    async with sessions() as session:
        for index, run in enumerate(runs[:2]):
            retained = saved_run(run.id, delta=(index + 1) / 10, units=getattr(request, "param", "wt %"))
            current = await session.get(type(run), run.id)
            current.evidence_completeness = retained.evidence_completeness
            current.diagnostics = retained.diagnostics
        await session.commit()
    return run_facts


async def test_comparison_matches_authority_and_independent_rmse(compared_runs):
    from spectra_sherpa.app.services.scientific_comparison import compare_saved_run_evidence

    sessions, _, runs, _ = compared_runs
    result = await call(compared_runs, "compare_runs", {"run_ids": [run.id for run in runs[:2]]})
    async with sessions() as session:
        stored = [await session.get(type(run), run.id) for run in runs[:2]]
        expected = await asyncio.to_thread(compare_saved_run_evidence, stored)
    for actual, canonical in zip(result["sections"], expected.pairs[0].sections, strict=True):
        assert actual["role"] == canonical.role and actual["state"] == canonical.state
        assert actual["metric_values"] == canonical.metric_values
    cv = next(section for section in result["sections"] if section["role"] == "training_cv")
    assert cv["state"] == "comparable"
    assert cv["metric_values"]["rmse"] == pytest.approx({"left": 0.1, "right": 0.2})
    # Step ids and their executed settings are workflow metadata, read like get_run_settings.
    assert {(row["node_id"], row["setting"]) for row in result["setting_differences"]} == {
        ("different-node-1", None),
        ("different-node-2", None),
    }
    assert any("exploratory" in note for note in result["limitations"])
    encoded = json.dumps(result)
    for secret in (
        "sample_ids",
        "observations",
        "predictions",
        "source:0",
        "parameters",
        "partition_digest",
    ):
        assert secret not in encoded


@pytest.mark.parametrize("changed", ["folds", "source"])
async def test_mismatched_evidence_requires_reevaluation(compared_runs, changed):
    sessions, _, runs, _ = compared_runs
    replacement = saved_run(
        runs[1].id,
        changed_input=changed == "source",
        folds=([{"train": [0, 2], "test": [1, 3]}, {"train": [1, 3], "test": [0, 2]}] if changed == "folds" else None),
    )
    async with sessions() as session:
        run = await session.get(type(runs[1]), runs[1].id)
        run.evidence_completeness = replacement.evidence_completeness
        run.diagnostics = replacement.diagnostics
        await session.commit()
    result = await call(compared_runs, "compare_runs", {"run_ids": [run.id for run in runs[:2]]})
    cv = next(section for section in result["sections"] if section["role"] == "training_cv")
    assert cv["reason_code"] == ("different_cv_folds" if changed == "folds" else "different_inputs")
    assert cv["state"] == "reevaluation_needed" and cv["metric_values"] == {}


async def test_legacy_evidence_is_unavailable_not_zero(run_facts):  # noqa: F811
    result = await call(run_facts, "compare_runs", {"run_ids": [run.id for run in run_facts[2][:2]]})
    assert all(section["state"] == "unavailable" and not section["metric_values"] for section in result["sections"])
    assert all(
        section["population"]["evaluation_count"] is None for run in result["runs"] for section in run["sections"]
    )


@pytest.mark.parametrize("ids", [[1], [1, 1], [1, 2, 3], [True, 2], [0, 2], ["1", 2]])
async def test_two_distinct_typed_runs_required(run_facts, ids):  # noqa: F811
    with pytest.raises(InspectionRefused, match="invalid_arguments"):
        await call(run_facts, "compare_runs", {"run_ids": ids})


async def test_every_selected_run_requires_project_custody(compared_runs):
    sessions, _, runs, _ = compared_runs
    async with sessions() as session:
        run = await session.get(type(runs[1]), runs[1].id)
        run.project_id = None
        await session.commit()
    with pytest.raises(InspectionRefused):
        await call(compared_runs, "compare_runs", {"run_ids": [run.id for run in runs[:2]]})


async def test_combined_budget_cannot_be_swallowed_by_authority(compared_runs, monkeypatch):
    monkeypatch.setattr(comparison, "MAX_FILE_READ_BYTES", 1)
    with pytest.raises(InspectionRefused, match="inspection_failed"):
        await call(compared_runs, "compare_runs", {"run_ids": [run.id for run in compared_runs[2][:2]]})


async def test_changed_second_run_refuses_computed_disclosure(compared_runs, monkeypatch):
    sessions, _, runs, _ = compared_runs
    original = comparison.read_comparison

    async def changed(*args):
        result = await original(*args)
        async with sessions() as session:
            run = await session.get(type(runs[1]), runs[1].id)
            run.diagnostics = {"changed": True}
            await session.commit()
        return result

    monkeypatch.setattr("spectra_sherpa.app.services.inspection_bridge.read_comparison", changed)
    with pytest.raises(InspectionRefused, match="retained_evidence_changed"):
        await call(compared_runs, "compare_runs", {"run_ids": [run.id for run in runs[:2]]})


@pytest.mark.parametrize("hidden", ["location", "large", "depth"])
async def test_incomplete_settings_cannot_establish_equality(compared_runs, monkeypatch, hidden):
    from spectra_sherpa.app.services import inspection_settings as settings

    ids = [run.id for run in compared_runs[2][:2]]

    async def read(sessions, identity, arguments):
        marker = "a" if arguments.run_id == ids[0] else "b"
        value = {
            "location": {"path": f"/private/{marker}"},
            "large": marker * 50000,
            "depth": [[[[[[[[[marker]]]]]]]]],
        }[hidden]
        notes = []
        steps = settings.project_steps(
            [{"node_id": "load", "node_type": "data.file_load"}], [], {"load": {"selection": value}}, notes
        )
        return {"steps": steps, "limitations": notes}

    monkeypatch.setattr(settings, "read_run_settings", read)
    result = await call(compared_runs, "compare_runs", {"run_ids": ids})
    assert result["setting_differences"] is None
    assert any("incomplete" in note for note in result["limitations"])
    assert "/private/" not in json.dumps(result)
    assert any(row["state"] == "comparable" for row in result["sections"])


def test_effective_inactive_and_uncertain_settings_and_v2():
    from spectra_sherpa.app.services.inspection_comparison import explain_changes
    from spectra_sherpa.app.services.inspection_settings import compare_recorded_settings
    from spectra_sherpa.mcp.response_contract import previous_response

    def step(scale, n):
        return {
            "steps": [
                {
                    "node_id": "fit",
                    "node_type": "model.fitted_pls",
                    "settings_source": "effective",
                    "settings": {"scale": scale},
                    "inactive_settings": {"n_components": {"value": n}},
                }
            ]
        }

    a, b = step(False, 4), step(True, 6)
    changes, _ = explain_changes(a, b, compare_recorded_settings(a, b), {"fit"})
    assert {row["setting"]: row["activity"] for row in changes} == {"scale": "effective", "n_components": "inactive"}
    wire = previous_response("compare_runs", {"sections": [{"reason_code": "matched"}], "setting_differences": changes})
    assert wire["sections"] == [{}] and all("activity" not in row for row in wire["setting_differences"])
    b["steps"][0]["settings_source"] = "saved"
    changes, _ = explain_changes(a, b, compare_recorded_settings(a, b), {"fit"})
    assert all(row.get("activity", "uncertain") == "uncertain" for row in changes)


@pytest.mark.parametrize("compared_runs", [None], indirect=True)
async def test_compare_runs_with_missing_units_retains_scores_without_ranking(compared_runs):
    _, _, runs, _ = compared_runs
    result = await call(compared_runs, "compare_runs", {"run_ids": [run.id for run in runs[:2]]})
    cv = next(section for section in result["sections"] if section["role"] == "training_cv")
    assert (cv["state"], cv["reason_code"]) == ("descriptive_only", "missing_units")
    assert cv["metric_values"]["rmse"] == pytest.approx({"left": 0.1, "right": 0.2})


async def test_target_transport_identity_is_not_a_different_response(compared_runs):
    sessions, _, runs, _ = compared_runs
    async with sessions() as session:
        for run in runs[:2]:
            retained = saved_run(run.id, target_id=None)
            row = await session.get(type(run), run.id)
            row.evidence_completeness = retained.evidence_completeness
            row.diagnostics = retained.diagnostics
        await session.commit()
    result = await call(compared_runs, "compare_runs", {"run_ids": [r.id for r in runs[:2]]})
    cv = next(section for section in result["sections"] if section["role"] == "training_cv")
    assert (cv["state"], cv["reason_code"]) == ("reevaluation_needed", "incomplete_evidence")
    assert cv["metric_values"] == {}


@pytest.mark.parametrize(
    "statuses", [({}, {}), ({"fit": "completed"}, {"fit": "skipped"}), ({"fit": "completed"}, {"fit": "completed"})]
)
async def test_setting_activity_requires_both_executions(compared_runs, statuses):
    sessions, _, runs, _ = compared_runs
    async with sessions() as session:
        for index, run in enumerate(runs[:2]):
            row = await session.get(type(run), run.id)
            row.params_snapshot = {"fit": {"scale": bool(index)}}
            row.node_statuses = {"loader": "completed", **statuses[index]}
            definition = {
                "schema_version": 1,
                "nodes": [
                    {"node_id": "loader", "node_type": "data.file_load"},
                    {"node_id": "fit", "node_type": "model.fitted_pls"},
                ],
                "edges": [{"from_node_id": "loader", "to_node_id": "fit", "from_output": "X", "to_input": "X"}],
            }
            row.evidence_completeness = retention.retain_run_outputs(
                row.user_id, {"__workflow__": {"definition": definition}}, {}
            )
        await session.commit()
    result = await call(compared_runs, "compare_runs", {"run_ids": [r.id for r in runs[:2]]})
    (change,) = result["setting_differences"]
    assert change["activity"] == ("effective" if all(s.get("fit") == "completed" for s in statuses) else "uncertain")


@pytest.mark.parametrize(
    "method, activity",
    [("leave_one_out", "inactive"), ("contiguous", "effective"), ("group", "effective")],
)
def test_fold_activity_follows_registered_calibration_design(method, activity):
    from spectra_sherpa.app.services.inspection_comparison import explain_changes
    from spectra_sherpa.app.services.inspection_settings import compare_recorded_settings, project_steps

    def snapshot(folds):
        nodes = [{"node_id": "cv", "node_type": "diagnostics.calibration_cv"}]
        recorded = {"cv": {"cv_method": method, "folds": folds}}
        return {"steps": project_steps(nodes, [], recorded, [])}

    a, b = snapshot(5), snapshot(10)
    changes, _ = explain_changes(a, b, compare_recorded_settings(a, b), {"cv"})
    assert [(change["setting"], change["activity"]) for change in changes] == [("folds", activity)]
