"""Only bounded metrics from the matching retained scientific node may leave Workbench."""

from types import SimpleNamespace

import pytest

from spectra_sherpa.app.services.retained_study_metrics import retained_study_metrics
from spectra_sherpa.app.services.run_output_retention import retain_run_outputs


def panel():
    from spectra_sherpa.app.services.dag.nodes.modeling.group_normalized_rmsep_node import normalized_rmsep

    def dataset(role, labs, levels, targets):
        count = len(labs)
        table = dict(
            sample_id=[f"{role}-{i}" for i in range(count)],
            laboratory=labs,
            source_sample=levels,
            source_partition=[role] * count,
        )
        return dict(type="SherpaDataset", n_samples=count, y_axis={"sample_table": table}, target=targets)

    labs = list("ABCDE")
    test = dataset(
        "test",
        [lab for lab in labs for _ in range(15)],
        [f"X{i}" for i in range(1, 6) for _ in range(3)] * 5,
        [0.0] * 75,
    )
    train = dataset("train", [lab for lab in labs for _ in range(2)], ["C1", "C2"] * 5, [0.0, 1.0] * 5)
    table = test["y_axis"]["sample_table"]
    fits = dict(
        group_column="laboratory",
        application_sample_ids=table["sample_id"].copy(),
        groups={lab: dict(calibration_range=[0.0, 1.0], n_application=15, n_calibration=2) for lab in labs},
    )
    pred = [[0.0] for _ in range(75)]
    pred[-3:] = [[1.0]] * 3
    context = SimpleNamespace(n_samples=75, sample_axis=SimpleNamespace(sample_table=table), target=test["target"])
    raw = normalized_rmsep(pred, context, fits, replicates=3)
    raw["other"] = "private"
    outputs = {
        "test": {"default": raw},
        "model": {"default": pred, "group_models": fits},
        "train": {"default": train},
        "rows": {"default": test},
    }
    edges = [
        dict(from_node_id=src, from_output=port, to_node_id=dest, to_input=name)
        for src, port, dest, name in (
            ("model", "default", "test", "default"),
            ("model", "group_models", "test", "fits"),
            ("rows", "default", "test", "application"),
            ("rows", "default", "model", "default"),
            ("train", "default", "model", "calibration"),
        )
    ]
    definition = {
        "nodes": [
            {"node_id": "test", "node_type": "diagnostics.group_normalized_rmsep", "parameters": {"replicates": 3}},
            {"node_id": "model", "node_type": "model.group_calibration"},
            {"node_id": "train", "node_type": "data.filter_samples"},
            {"node_id": "rows", "node_type": "data.filter_samples"},
        ],
        "edges": edges,
    }
    return outputs, definition


def retained(outputs):
    return SimpleNamespace(user_id=1, status="completed", evidence_completeness=retain_run_outputs(1, outputs, {}))


def test_retained_metric_projection_is_closed_and_requires_completion():
    outputs, definition = panel()
    run = retained(outputs)
    facts = retained_study_metrics(run, definition)
    assert facts == [
        {
            "node_id": "test",
            "metric": "Normalized RMSEP (%)",
            "target": None,
            "value": 20.0,
            "units": "%",
            "population": "laboratory-level cells",
            "count": 25,
        }
    ]
    assert retained_study_metrics(run, None) == []
    run.status = "partial"
    assert retained_study_metrics(run, definition) == []


@pytest.mark.parametrize("malformed", [None, True, "1.2", -1])
def test_malformed_sample_count_withholds_cv(malformed):
    raw = {"selected": {"rmsecv": 1.2, "q2": 0.9}, "n_samples": malformed}
    run = SimpleNamespace(
        user_id=1, status="completed", evidence_completeness=retain_run_outputs(1, {"cv": {"default": raw}}, {})
    )
    definition = {"nodes": [{"node_id": "cv", "node_type": "diagnostics.calibration_cv"}]}
    assert retained_study_metrics(run, definition) == []


