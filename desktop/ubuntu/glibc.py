#!/usr/bin/env python3
"""Fail when a bundled Linux binary needs a newer C library than the supported Ubuntu.

The v0.7.8 AppImage was built on Ubuntu 24.04 and needed GLIBC 2.38. Ubuntu 22.04
provides 2.35, so the application could not start there.
"""

import json
import re
import sys
from pathlib import Path

BASELINE = (2, 35)
_NEEDED = re.compile(rb"\x00GLIBC_(\d+)\.(\d+)(?:\.\d+)?(?=\x00)")


def needed(path: Path) -> tuple[int, int] | None:
    """Highest GLIBC symbol version named by one ELF file, or None for other files."""
    with path.open("rb") as stream:
        if stream.read(4) != b"\x7fELF":
            return None
        stream.seek(0)
        versions = [(int(a), int(b)) for a, b in _NEEDED.findall(stream.read())]
    return max(versions, default=(0, 0))


def scan(root: Path) -> dict[str, tuple[int, int]]:
    found = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and not path.is_symlink():
            version = needed(path)
            if version is not None:
                found[path.relative_to(root).as_posix()] = version
    return found


def main(root: str, receipt: str | None = None) -> int:
    found = scan(Path(root))
    if not found:
        print(f"No Linux binaries under {root}", file=sys.stderr)
        return 1
    highest = max(found.values())
    newer = {name: version for name, version in found.items() if version > BASELINE}
    report = {
        "schema_version": 1,
        "baseline": "GLIBC_{}.{}".format(*BASELINE),
        "highest_needed": "GLIBC_{}.{}".format(*highest),
        "binaries": len(found),
        "newer_than_baseline": {name: "GLIBC_{}.{}".format(*version) for name, version in newer.items()},
    }
    if receipt:
        Path(receipt).parent.mkdir(parents=True, exist_ok=True)
        Path(receipt).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 1 if newer else 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
