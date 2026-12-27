"""Keep published observations separate from unverified reproduction claims."""

import base64
import csv
import hashlib
import json
import math
import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np
import pytest
import yaml

DATA = Path(__file__).resolve().parents[1] / "src/spectra_sherpa/data"


def _publication(slug):
    (path,) = (DATA / "templates").glob(f"pub-{slug}*.yaml")
    return path.read_text(encoding="utf-8"), yaml.safe_load(path.read_text(encoding="utf-8"))["template_data"]


@pytest.mark.parametrize(
    "slug",
    [
        "klaverdijk",
        "erasmus",
        "fornasaro-2020-adenine-cau",
        "fornasaro-2020-adenine-sau",
        "peng",
        "kusumiyati",
        "chen",
        "flanagan",
        "lange-2025-glucose-tec5",
        "lange-2025-glucose-timegate",
    ],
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
    upstream = {edge["to_node_id"]: edge["from_node_id"] for edge in data["edges"]}
    kinds = {node["node_id"]: node["node_type"] for node in data["nodes"]}
    fit = upstream["cv_1"]
    assert kinds[fit] == "model.fitted_pls"
    assert kinds[upstream[upstream[fit]]] == "baseline.rubberband"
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


def test_only_values_that_match_as_printed_are_reproduced():
    """A reproduced card rounds to the paper's printed value. Any visible difference is partial."""
    reproduced = []
    for path in sorted((DATA / "templates").glob("*.yaml")):
        template = yaml.safe_load(path.read_text(encoding="utf-8"))
        claim = (template.get("template_data") or {}).get("publication")
        if not claim or claim["status"] != "reproduced":
            continue
        reproduced.append(template["slug"])
        for row in claim["comparisons"]:
            paper = Decimal(row["paper"])
            assert Decimal(row["sherpa"]).quantize(paper, rounding=ROUND_HALF_UP) == paper, template["slug"]
    assert reproduced == [
        "pub-lange-2025-glucose-kaiser",
        "pub-parrott-2022-probe-transfer",
        "pub-wang-2026-fuel-freezing-point",
    ]


def test_fruit_model_is_worse_than_the_average_in_five_commodities():
    """Refit the five-component PCR without Sherpa code and score each commodity on its own."""
    bundle = DATA / "release_reference_datasets"
    examples = json.loads((bundle / "examples.json").read_text(encoding="utf-8"))["examples"]
    (member,) = next(e for e in examples if e["id"] == "prepared-mendeley-cucurbitaceae-fruits-visnir")["files"]
    lines = (bundle / member["name"]).read_text(encoding="utf-8").splitlines()
    bands = json.loads(base64.b64decode(lines[0].split(",", 1)[1] + "==="))["shape"][1]
    header, *rows = csv.reader(lines[1:])
    x = np.array([[float(value) for value in row[1 : 1 + bands]] for row in rows])
    y = np.array([float(row[header.index("Water content")]) for row in rows])
    part = np.array([row[header.index("sample_meta.source_partition")] for row in rows])
    names = np.array([re.sub(r"\s*\d+$", "", row[header.index("sample_meta.sample_id")]) for row in rows])
    train, test = part == "train", part == "test"
    center = x[train].mean(axis=0)
    axes = np.linalg.svd(x[train] - center, full_matrices=False)[2][:5].T
    weights = np.linalg.lstsq((x[train] - center) @ axes, y[train] - y[train].mean(), rcond=None)[0]
    predicted = (x - center) @ axes @ weights + y[train].mean()
    assert np.sqrt(np.mean((y - predicted)[test] ** 2)) == pytest.approx(0.894086, abs=1e-6)
    scores = {}
    for name in set(names):
        rows_ = test & (names == name)
        scores[name] = 1 - np.sum((y - predicted)[rows_] ** 2) / np.sum((y[rows_] - y[rows_].mean()) ** 2)
    assert len(scores) == 6
    assert [name for name, score in scores.items() if score > 0] == ["Chayote"]
    assert "In five of the six commodities" in _publication("kusumiyati")[1]["publication"]["reason"]
