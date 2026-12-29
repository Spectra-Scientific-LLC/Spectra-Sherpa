"""Exercise the actual project CSV path, saved selections and published folds."""

import csv
from unittest.mock import AsyncMock

import numpy as np
import pytest

from spectra_sherpa.app.api.v1.routes.datasets import _complete_collection_sample_table
from spectra_sherpa.app.lib.dataset_compatibility import analysis_profile_from_dataset
from spectra_sherpa.app.lib.dataset_view_receipts import (
    LoadedProjectDataset,
    materialize_selection_receipt,
    receipt_sha256,
    selection_receipt,
    verify_selection_receipt,
)
from spectra_sherpa.app.lib.target_authority import issue_target_authority
from spectra_sherpa.app.services.dag.nodes.data.loaders import ExperimentDatasetReader
from spectra_sherpa.app.services.dag.nodes.data.sample_preparation import attach_selected_target_dataset
from spectra_sherpa.app.services.dag.nodes.data.split_planner import bind_split_groups
from spectra_sherpa.app.services.dag.nodes.modeling.calibration_cv_node import calibration_cv
from spectra_sherpa.app.services.dag.supervision_binding import admit_attached_sample_table_supervision
from spectra_sherpa.core.execution_runtime import ResolvedExperimentCollection, ResolvedExperimentFile
from spectra_sherpa.core.recorded_columns import recorded_columns


async def _load(path):
    resolver = AsyncMock()
    resolver.resolve_experiment_collection.return_value = ResolvedExperimentCollection(
        7, "Study", (ResolvedExperimentFile(str(path), path.name, "", file_id=9, size_bytes=path.stat().st_size),)
    )
    reader = ExperimentDatasetReader("input", {"dataset_id": 7}, source_resolver=resolver)
    data = (await reader.execute())["default"]
    source = data.meta["source_collection"]
    return LoadedProjectDataset(
        data,
        7,
        "Study",
        2,
        [9],
        "raw",
        None,
        source["manifest_digest"],
        scientific_collection_sha256=source["scientific_collection_sha256"],
    )


@pytest.fixture
def spectra(tmp_path):
    path = tmp_path / "study.csv"
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["sample_id", "specimen_id", "batch", "fold", "moisture", *range(1100, 1180, 4)])
        for i in range(60):
            writer.writerow(
                [
                    f"R{i:02}",
                    f"S{i // 3:02}",
                    "A" if i < 30 else "B",
                    i % 5,
                    10.5 + i // 3,
                    *((i * j + j * j) % 19 for j in range(20)),
                ]
            )
    return path


