import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone

import numpy as np
import pytest

from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset
from spectra_sherpa.app.schemas.run_evidence import RunEvidence
from spectra_sherpa.app.services import run_output_retention as retention
from spectra_sherpa.app.services.serialization import serialize_result
from tests.run_evidence_cases import executed_cases, reference_matrix


@pytest.fixture(autouse=True)
def output_store(tmp_path, monkeypatch):
    monkeypatch.setattr(retention, "settings", replace(retention.settings, data_dir=tmp_path))


def test_exact_output_roundtrip_and_checksum():
    value = {"matrix": [[1.0, 2.0]], "labels": ["sample-a"], "units": "cm-1"}
    evidence = retention.retain_output(1, value)
    assert evidence.state == "exact"
    assert retention.read_output(1, evidence) == value
    path = retention._user_directory(1) / f"{evidence.sha256}.json"
    path.write_text("{}")
    with pytest.raises(ValueError, match="checksum"):
        retention.read_output(1, evidence)


def test_quota_cache_avoids_repeated_directory_walks(monkeypatch):
    from pathlib import Path

    retention.retain_output(1, {"value": 0})
    directory = retention._user_directory(1)
    original = Path.iterdir

    def forbid_walk(path):
        if path == directory:
            raise AssertionError("unchanged output directory was rescanned")
        return original(path)

    monkeypatch.setattr(Path, "iterdir", forbid_walk)
    for index in range(1, 100):
        retention.retain_output(1, {"value": index})


def test_retention_refuses_symlink_without_subtracting_its_target_size(tmp_path):
    value = {"value": 1}
    evidence = retention.retain_output(1, value)
    path = retention._user_directory(1) / f"{evidence.sha256}.json"
    path.unlink()
    outside = tmp_path / "outside.json"
    outside.write_text("outside")
    path.symlink_to(outside)
    with pytest.raises(ValueError, match="symlink"):
        retention.retain_output(1, value)
    assert outside.read_text() == "outside"


def test_quota_cache_recovers_after_interrupted_update(monkeypatch):
    monkeypatch.setattr(retention, "_directory_signature", lambda directory: [1, 2, 3, 4])
    retention.retain_output(1, {"value": 0})
    original = retention._save_storage_usage
    monkeypatch.setattr(retention, "_save_storage_usage", lambda *args: (_ for _ in ()).throw(OSError("crash")))
    with pytest.raises(OSError, match="crash"):
        retention.retain_output(1, {"value": "x" * 100})
    monkeypatch.setattr(retention, "_save_storage_usage", original)
    directory = retention._user_directory(1)
    with retention._storage_lock(directory):
        used, _ = retention._storage_usage(directory)
    expected = sum(path.stat().st_size for path in directory.iterdir() if path.is_file())
    assert used == expected
    monkeypatch.setattr(retention, "USER_BYTES_LIMIT", used)
    with pytest.raises(ValueError, match="user quota"):
        retention.retain_output(1, {"value": "new"})


def test_quota_cache_reconciles_after_cleanup_and_corruption():
    first = retention.retain_output(1, {"value": 1})
    retention.retain_output(1, {"value": 2})
    directory = retention._user_directory(1)
    old = directory / f"{first.sha256}.json"
    os.utime(old, (0, 0))
    assert retention.prune_unreferenced_outputs(1, set()) == 1
    (directory / ".quota" / "state.json").write_text("not json")
    retention.retain_output(1, {"value": 3})
    with retention._storage_lock(directory):
        used, _ = retention._storage_usage(directory)
    assert used == sum(path.stat().st_size for path in directory.iterdir() if path.is_file())


def test_budget_prioritizes_definition_and_selection_over_node_outputs(monkeypatch):
    monkeypatch.setattr(retention, "RUN_BYTES_LIMIT", 2500)
    results = {f"node-{i}": {"default": "x" * 600} for i in range(6)}
    results["__application__"] = {"input": "x" * 600, "selection": {"sample_indices": [1, 3]}}
    results["__workflow__"] = {"definition": {"schema_version": 1, "nodes": [], "edges": []}}
    evidence = RunEvidence.model_validate(retention.retain_run_outputs(1, results, {}))
    assert evidence.outputs["__workflow__"]["definition"].state == "exact"
    assert evidence.outputs["__application__"]["selection"].state == "exact"
    assert evidence.outputs["__application__"]["input"].state == "exact"
    assert evidence.outputs["node-5"]["default"].state != "exact"


def test_dictionary_default_and_private_port_omissions_are_explicit():
    from spectra_sherpa.app.services.dag.node_base import NodeResult

    result = NodeResult(outputs={"default": {"_sample_id": "A", "score": 3}, "_runtime": object()})
    evidence = RunEvidence.model_validate(retention.retain_run_outputs(1, {"node": result.outputs}, {}))
    ports = evidence.outputs["node"]
    assert set(ports) == {"default", "_runtime"}
    assert retention.read_output(1, ports["default"]) == {"_sample_id": "A", "score": 3}
    assert ports["_runtime"].state == "missing"
    assert "excluded by policy" in ports["_runtime"].reason
    assert ports["_runtime"].storage is None


