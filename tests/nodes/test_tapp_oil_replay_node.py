"""The published decision applies only to intact, paired Tapp observations."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from spectra_sherpa.app.lib.io import load_csv_as_sherpa
from spectra_sherpa.app.services.dag.nodes.tapp_oil_replay_node import TappOilReplayNode, _cohort


@pytest.fixture
def cohort():
    root = Path(__file__).resolve().parents[2] / "src/spectra_sherpa/data/release_reference_datasets"
    item = next(
        row
        for row in json.loads((root / "examples.json").read_text())["examples"]
        if row["id"] == "prepared-tapp-olive-oils"
    )
    (member,) = item["files"]
    path = root / member["name"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == member["sha256"]
    return load_csv_as_sherpa(path)


def test_tapp_input_identifies_observations_and_oils(cohort):
    oils, y, samples = _cohort(cohort)
    assert len(set(samples)) == 120
    assert np.unique(oils, return_counts=True)[1].tolist() == [2] * 60
    assert np.unique(y, return_counts=True)[1].tolist() == [20, 34, 16, 50]


@pytest.mark.parametrize("case", ["oil", "id", "label", "signal", "unit", "axis", "selection"])
@pytest.mark.asyncio
async def test_tapp_rejects_substitution_before_fitting(cohort, case):
    sample = cohort.sample_axis
    table = sample.sample_table
    if case == "oil":
        table["oil_id"][1] = "oil-02"
    elif case == "id":
        table["sample_id"][0] = table["sample_id"][1]
    elif case == "label":
        cohort.target[0] = "Italy"
    elif case == "signal":
        cohort.X[0, 0] += 0.01
    elif case == "unit":
        cohort.units = "transmittance"
    elif case == "axis":
        axis = cohort.feature_axis
        axis.units = "nm"
        cohort.feature_axis = axis
    else:
        sample.include_mask = np.arange(120) > 0
    cohort.sample_axis = sample
    with pytest.raises(ValueError, match="Tapp|excluded"):
        await TappOilReplayNode("replay", {}).execute(cohort)