@pytest.mark.parametrize(
    "issue",
    [
        "duplicate",
        "wrong_total",
        "duplicate_replicate",
        "wrong_count",
        "missing_predictions",
        "prediction",
        "range",
        "replicates",
        "overlap",
        "ids",
        "edge",
        "missing_fit",
        "wrong_role",
        "changed_target",
    ],
)
def test_adenine_withholds_inconsistent_retained_panel(issue):
    outputs, definition = panel()
    data = outputs["test"]["default"]
    rows = outputs["rows"]["default"]["y_axis"]["sample_table"]
    if issue == "duplicate":
        data["cells"][0] = data["cells"][1]
    elif issue == "duplicate_replicate":
        rows.update(source_batch=["1"] * 75, source_replica=["a"] * 75)
    elif issue == "wrong_count":
        outputs["model"]["group_models"]["groups"]["B"]["n_application"] = 14
    elif issue == "wrong_total":
        data["normalized_rmsep_percent"] = 13.0
    elif issue == "missing_predictions":
        del outputs["model"]["default"]
    elif issue == "prediction":
        outputs["model"]["default"][1] = [0.5]
    elif issue == "range":
        outputs["model"]["group_models"]["groups"]["A"]["calibration_range"] = [0.0, 2.0]
    elif issue == "replicates":
        definition["nodes"][0]["parameters"]["replicates"] = 9
    elif issue == "overlap":
        outputs["train"]["default"]["y_axis"]["sample_table"]["sample_id"][0] = rows["sample_id"][0]
    elif issue == "ids":
        rows["sample_id"].reverse()
    elif issue == "edge":
        definition["edges"].append(definition["edges"][0])
    elif issue == "missing_fit":
        del outputs["model"]["group_models"]
    elif issue == "wrong_role":
        rows["source_partition"][0] = "train"
    elif issue == "changed_target":
        outputs["rows"]["default"]["target"][0] = 1.0
    assert retained_study_metrics(retained(outputs), definition) == []


@pytest.mark.parametrize(
    "change", ["none", "legacy", "repeat", "fold", "shape", "observed", "rmsecv", "q2", "selected"]
)
def test_cv_projection_requires_consistent_saved_evidence(change):
    # Two folds with one unit of error on every row. The mean prediction of
    # several repeats cannot be used to reconstruct their mean RMSECV.
    selected = {"components": 2, "rmsecv": 1.0, "q2": 0.2}
    raw = dict(
        n_samples=4,
        selected_components=2,
        selected=selected,
        curve=[{}, dict(selected)],
        cv_method="venetian",
        folds=2,
        repeats=1,
        held_out_fold=[1, 2, 1, 2],
        observations=[1, 2, 3, 4],
        out_of_fold_predictions=[2, 3, 4, 5],
    )
    if change in {"legacy", "repeat"}:
        del raw["held_out_fold"]
    if change == "repeat":
        raw.update(repeats=2, cv_method="random", out_of_fold_predictions=[1, 2, 3, 4])
    elif change == "fold":
        raw["held_out_fold"] = [1, 1, 2, 2]
    elif change == "shape":
        raw["out_of_fold_predictions"].pop()
    elif change == "observed":
        raw["observations"][0] = 10
    elif change in {"rmsecv", "q2"}:
        selected[change] = raw["curve"][1][change] = 0.0
    elif change == "selected":
        selected["components"] = 1
    definition = {"nodes": [{"node_id": "cv", "node_type": "diagnostics.calibration_cv"}]}
    result = retained_study_metrics(retained({"cv": {"default": raw}}), definition)
    if change in {"none", "legacy", "repeat"}:
        assert [row["value"] for row in result] == [1.0, 0.2]
    else:
        assert result == []


@pytest.mark.parametrize("defect", ["missing", "oversized", "invalid", "manifest"])
def test_unavailable_study_is_reported_without_a_number(defect):
    from spectra_sherpa.app.services.run_validation_summary import validation_summary

    outputs, definition = panel()
    if defect == "missing":
        del outputs["test"]
    if defect == "invalid":
        outputs["test"]["default"]["normalized_rmsep_percent"] = 987
    run = retained(outputs)
    run.id, run.params_snapshot, run.source_metadata, run.diagnostics = 7, {}, {}, {}
    if defect == "oversized":
        run.evidence_completeness["outputs"]["test"]["default"]["byte_count"] = 4 * 1024 * 1024 + 1
    if defect == "manifest":
        run.evidence_completeness = {}
    report = validation_summary(run, definition)
    assert report["study_metrics"] == []
    assert report["study_read_gaps"] == [{"node_id": "test", "reason": "Study evidence unavailable or unverified."}]
    assert any(
        row["label"] == "Study evidence (test)" and "unavailable" in row["value"] for row in report["summary_rows"]
    )


def test_cv_unit_requires_the_saved_response_and_matching_rows():
    from spectra_sherpa.app.services.retained_study_metrics import _cv_units

    definition = {"edges": [dict(from_node_id="load", from_output="default", to_node_id="cv", to_input="default")]}
    data = dict(target=[1, 2], units="absorbance", target_context={"target_names": ["ethanol"], "target_units": "mM"})

    def exact(key, port):
        assert (key, port) == ("load", "default")
        return data

    assert _cv_units(definition, "cv", [1, 2], exact) == "mM"
    assert _cv_units(definition, "cv", [2, 1], exact) is None
    data["target_context"]["target_names"].append("glucose")
    assert _cv_units(definition, "cv", [1, 2], exact) is None
    data["target_context"] = {}
    assert _cv_units(definition, "cv", [1, 2], exact) is None