def test_retained_publisher_counts_exclude_only_source_masked_rows():
    import numpy as np

    from spectra_sherpa.app.lib.axes import SampleAxis
    from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset
    from spectra_sherpa.app.lib.workflow_population import source_population_outputs
    from spectra_sherpa.app.services.dag.population_display import DISPLAY_KEY

    axis = SampleAxis(
        count=3, include_mask=[False, True, True], sample_table={"source_partition": ["val", "quarantine", "train"]}
    )
    source = source_population_outputs(SherpaDataset(np.ones((3, 4)), sample_axis=axis), node_id="load")
    source[DISPLAY_KEY] = {"outputs": {"default": source.pop("__source_population")}}
    evidence = RunEvidence.model_validate(retention.retain_run_outputs(1, {"load": source}, {}))
    reopened = retention.read_output(1, evidence.outputs["load"]["exclusions"])
    assert reopened["provider_exclusions"] == {"val": 1, "quarantine": 0}
    assert "provider_exclusions" not in source["exclusions"]


def test_display_population_is_retained_but_private_source_cannot_escape():
    from spectra_sherpa.app.lib.axes import SampleAxis
    from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset
    from spectra_sherpa.app.lib.workflow_population import source_population_outputs
    from spectra_sherpa.app.services.dag.population_display import DISPLAY_KEY

    dataset = SherpaDataset(np.arange(12, dtype=float).reshape(3, 4), sample_axis=SampleAxis(count=3))
    source = source_population_outputs(dataset, node_id="load")
    state = source["exclusions"]
    source = source_population_outputs(
        dataset,
        node_id="load",
        exclusions={"source_digest": state["source_digest"], "excluded_refs": [state["rows"][1]["observation_ref"]]},
    )
    full = source.pop("__source_population")
    companion = {
        "sources": {"load": {"workflow_excluded_count": 1}},
        "availability": "available",
        "outputs": {"default": full},
    }
    outputs = {**source, DISPLAY_KEY: companion, "__source_population": full, "_runtime": {"secret": 3}}
    inline = serialize_result(outputs)
    assert DISPLAY_KEY in inline
    assert "__source_population" not in inline and "_runtime" not in inline
    evidence = RunEvidence.model_validate(retention.retain_run_outputs(1, {"load": outputs}, {}))
    ports = evidence.outputs["load"]
    assert ports[DISPLAY_KEY].state == "exact"
    reopened = retention.read_output(1, ports[DISPLAY_KEY])
    assert reopened["outputs"]["default"]["y_axis"]["include_mask"] == [True, False, True]
    assert len(reopened["outputs"]["default"]["y_axis"]["workflow_observation_refs"]) == 3
    assert len(retention.read_output(1, ports["default"])["data"]) == 2
    assert ports["__source_population"].state == "missing"
    assert ports["_runtime"].state == "missing"


def test_unexpected_serialization_failure_does_not_destroy_run_evidence(monkeypatch):
    def fail_serialization(*_args, **_kwargs):
        raise RuntimeError("unexpected serializer failure")

    monkeypatch.setattr("spectra_sherpa.app.services.serialization.serialize_result", fail_serialization)
    evidence = RunEvidence.model_validate(retention.retain_run_outputs(1, {"node": {"default": [1]}}, {}))
    output = evidence.outputs["node"]["default"]
    assert output.state == "missing"
    assert output.reason == "Output could not be finalized in durable storage."


