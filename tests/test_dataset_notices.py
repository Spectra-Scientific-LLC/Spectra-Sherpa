"""Keep the public data index aligned with the files we distribute."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "spectra_sherpa"
PACK = PACKAGE / "data" / "release_reference_datasets"


def test_reference_notices_match_the_catalog() -> None:
    entries = json.loads((PACK / "examples.json").read_text(encoding="utf-8"))["examples"]
    notice = (ROOT / "NOTICE.md").read_text(encoding="utf-8")
    credits = (PACK / "ATTRIBUTION.md").read_text(encoding="utf-8").splitlines()
    count = f"{len(entries)} entries across {sum(len(entry['files']) for entry in entries)} CSV files"
    assert count in notice
    assert count in (ROOT / "README.md").read_text(encoding="utf-8")
    for entry in entries:
        label = entry["label"]
        assert f"## {label}" in credits
        row = (
            f"| [{label}]({entry['provider_page']}) | {entry['provider']} | "
            f"[{entry['license_id']}]({entry['license_url']}) | {len(entry['files'])} |"
        )
        assert notice.count(row) == 1, label


def test_other_sample_files_are_named_in_notice() -> None:
    notice = (ROOT / "NOTICE.md").read_text(encoding="utf-8")
    for folder in (PACKAGE / "data" / "reference", PACKAGE / "data" / "synthetic", PACKAGE / "app" / "db" / "seeds"):
        for path in folder.iterdir():
            if path.suffix.lower() in {".csv", ".npz", ".zip"}:
                assert path.name in notice
