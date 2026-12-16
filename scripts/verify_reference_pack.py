#!/usr/bin/env python3
"""Fail a release build unless every bundled reference file matches its manifest.

The bundled CSVs are stored in Git LFS. A checkout without LFS contains small
pointer files instead, which must never be packaged as scientific data.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

DEFAULT_PACK = Path("src/spectra_sherpa/data/release_reference_datasets")
LFS_POINTER = b"version https://git-lfs.github.com/spec/v1"


def verify(pack: Path) -> int:
    manifest = json.loads((pack / "examples.json").read_text(encoding="utf-8"))
    failures = []
    members = [member for example in manifest["examples"] for member in example["files"]]
    if "expected_results_sha256" in manifest or (pack / "expected-results.json").exists():
        members.append({"name": "expected-results.json", "sha256": manifest.get("expected_results_sha256")})

    count = len(members)
    for member in members:
        name = member["name"]
        # WindowsApps prefix (including package identity) and frozen data
        # directory use 171 characters. Leave room for version growth.
        if len(name) > 80:
            failures.append(f"{name}: exceeds Windows Store reference filename budget")
        path = pack / name
        data = path.read_bytes() if path.is_file() else None
        if data is None:
            failures.append(f"{name}: missing")
        elif data.startswith(LFS_POINTER):
            failures.append(f"{name}: Git LFS pointer, not data (fetch LFS before building)")
        elif hashlib.sha256(data).hexdigest() != member["sha256"]:
            failures.append(f"{name}: SHA-256 differs from examples.json")
    for failure in failures:
        print(failure, file=sys.stderr)
    if failures:
        print(f"Reference pack verification failed: {len(failures)} of {count} files.", file=sys.stderr)
        return 1
    print(f"Reference pack verified: {len(manifest['examples'])} datasets, {count} files.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pack", type=Path, default=DEFAULT_PACK)
    return verify(parser.parse_args().pack)


if __name__ == "__main__":
    raise SystemExit(main())