def test_output_survives_a_fresh_process():
    value = {"scores": [[1, 2]], "sample_labels": ["A"]}
    evidence = retention.retain_output(1, value)
    script = """
import json, sys
from dataclasses import replace
from pathlib import Path
from spectra_sherpa.app.services import run_output_retention as retention
from spectra_sherpa.app.schemas.run_evidence import OutputEvidence
retention.settings = replace(retention.settings, data_dir=Path(sys.argv[1]))
print(json.dumps(retention.read_output(1, OutputEvidence.model_validate_json(sys.argv[2]))))
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(retention.settings.data_dir), evidence.model_dump_json()],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert json.loads(result.stdout) == value


def test_failed_publication_removes_temporary_file(monkeypatch):
    def fail_replace(*args):
        raise OSError("publication interrupted")

    monkeypatch.setattr(retention.os, "replace", fail_replace)
    with pytest.raises(OSError, match="interrupted"):
        retention.retain_output(1, [1])
    directory = retention._user_directory(1)
    assert not list(directory.glob("*.json"))
    assert not list(directory.glob(".pending-*"))


def test_owner_namespace_is_not_interchangeable():
    evidence = retention.retain_output(1, {"secret": [1]})
    with pytest.raises(FileNotFoundError):
        retention.read_output(2, evidence)


def test_disabled_capture_preserves_previously_retained_evidence(monkeypatch):
    item = retention.retain_output(1, [1, 2])
    monkeypatch.setattr(retention, "settings", replace(retention.settings, run_output_retention_enabled=False))
    evidence = retention.retain_run_outputs(1, {"node": [3]}, {})
    assert evidence["qualification"] == "unverified"
    assert "disabled in configuration" in evidence["reason"]
    assert retention.read_output(1, item) == [1, 2]
    assert len(list(retention._user_directory(1).glob("*.json"))) == 1


def test_lower_capture_limit_does_not_reject_existing_output(monkeypatch):
    item = retention.retain_output(1, [1, 2])
    monkeypatch.setattr(retention, "OUTPUT_BYTES_LIMIT", 1)
    assert retention.read_output(1, item) == [1, 2]
    with pytest.raises(ValueError, match="configured"):
        retention.retain_output(1, [3])


def test_configuration_rejects_unqualified_limits(monkeypatch):
    from spectra_sherpa.app.core.config import _get_retention_limit

    for value in ("0", "-1", "8388609", "not-an-integer"):
        monkeypatch.setenv("RUN_OUTPUT_MAX_BYTES", value)
        with pytest.raises(ValueError):
            _get_retention_limit("RUN_OUTPUT_MAX_BYTES", 8388608)
    monkeypatch.setenv("RUN_OUTPUT_MAX_BYTES", "1048576")
    assert _get_retention_limit("RUN_OUTPUT_MAX_BYTES", 8388608) == 1048576


def test_previews_and_nonfinite_values_are_not_called_exact():
    assert retention.retain_output(1, {"data_truncated": True}).state == "reduced"
    evidence = retention.retain_output(1, [float("nan"), 1])
    assert evidence.state == "reduced"
    assert retention.read_output(1, evidence) == [None, 1]


def test_quota_and_materialization_limits_fail_before_publication(monkeypatch):
    with pytest.raises(ValueError, match="materialization"):
        retention.admit_retained_value(np.zeros(retention.settings.run_output_max_values + 1))
    monkeypatch.setattr(retention, "USER_BYTES_LIMIT", 10)
    with pytest.raises(ValueError, match="quota"):
        retention.retain_output(1, [1, 2])
    assert not list(retention._user_directory(1).glob("*.json"))


def test_concurrent_publication_obeys_shared_user_quota(monkeypatch):
    monkeypatch.setattr(retention, "USER_BYTES_LIMIT", 500)

    def publish(index):
        try:
            return retention.retain_output(1, {"index": index, "value": "x" * 100})
        except ValueError as exc:
            assert "quota" in str(exc)
            return None

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(publish, range(16)))
    admitted = [item for item in results if item is not None]
    assert 0 < len(admitted) < 16
    assert sum(item.byte_count for item in admitted) <= retention.USER_BYTES_LIMIT
    assert len(list(retention._user_directory(1).glob("*.json"))) == len(admitted)
    assert not list(retention._user_directory(1).glob(".pending-*"))
    for item in admitted:
        assert retention.read_output(1, item)["value"] == "x" * 100


def test_independent_processes_publish_under_one_user_quota(monkeypatch):
    """Exercise the native OS lock, not an in-process mutex or a mocked lock."""
    from spectra_sherpa.app.schemas.run_evidence import OutputEvidence

    monkeypatch.setattr(retention, "USER_BYTES_LIMIT", 500)
    script = """
import json, sys
from dataclasses import replace
from pathlib import Path
from spectra_sherpa.app.services import run_output_retention as retention
retention.settings = replace(retention.settings, data_dir=Path(sys.argv[1]))
retention.USER_BYTES_LIMIT = 500
print('ready', flush=True)
assert sys.stdin.readline().strip() == 'start'
admitted = []
for index in range(4):
    try:
        item = retention.retain_output(1, {'worker': int(sys.argv[2]), 'index': index, 'value': 'x' * 100})
    except ValueError as exc:
        assert 'quota' in str(exc), str(exc)
    else:
        admitted.append(item.model_dump())
