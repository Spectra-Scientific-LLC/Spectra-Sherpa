"""Build the offline response/well companion from the pinned original acquisitions."""

import argparse
import hashlib
import json
from pathlib import Path

from replay import verified_cohort

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("publisher_csv", "well_directory", "destination"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    expected = json.loads(Path(__file__).with_name("expected.json").read_text())
    data, actual, specimens, wells = verified_cohort(args.publisher_csv, args.well_directory, expected)
    rows = {}
    for sid, spectrum, target, specimen, fold in zip(
        data.sample_axis.sample_table["sample_id"],
        data.X,
        actual,
        specimens,
        data.sample_axis.sample_table["source_fold"],
        strict=True,
    ):
        rows[sid] = [hashlib.sha256(spectrum.astype("<f4").tobytes()).hexdigest(), specimen, int(fold), target.tolist()]
    args.destination.write_text(
        json.dumps(
            dict(expected=expected, wells=wells, rows=rows, source=data.get_extra("reference.publisher_fold_source")),
            separators=(",", ":"),
        )
        + "\n"
    )