@pytest.mark.asyncio
async def test_property_groups_and_saved_selection(spectra):
    loaded = await _load(spectra)
    data = loaded.dataset
    authority = issue_target_authority(data, column="moisture", target_type="continuous")
    before = data.scientific_projection()
    receipt = selection_receipt(loaded, selected_file_ids=[9], target_authority=authority)
    # Captured on unmodified 0.7.9 before adding the property projection.
    assert receipt_sha256(receipt) == "89a3e25ca0d7e7c31aa2e442d5a5133ab506ca6b0b2062f44ee23d3757c80cb4"
    profile = analysis_profile_from_dataset(data)
    assert profile["target_fields"] == ["moisture"]
    assert profile["group_fields"] == ["specimen_id", "batch", "fold"]
    table = _complete_collection_sample_table(data)
    assert table["sample_table"] == recorded_columns(data)
    assert table["columns"] == ["sample_id", "specimen_id", "batch", "fold", "moisture"]
    assert not table.get("response_projection_warnings")
    verify_selection_receipt(await _load(spectra), receipt)
    for group in ("specimen_id", "fold"):
        grouped = selection_receipt(loaded, selected_file_ids=[9], target_authority=authority, group_column=group)
        selected = materialize_selection_receipt(await _load(spectra), grouped).dataset
        bound = admit_attached_sample_table_supervision(selected)
        assert recorded_columns(selected) == table["sample_table"]
        np.testing.assert_array_equal(bound.groups, data.get_extra("properties")[group])
        np.testing.assert_array_equal(bind_split_groups(selected), bound.groups)
        np.testing.assert_array_equal(selected.target, 10.5 + np.arange(60) // 3)
    result = await calibration_cv(selected, cv_method="published", group_column="fold", folds=5, max_components=2)
    np.testing.assert_array_equal(result["held_out_fold"], 1 + np.arange(60) % 5)
    ungrouped = attach_selected_target_dataset(
        selected, target_column="moisture", target_type="continuous", target_authority=authority, node_id="unbind"
    )
    assert bind_split_groups(ungrouped) is None
    np.testing.assert_array_equal(bind_split_groups(selected), np.arange(60) % 5)
    assert data.scientific_projection() == before
    assert set(data.sample_axis.sample_table) == {"sample_id"}


@pytest.mark.asyncio
async def test_recorded_columns_stay_aligned_and_detached(spectra):
    data = (await _load(spectra)).dataset
    before = recorded_columns(data)
    before["batch"][1] = "changed"
    before["sample_id"][1] = "changed"
    assert recorded_columns(data)["sample_id"][1] == "R01"
    assert recorded_columns(data)["batch"][1] == "A"
    selected = data[np.array([56, 3, 15])]
    assert recorded_columns(selected)["fold"] == [1, 3, 0]
    assert recorded_columns(selected)["batch"] == ["B", "A", "A"]
    axis = selected.sample_axis
    axis.sample_table["batch"] = ["table"] * 3
    selected.sample_axis = axis
    properties = selected.get_extra("properties")
    properties.update({"short": [4], "invalid": [[0]] * 60, "scalar": "x" * 60})
    assert set(recorded_columns(selected)) == {"sample_id", "specimen_id", "batch", "fold", "moisture"}
    assert recorded_columns(selected)["batch"] == ["table"] * 3
    axis.sample_table["sample_id"][0] = "replaced"
    selected.sample_axis = axis
    assert set(recorded_columns(selected)) == {"sample_id", "batch"}


@pytest.mark.asyncio
async def test_reject_missing_groups_and_conflicting_response(spectra):
    loaded = await _load(spectra)
    data = loaded.dataset
    authority = issue_target_authority(data, column="moisture", target_type="continuous")
    properties = data.get_extra("properties")
    properties["fold"][1] = None
    with pytest.raises(ValueError, match="missing values"):
        selection_receipt(loaded, selected_file_ids=[9], target_authority=authority, group_column="fold")
    properties["moisture"][0] = 123.0
    with pytest.raises(ValueError, match="differs from the recorded property"):
        selection_receipt(loaded, selected_file_ids=[9], target_authority=authority, group_column="specimen_id")


def test_recorded_columns_have_exact_inert_readers():
    from spectra_sherpa.app.services.dag.node_base import node_registry
    from spectra_sherpa.core.contract_compatibility import (
        _RECORDED_COLUMN_READERS,
        _SOURCE_HOLDOUT_CONSUMERS,
        _recorded_column_inspection_reader,
        _sst_and_merge_inspection_reader,
        _wafer_identity_inspection_reader,
        previous_board_inspection_reader,
        stateless_application_predecessor_is_compatible,
    )

    for operation, (current, previous) in _RECORDED_COLUMN_READERS.items():
        live = _sst_and_merge_inspection_reader(
            _wafer_identity_inspection_reader(node_registry.get_metadata(operation).resolved_execution_contract())
        )
        assert live.digest == current
        prior = _recorded_column_inspection_reader(live)
        assert prior.digest == previous
        assert _recorded_column_inspection_reader(prior) is prior
        assert previous_board_inspection_reader(live).digest == previous_board_inspection_reader(prior).digest
        assert not stateless_application_predecessor_is_compatible(operation, current, previous)
        assert not stateless_application_predecessor_is_compatible(operation, previous, current)
        for predecessor in (*_SOURCE_HOLDOUT_CONSUMERS.get(operation, ()), "f" * 64):
            assert stateless_application_predecessor_is_compatible(
                operation, predecessor, current
            ) == stateless_application_predecessor_is_compatible(operation, predecessor, previous)


@pytest.mark.asyncio
async def test_existing_native_response_and_table_remain_authoritative(spectra):
    data = (await _load(spectra)).dataset
    axis = data.sample_axis
    axis.sample_table["batch"] = ["X", "Y"] * 30
    data.sample_axis = axis
    data.target = np.asarray(data.get_extra("properties")["moisture"])
    data.target_context = data.target_context.model_copy(update={"target_names": ["moisture"]})
    authority = issue_target_authority(data, column="moisture", target_type="continuous")
    selected = attach_selected_target_dataset(
        data,
        target_column="moisture",
        target_type="continuous",
        target_authority=authority,
        group_column="batch",
        node_id="select",
    )
    assert selected.sample_axis.sample_table == {
        **axis.sample_table,
        "specimen_id": data.get_extra("properties")["specimen_id"],
    }
    np.testing.assert_array_equal(bind_split_groups(selected), ["X", "Y"] * 30)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "group, refusal", [("fold", "divided_specimen"), ("", "groups_required"), ("specimen_id", None)]
)
async def test_independent_study_preserves_specimen_id(spectra, group, refusal):
    from spectra_sherpa.app.services.dag.nodes.data.split_planner import require_independent_classification_groups
    from spectra_sherpa.app.services.dag.study_validation import require_independent_study
    from spectra_sherpa.app.services.starter_validation import starter_independence_violations

    loaded = await _load(spectra)
    authority = issue_target_authority(loaded.dataset, column="moisture", target_type="continuous")
    receipt = selection_receipt(loaded, selected_file_ids=[9], target_authority=authority, group_column=group)
    selected = materialize_selection_receipt(loaded, receipt).dataset
    groups = bind_split_groups(selected)
    table = selected.sample_axis.sample_table
    assert table["specimen_id"] == [f"S{i // 3:02}" for i in range(60)]
    assert set(loaded.dataset.sample_axis.sample_table) == {"sample_id"}
    violations = starter_independence_violations(
        table, n_samples=60, target_type="continuous", target_names=["moisture"], groups=groups
    )
    if refusal is None:
        assert not violations
        require_independent_study(selected, groups)
        require_independent_classification_groups(selected, groups, selected.target_context)
    else:
        assert violations[0].code == refusal
        with pytest.raises(ValueError, match="specimen_id"):
            require_independent_study(selected, groups)
        with pytest.raises(ValueError, match="specimen_id"):
            require_independent_classification_groups(selected, groups, selected.target_context)
    with pytest.raises(ValueError, match="divides repeated specimen_id"):
        require_independent_study(selected, table["specimen_id"], published_folds=np.arange(60) % 5)


@pytest.mark.asyncio
async def test_starter_checks_recorded_identities_before_target_attachment(spectra):
    from types import SimpleNamespace

    from fastapi import HTTPException

    from spectra_sherpa.app.api.v1.routes.workflow_templates import _require_independent_classification_group

    source = (await _load(spectra)).dataset
    profile = analysis_profile_from_dataset(source)
    binding = SimpleNamespace(target_type="continuous", selected_target="moisture", group_column="fold")
    with pytest.raises(HTTPException, match="divides repeated specimen_id") as refused:
        _require_independent_classification_group(source, binding, profile)
    assert refused.value.status_code == 409
    binding.group_column = "specimen_id"
    _require_independent_classification_group(source, binding, profile)
