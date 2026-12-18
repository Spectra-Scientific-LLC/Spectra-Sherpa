"""Only bounded metrics from the matching retained scientific node may leave Workbench."""

from types import SimpleNamespace

import pytest

from spectra_sherpa.app.services.retained_study_metrics import retained_study_metrics
from spectra_sherpa.app.services.run_output_retention import retain_run_outputs


def test_retained_metric_projection_is_closed_and_requires_completion():
    raw = {"cells": [{"label": "private"}] * 25, "normalized_rmsep_percent": 13.2642, "other": "private"}
    run = SimpleNamespace(
        user_id=1, status="completed", evidence_completeness=retain_run_outputs(1, {"test": {"default": raw}}, {})
    )
    definition = {"nodes": [{"node_id": "test", "node_type": "diagnostics.group_normalized_rmsep"}]}
    facts = retained_study_metrics(run, definition)
    assert facts == [
        {
            "node_id": "test",
            "metric": "Normalized RMSEP (%)",
            "target": None,
            "value": 13.2642,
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