print(json.dumps(admitted), flush=True)
"""
    processes = []
    ready_readers = ThreadPoolExecutor(max_workers=4)
    try:
        for index in range(4):
            processes.append(
                subprocess.Popen(
                    [sys.executable, "-c", script, str(retention.settings.data_dir), str(index)],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
            )
        # Release all initialized interpreters together; creation cannot warm
        # the first-use lock or serialize the publication workload.
        ready = [ready_readers.submit(process.stdout.readline) for process in processes]
        for result in ready:
            assert result.result(timeout=30).strip() == "ready"
        for process in processes:
            process.stdin.write("start\n")
            process.stdin.flush()
        admitted = []
        for process in processes:
            stdout, stderr = process.communicate(timeout=45)
            assert process.returncode == 0, stderr
            admitted.extend(OutputEvidence.model_validate(item) for item in json.loads(stdout))
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
        ready_readers.shutdown(wait=True)
        for process in processes:
            process.communicate(timeout=10)
    assert 0 < len(admitted) < 16
    assert sum(item.byte_count for item in admitted) <= retention.USER_BYTES_LIMIT
    directory = retention._user_directory(1)
    assert len(list(directory.glob("*.json"))) == len(admitted)
    assert not list(directory.glob(".pending-*"))
    for item in admitted:
        assert retention.read_output(1, item)["value"] == "x" * 100


def test_reclamation_keeps_referenced_and_recent_outputs():
    retained = retention.retain_output(1, [1])
    abandoned = retention.retain_output(1, [2])
    recent = retention.retain_output(1, [3])
    directory = retention._user_directory(1)
    for item in (retained, abandoned):
        os.utime(directory / f"{item.sha256}.json", (time.time() - 90000,) * 2)
    assert retention.prune_unreferenced_outputs(1, {retained.sha256}) == 1
    assert retention.read_output(1, retained) == [1]
    assert retention.read_output(1, recent) == [3]
    with pytest.raises(ValueError, match="24-hour"):
        retention.prune_unreferenced_outputs(1, set(), grace_seconds=0)


@pytest.mark.asyncio
async def test_all_six_executed_fixtures_roundtrip_per_output():
    cases = await executed_cases()
    evidence = RunEvidence.model_validate(retention.retain_run_outputs(1, cases, {}))
    assert evidence.qualification == "qualified"
    assert set(evidence.outputs) == set(cases)
    for case, ports in evidence.outputs.items():
        for port, item in ports.items():
            if port.startswith("_"):
                assert item.state == "missing"
                assert "excluded by policy" in item.reason
                assert item.storage is None
                continue
            assert item.state != "missing", (case, port, item.reason)
            actual = retention.read_output(1, item)
            expected = json.loads(json.dumps(serialize_result(cases[case][port], retain_full=True)))
            assert actual == expected, (case, port)


def test_full_projection_retains_matrix_and_sample_labels():
    dataset, _ = reference_matrix()
    value = serialize_result(dataset, retain_full=True)
    np.testing.assert_array_equal(value["data"], dataset.X)
    assert value["metadata"]["sample_labels"] == dataset.sample_axis.labels
    assert value["metadata"]["feature_names"] == dataset.feature_axis.labels
    assert value["metadata"]["api_serialization"]["mode"] == "full"


def test_retain_wide_scientific_matrix_exceeds_former_cell_and_byte_ceilings():
    dataset = SherpaDataset(np.random.default_rng(17).normal(size=(640, 1600)))
    evidence = RunEvidence.model_validate(retention.retain_run_outputs(1, {"source": dataset}, {}))
    output = evidence.outputs["source"]["default"]
    assert output.byte_count is not None and output.byte_count > 16 * 1024 * 1024
    np.testing.assert_array_equal(retention.read_output(1, output)["data"], dataset.X)


def test_configured_materialization_limit_is_shared_by_writer_and_dataset_projection(monkeypatch):
    from dataclasses import replace

    from spectra_sherpa.app.core import config

    dataset = SherpaDataset(np.arange(800, dtype=float).reshape(40, 20))
    small = replace(retention.settings, run_output_max_values=700)
    monkeypatch.setattr(retention, "settings", small)
    monkeypatch.setattr(config, "settings", small)
    with pytest.raises(ValueError, match="materialization"):
        serialize_result(dataset, retain_full=True)
    too_large = RunEvidence.model_validate(retention.retain_run_outputs(1, {"source": dataset}, {}))
    assert too_large.outputs["source"]["default"].state == "missing"

    larger = replace(small, run_output_max_values=10_000)
    monkeypatch.setattr(retention, "settings", larger)
    monkeypatch.setattr(config, "settings", larger)
    evidence = RunEvidence.model_validate(retention.retain_run_outputs(1, {"source": dataset}, {}))
    output = evidence.outputs["source"]["default"]
    assert output.state == "exact"
    np.testing.assert_array_equal(retention.read_output(1, output)["data"], dataset.X)


def test_nonfinite_dataset_wire_is_explicitly_reduced():
    dataset, _ = reference_matrix()
    dataset.X[0, 0] = np.nan
    evidence = RunEvidence.model_validate(retention.retain_run_outputs(1, {"source": dataset}, {}))
    item = evidence.outputs["source"]["default"]
    assert item.state == "reduced"
    assert retention.read_output(1, item)["data"][0][0] is None


def test_extra_metadata_is_admitted_before_wire_materialization():
    dataset, _ = reference_matrix()
    dataset.extra["oversized"] = "x" * retention.OUTPUT_BYTES_LIMIT
    with pytest.raises(ValueError, match="materialization"):
        serialize_result(dataset, retain_full=True)


@pytest.mark.asyncio
async def test_metadata_and_independent_retrieval_are_project_authorized(test_session, test_user):
    from fastapi import HTTPException

    from spectra_sherpa.app.api.v1.routes.runs import get_retained_run_output, inspect_run_evidence
    from spectra_sherpa.app.models.execution_run import ExecutionRun
    from spectra_sherpa.app.models.project import Project

    project = Project(user_id=test_user.id, name="Retention")
    test_session.add(project)
    await test_session.flush()
    from spectra_sherpa.app.lib.axes import SampleAxis
    from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset

    frozen_input = SherpaDataset(
        np.array([[1, 2], [3, 4]]),
        sample_axis=SampleAxis(
            sample_table={"specimen_id": ["corn-001", "corn-002"], "sample_id": ["mp5-001", "mp5-002"]}
        ),
    )
    evidence = retention.retain_run_outputs(
        test_user.id, {"center": {"default": [[1, 2], [3, 4]]}, "__application__": {"input": frozen_input}}, {}
    )
    row = ExecutionRun(
        user_id=test_user.id,
        project_id=project.id,
        name="Retained",
        status="completed",
        params_snapshot={"fit": {"n_components": 2, "scale": False, "random_state": 17}},
        results_summary={},
        evidence_completeness=evidence,
        executed_at=datetime.now(timezone.utc),
    )
    test_session.add(row)
    await test_session.commit()
    metadata = await inspect_run_evidence(row.id, project_id=project.id, session=test_session, current_user=test_user)
    assert metadata["params_snapshot"] == {"fit": {"n_components": 2, "scale": False, "random_state": 17}}
    assert "results_summary" not in metadata["run"]
    assert metadata["evidence"]["outputs"]["center"]["default"]["state"] == "exact"
    output = await get_retained_run_output(
        row.id, "center", "default", project_id=project.id, session=test_session, current_user=test_user
    )
    assert output["value"] == [[1, 2], [3, 4]]
    identity = await get_retained_run_output(
        row.id,
        "__application__",
        "input",
        project_id=project.id,
        projection="application_identity",
        session=test_session,
        current_user=test_user,
    )
    assert identity["application_identity"] == {
        "n_samples": 2,
        "specimen_ids": ["corn-001", "corn-002"],
        "sample_ids": ["mp5-001", "mp5-002"],
    }

    with pytest.raises(HTTPException) as denied:
        await get_retained_run_output(
            row.id, "center", "default", project_id=project.id + 1, session=test_session, current_user=test_user
        )
    assert denied.value.status_code == 404

    path = retention._user_directory(test_user.id) / f"{evidence['outputs']['center']['default']['sha256']}.json"
    path.write_text("corrupt")
    with pytest.raises(HTTPException) as corrupt:
        await get_retained_run_output(
            row.id, "center", "default", project_id=project.id, session=test_session, current_user=test_user
        )
    assert corrupt.value.status_code == 409
    path.unlink()
    with pytest.raises(HTTPException) as missing:
        await get_retained_run_output(
            row.id, "center", "default", project_id=project.id, session=test_session, current_user=test_user
        )
    assert missing.value.status_code == 410

    row.evidence_completeness = {"schema_version": 999}
    await test_session.commit()
    with pytest.raises(HTTPException) as invalid:
        await inspect_run_evidence(row.id, project_id=project.id, session=test_session, current_user=test_user)
    assert invalid.value.status_code == 409

    row.evidence_completeness = evidence
    row.notes = "x" * retention.DETAIL_METADATA_BUDGET_BYTES
    await test_session.commit()
    with pytest.raises(HTTPException) as oversized:
        await inspect_run_evidence(row.id, project_id=project.id, session=test_session, current_user=test_user)
    assert oversized.value.status_code == 413


@pytest.mark.asyncio
async def test_inspect_serializes_retained_evaluation_and_application_lineage(
    auth_client, test_session, test_user, monkeypatch
):
    from spectra_sherpa.app.models.execution_run import ExecutionRun
    from spectra_sherpa.app.models.model_artifact import ModelArtifact
    from spectra_sherpa.app.models.project import Project
    from spectra_sherpa.app.services import run_lineage

    project = Project(user_id=test_user.id, name="Corn lineage")
    test_session.add(project)
    await test_session.flush()
    run_fields = {
        "user_id": test_user.id,
        "project_id": project.id,
        "status": "completed",
        "executed_at": datetime.now(timezone.utc),
        "params_snapshot": {},
        "results_summary": {},
    }
    development = ExecutionRun(name="Development", run_kind="training", **run_fields)
    evaluation = ExecutionRun(name="Held-out", run_kind="training", **run_fields)
    test_session.add_all([development, evaluation])
    await test_session.flush()
    artifact = ModelArtifact(
        artifact_uid="corn-m5-model",
        user_id=test_user.id,
        project_id=project.id,
        source_run_id=evaluation.id,
        node_id="fit",
        model_type="pls",
        name="Corn M5 model",
        artifact_dir="corn-m5-model",
        integrity_hash="a" * 64,
        n_features=2,
    )
    application = ExecutionRun(
        name="MP5 predictions",
        run_kind="batch_inference",
        succeeded_artifact_uids=[artifact.artifact_uid],
        **run_fields,
    )
    test_session.add_all([artifact, application])
    await test_session.commit()

    async def hosted_links(_session, actor_id, project_id, run_ids):
        assert (actor_id, project_id) == (test_user.id, project.id)
        if evaluation.id in run_ids:
            return [(development.id, evaluation.id)]
        return []

    monkeypatch.setattr(run_lineage, "_hosted_links", hosted_links)
    for run, expected in (
        (evaluation, {"development_run_id": development.id, "is_held_out_evaluation": True}),
        (application, {"application_of_run_id": evaluation.id}),
    ):
        response = await auth_client.get(f"/api/v1/runs/{run.id}/evidence", params={"project_id": project.id})
        assert response.status_code == 200, response.text
        assert response.json()["lineage"] == {
            "development_run_id": None,
            "held_out_run_ids": [],
            "application_of_run_id": None,
            "is_held_out_evaluation": False,
            **expected,
        }


@pytest.mark.asyncio
async def test_historical_results_are_explicitly_unverified(test_session, test_user):
    from spectra_sherpa.app.api.v1.routes.runs import inspect_run_evidence
    from spectra_sherpa.app.models.execution_run import ExecutionRun

    row = ExecutionRun(
        user_id=test_user.id,
        name="Historical",
        status="completed",
        params_snapshot={},
        results_summary={"pca": {"scores": [[1, 2]]}},
        evidence_completeness=None,
        executed_at=datetime.now(timezone.utc),
    )
    test_session.add(row)
    await test_session.commit()
    metadata = await inspect_run_evidence(row.id, project_id=None, session=test_session, current_user=test_user)
    assert metadata["lineage"] is None
    assert metadata["evidence"]["qualification"] == "unverified"
    assert metadata["evidence"]["outputs"]["pca"]["scores"]["state"] == "unverified"


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["completed", "partial", "error"])
async def test_run_finalization_retains_raw_outputs_and_diagnostics(test_session, test_user, status):
    from spectra_sherpa.app.api.v1.routes.runs import get_retained_run_output
    from spectra_sherpa.app.api.v1.routes.workflows._helpers import _auto_persist_run
    from spectra_sherpa.app.models.project import Project
    from spectra_sherpa.app.models.workflow import Workflow

    project = Project(user_id=test_user.id, name="Finalization")
    test_session.add(project)
    await test_session.flush()
    workflow = Workflow(user_id=test_user.id, project_id=project.id, name="Retained results")
    test_session.add(workflow)
    await test_session.commit()
    run_id = await _auto_persist_run(
        test_session,
        workflow_id=workflow.id,
        user_id=test_user.id,
        project_id=project.id,
        wf_version_id=None,
        serialized_results={"node": {"scores": [[1]]}},
        diagnostics_serialized={},
        node_statuses={"node": "completed"},
        final_status=status,
        error_msg="Later node failed" if status != "completed" else None,
        integrity_hash=None,
        produced_artifact_uids=[],
        raw_outputs_for_retention={"node": {"scores": np.array([[1, 2], [3, 4]])}},
        diagnostics_for_retention={"node": {"sample_labels": ["A", "B"]}},
        definition_for_retention={
            "schema_version": 1,
            "name": "Retained results",
            "nodes": [{"node_id": "node", "node_type": "model.pca", "parameters": {"n_components": 2}}],
            "edges": [],
        },
    )
    assert run_id is not None
    workflow.name = "Edited after execution"
    await test_session.commit()
    test_session.expire_all()
    await test_session.refresh(project)
    await test_session.refresh(test_user)
    output = await get_retained_run_output(
        run_id, "node", "scores", project_id=project.id, session=test_session, current_user=test_user
    )
    assert output["value"] == [[1, 2], [3, 4]]
    diagnostic = await get_retained_run_output(
        run_id, "__diagnostics__", "node", project_id=project.id, session=test_session, current_user=test_user
    )
    assert diagnostic["value"]["sample_labels"] == ["A", "B"]
    definition = await get_retained_run_output(
        run_id, "__workflow__", "definition", project_id=project.id, session=test_session, current_user=test_user
    )
    assert definition["value"]["name"] == "Retained results"
    assert definition["value"]["nodes"][0]["parameters"] == {"n_components": 2}


@pytest.mark.asyncio
async def test_run_finalization_marks_budget_omission_as_partial(
    test_session, test_user, monkeypatch: pytest.MonkeyPatch
):
    from sqlalchemy import select

    from spectra_sherpa.app.api.v1.routes.workflows._helpers import _auto_persist_run
    from spectra_sherpa.app.models.execution_run import ExecutionRun
    from spectra_sherpa.app.models.project import Project
    from spectra_sherpa.app.models.workflow import Workflow
    from spectra_sherpa.app.schemas.run_evidence import OutputEvidence

    project = Project(user_id=test_user.id, name="Retention warning")
    test_session.add(project)
    await test_session.flush()
    workflow = Workflow(user_id=test_user.id, project_id=project.id, name="Retention warning")
    test_session.add(workflow)
    await test_session.commit()

    missing = RunEvidence(
        qualification="unverified",
        reason="Some outputs were not retained.",
        outputs={
            "node": {
                "scores": OutputEvidence(
                    state="missing", reason="Output exceeds the retained materialization budget", role="scores"
                )
            }
        },
    ).model_dump()
    monkeypatch.setattr(retention, "retain_run_outputs", lambda *args, **kwargs: missing)
    feedback: dict[str, str] = {}
    run_id = await _auto_persist_run(
        test_session,
        workflow_id=workflow.id,
        user_id=test_user.id,
        project_id=project.id,
        wf_version_id=None,
        serialized_results={"node": {"scores": [[1]]}},
        diagnostics_serialized={"_run_summary": {}},
        node_statuses={"node": "completed"},
        final_status="completed",
        error_msg=None,
        integrity_hash=None,
        produced_artifact_uids=[],
        raw_outputs_for_retention={"node": {"scores": [[1]]}},
        diagnostics_for_retention={},
        retention_feedback=feedback,
    )

    assert run_id is not None
    assert "retained materialization budget" in feedback["warning"]
    row = (await test_session.execute(select(ExecutionRun).where(ExecutionRun.id == run_id))).scalar_one()
    assert row.status == "partial"
    assert "retained materialization budget" in (row.error or "")
    assert row.source_metadata["retention_warning"] == feedback["warning"]
    assert row.diagnostics["_run_summary"]["retention_warning"] == feedback["warning"]


@pytest.mark.parametrize("nonfinite", [False, True])
def test_typed_outlier_evaluation_is_retained_and_nonfinite_is_reduced(nonfinite):
    from spectra_sherpa.app.lib.sherpa_dataset import EvaluationResult

    evaluation = EvaluationResult(
        evaluation_id="pca-outliers",
        model_type="pca",
        n_components=2,
        hotelling_t2=[1.0, float("nan") if nonfinite else 2.0],
        q_residuals=[0.1, 0.2],
        outlier_indices=[1],
        t2_limit=1.5,
        q_limit=0.15,
    )
    evidence = RunEvidence.model_validate(retention.retain_run_outputs(1, {"outliers": {"evaluation": evaluation}}, {}))
    item = evidence.outputs["outliers"]["evaluation"]
    assert item.state == ("reduced" if nonfinite else "exact")
    restored = retention.read_output(1, item)
    expected = evaluation.model_dump(mode="json")
    if nonfinite:
        expected["hotelling_t2"][1] = None
    assert restored == expected


def test_ascii_artifact_is_charged_by_encoded_size_not_six_times_its_length(monkeypatch):
    monkeypatch.setattr(retention, "OUTPUT_BYTES_LIMIT", 16 * 1024 * 1024)
    text = "sample,value\n" + "sample,1.23456789\n" * 200_000
    assert len(text) * 6 > retention.OUTPUT_BYTES_LIMIT
    evidence = retention.retain_output(1, {"csv": text})
    assert evidence.state == "exact"
    assert retention.read_output(1, evidence)["csv"] == text


def test_string_budget_still_accounts_for_json_escape_expansion():
    from spectra_sherpa.app.services.dag.serialize import admit_retained_value

    admit_retained_value("a" * 90, max_bytes=100)
    with pytest.raises(ValueError, match="materialization"):
        admit_retained_value("\x00" * 20, max_bytes=100)
    with pytest.raises(ValueError, match="materialization"):
        admit_retained_value("a" * 101, max_bytes=100)


def test_supplied_synthetic_pca_state_retains_complete_diagnostic_evidence():
    from spectra_sherpa.app.lib.synthetic_references import load_synthetic_reference_as_sherpa
    from spectra_sherpa.app.services.dag.nodes.modeling.pca_nodes import execute_pca_node

    dataset = load_synthetic_reference_as_sherpa("Synthetic_atmospheric-6")
    result = execute_pca_node(
        dataset,
        node_id="pca",
        parameters={
            "n_components": "6",
            "standardized": True,
            "scaled": False,
        },
    )
    evidence = RunEvidence.model_validate(retention.retain_run_outputs(1, {"pca": result.outputs}, {}))
    retained = evidence.outputs["pca"]["diagnostic_state"]
    assert retained.state == "exact", retained.reason
    assert retained.byte_count > 8 * 1024 * 1024
    reopened = retention.read_output(1, retained)
    assert reopened["T2"] == result.outputs["diagnostic_state"]["T2"]
    assert reopened["Q"] == result.outputs["diagnostic_state"]["Q"]
    assert np.array_equal(reopened["_internal"]["input_data"]["data"], dataset.X)


def test_full_resolution_supplied_spectral_overlay_retains_all_coordinates():
    axis = np.linspace(600, 3300, 5401).tolist()
    intensity = np.sin(np.asarray(axis)).tolist()
    plot = {"data": [{"type": "scatter", "x": axis, "y": intensity, "name": f"Spectrum {i + 1}"} for i in range(50)]}
    retained = retention.retain_output(1, plot)
    assert retained.state == "exact"
    assert retention.read_output(1, retained) == plot


def test_usage_snapshot_matches_enforcement_and_deduplicates(monkeypatch):
    # Historical Windows stores may retain a one-byte lock file. Whatever
    # physical overhead exists is counted by reporting and enforcement alike.
    empty_usage = retention.retained_results_usage(1)["usedBytes"]
    first = retention.retain_output(1, {"value": [1, 2, 3]})
    retention.retain_output(1, {"value": [1, 2, 3]})
    usage = retention.retained_results_usage(1)
    assert usage["usedBytes"] == empty_usage + first.byte_count
    assert usage["remainingBytes"] == retention.USER_BYTES_LIMIT - usage["usedBytes"]
    assert retention.retained_results_usage(2)["usedBytes"] == empty_usage
    monkeypatch.setattr(retention, "USER_BYTES_LIMIT", usage["usedBytes"])
    assert retention.retained_results_usage(1)["remainingBytes"] == 0
    with pytest.raises(ValueError, match="My Profile → Usage"):
        retention.retain_output(1, {"different": "result"})
    assert retention.read_output(1, first) == {"value": [1, 2, 3]}


def test_quota_warning_is_actionable_without_internal_output_list():
    from spectra_sherpa.app.api.v1.routes.workflows._helpers import _retention_warning

    reason = "Retained-results user quota cannot fit this output (512 MiB used). Open My Profile → Usage."
    warning = _retention_warning(
        {
            "outputs": {
                "model_1": {
                    port: {"state": "missing", "reason": reason} for port in ("default", "X_scores", "X_loadings")
                },
                "private": {
                    "x": {"state": "missing", "reason": "Not retained: private runtime output excluded by policy."}
                },
            }
        }
    )
    assert "3 results could not be saved" in warning
    assert warning.count(reason) == 1
    assert "model_1" not in warning


def test_account_capacity_can_increase_without_relaxing_output_budgets(monkeypatch):
    from spectra_sherpa.app.core.config import _get_retention_limit

    mib = 1024 * 1024
    monkeypatch.delenv("RUN_OUTPUT_USER_MAX_BYTES", raising=False)
    assert _get_retention_limit("RUN_OUTPUT_USER_MAX_BYTES", 1024 * mib, default=512 * mib) == 512 * mib
    monkeypatch.setenv("RUN_OUTPUT_USER_MAX_BYTES", str(1024 * mib))
    assert _get_retention_limit("RUN_OUTPUT_USER_MAX_BYTES", 1024 * mib, default=512 * mib) == 1024 * mib
    monkeypatch.setenv("RUN_OUTPUT_USER_MAX_BYTES", str(1024 * mib + 1))
    with pytest.raises(ValueError, match="qualified maximum"):
        _get_retention_limit("RUN_OUTPUT_USER_MAX_BYTES", 1024 * mib, default=512 * mib)
    monkeypatch.setattr(retention, "USER_BYTES_LIMIT", 1024 * mib)
    for user, size in ((1, 600 * mib), (2, 1024 * mib)):
        # Sparse fixtures exercise logical byte accounting without allocating
        # a GiB of test data. Normal published files remain immutable.
        with (retention._user_directory(user) / "existing.json").open("wb") as stream:
            stream.truncate(size)
    existing_usage = retention.retained_results_usage(1)["usedBytes"]
    assert 600 * mib <= existing_usage <= 600 * mib + 1
    saved = retention.retain_output(1, {"value": 42})
    assert retention.read_output(1, saved) == {"value": 42}
    assert retention.retained_results_usage(1)["usedBytes"] == existing_usage + saved.byte_count
    with pytest.raises(ValueError, match="user quota"):
        retention.retain_output(2, {"value": 42})
    assert retention.OUTPUT_BYTES_LIMIT == 32 * mib
    assert retention.RUN_BYTES_LIMIT == 96 * mib
