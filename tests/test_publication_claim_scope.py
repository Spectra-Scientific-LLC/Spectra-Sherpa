"""Keep published observations separate from unverified reproduction claims."""

import csv
import hashlib
import json
import math
import re
from collections import defaultdict
from pathlib import Path

import pytest
import yaml

DATA = Path(__file__).resolve().parents[1] / "src/spectra_sherpa/data"


def _publication(slug):
    (path,) = (DATA / "templates").glob(f"pub-{slug}*.yaml")
    return path.read_text(encoding="utf-8"), yaml.safe_load(path.read_text(encoding="utf-8"))["template_data"]


@pytest.mark.parametrize(
    "slug", ["klaverdijk", "erasmus", "fornasaro-2020-adenine-cau", "fornasaro-2020-adenine-sau", "peng", "kusumiyati"]
)
def test_partial_claims_state_their_limit(slug):
    claim = _publication(slug)[1]["publication"]
    assert claim["status"] == "partly_reproduced" and claim["reason"]


def test_yeast_never_presents_b4_as_unseen():
    raw, data = _publication("klaverdijk")
    assert "unseen" not in raw and "within 5" not in raw
    assert "folds share batches" in data["publication"]["reason"]
    (b4,) = (row for row in data["publication"]["comparisons"] if "RMSEP" in row["metric"])
    assert "Exploratory B4 (previously exposed)" in b4["metric"]


def test_turmeric_card_names_the_baseline_it_runs():
    _, data = _publication("erasmus")
    (cv,) = (node for node in data["nodes"] if node["node_id"] == "cv_1")
    assert [step["node_type"] for step in cv["parameters"]["preprocessing"]][1] == "baseline.rubberband"
    assert "lower convex hull" in data["publication"]["protocol"]


def test_fruit_commodity_mean_baseline_matches_the_card():
    """Recompute the no-spectra baseline from the pinned CSV without Sherpa code."""
    bundle = DATA / "release_reference_datasets"
    examples = json.loads((bundle / "examples.json").read_text(encoding="utf-8"))["examples"]
    (member,) = next(e for e in examples if e["id"] == "prepared-mendeley-cucurbitaceae-fruits-visnir")["files"]
    raw = (bundle / member["name"]).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == member["sha256"]
    rows = defaultdict(list)
    for row in csv.DictReader(raw.decode().splitlines()[1:]):
        commodity = re.sub(r"\s*\d+$", "", row["sample_meta.sample_id"])
        rows[row["sample_meta.source_partition"]].append((commodity, float(row["Water content"])))
    calibration = defaultdict(list)
    for commodity, value in rows["train"]:
        calibration[commodity].append(value)
    assert (len(rows["train"]), len(rows["test"]), len(calibration)) == (200, 100, 6)
    means = {name: sum(values) / len(values) for name, values in calibration.items()}
    sse = sum((value - means[name]) ** 2 for name, value in rows["test"])
    center = sum(value for _, value in rows["test"]) / 100
    r2 = 1 - sse / sum((value - center) ** 2 for _, value in rows["test"])
    reason = _publication("kusumiyati")[1]["publication"]["reason"]
    assert f"R² {r2:.3f} and RMSEP {math.sqrt(sse / 100):.3f}" in reason
    assert "do not show prediction within a commodity" in reason
