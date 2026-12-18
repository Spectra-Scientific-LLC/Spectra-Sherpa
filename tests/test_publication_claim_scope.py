"""Keep published observations separate from unverified reproduction claims."""

from pathlib import Path

import yaml


def test_partial_claims_cannot_advertise_confirmatory_results():
    root = Path(__file__).resolve().parents[1] / "src/spectra_sherpa/data/templates"
    paths = [
        path for pattern in ("*yeast*", "*adenine*", "*walnut*", "*cucur*") for path in root.glob(f"pub-{pattern}.yaml")
    ]
    assert len(paths) == 5
    for path in paths:
        raw = path.read_text(encoding="utf-8")
        data = yaml.safe_load(raw)["template_data"]
        claim = data["publication"]
        assert claim["status"] == "partly_reproduced" and claim["reason"]
        if "yeast" in path.name:
            assert "folds share batches" in claim["reason"]
            assert "within 5" not in raw and "unseen" not in raw
            labels = {node["node_id"]: node["label"] for node in data["nodes"]}
            for key in ("b4_source", "b4_score"):
                assert "Exploratory B4 (previously exposed)" in labels[key]
        elif "adenine" in path.name:
            assert "0.3 percentage points" in claim["result"]
            assert "scatter" not in claim["result"]
        elif "cucur" in path.name:
            assert "unresolved" in claim["reason"]
            assert all("RPD" not in row["metric"] for row in claim["comparisons"])
